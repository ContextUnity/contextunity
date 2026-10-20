"""Typed classification platform tool."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, ClassVar, Literal

from contextunity.core.exceptions import ConfigurationError, PlatformServiceError
from contextunity.core.manifest.router import RetryPolicy
from contextunity.core.model_reference import validate_model_reference
from contextunity.core.sdk.types import (
    ClassificationRequest,
    ClassificationResult,
    coerce_struct_data,
    validate_classification_result,
)
from contextunity.core.types import JsonDict, is_json_dict, is_object_dict
from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator

from contextunity.router.core.config import get_core_config
from contextunity.router.cortex.compiler.model_pools import compile_model_pool
from contextunity.router.cortex.compiler.platform_tools.helpers.base import (
    resolve_tenant_and_token,
)
from contextunity.router.cortex.compiler.platform_tools.helpers.contracts import (
    PlatformResult,
    PlatformState,
)
from contextunity.router.cortex.compiler.platform_tools.helpers.registration import (
    ToolRegistrationSpec,
    register_tool_specs,
)
from contextunity.router.cortex.compiler.state_routing import read_state_input
from contextunity.router.cortex.config_resolution import active_graph_entry
from contextunity.router.modules.models import model_registry
from contextunity.router.modules.models.base import BaseLLM
from contextunity.router.modules.models.budget import (
    BudgetManager,
    budget_limit_from_config,
    get_active_budget_manager,
    minimum_budget_limit,
    reset_active_budget_manager,
    set_active_budget_manager,
    validate_max_cost_micros,
)
from contextunity.router.modules.models.invocation_gateway import (
    ModelInvocationContext,
    graph_run_budget_manager_for_classification,
)
from contextunity.router.modules.models.pool_executor import (
    ModelPoolCandidate,
    ModelPoolExecutor,
)
from contextunity.router.modules.models.types import (
    ModelBudgetExceededError,
    ModelCapability,
    ModelCapabilityError,
    ModelError,
    ModelExhaustedError,
    ModelPoolStrategy,
    ModelQuotaExhaustedError,
    ModelRequest,
    TextPart,
)

if TYPE_CHECKING:
    from contextunity.router.cortex.compiler.platform_registry import PlatformToolRegistry


@dataclass(slots=True)
class _ClassificationPoolEntry:
    """Hold one validated manifest candidate before provider construction."""

    name: str
    secret_ref: str | None
    settings: JsonDict


class ClassifyConfig(BaseModel, frozen=True):
    """Provide optional node instructions and typed graph input/output keys."""

    model_config: ClassVar[ConfigDict] = ConfigDict(extra="forbid")

    instructions: str | None = Field(default=None, min_length=1, max_length=2048)
    model: str | None = None
    model_secret_ref: str | None = None
    pool: str | None = Field(default=None, min_length=1, max_length=128)
    max_cost_micros: int | None = Field(default=None, ge=0, strict=True)
    input_key: str = Field(default="classification_request", pattern=r"^[a-z][a-z0-9_]{0,63}$")
    output_key: str = Field(default="classification_result", pattern=r"^[a-z][a-z0-9_]{0,63}$")
    max_choice_criteria: int | None = Field(default=None, ge=1)

    @field_validator("max_choice_criteria", mode="before")
    @classmethod
    def _coerce_max_choice_criteria(cls, value: object) -> object:
        if isinstance(value, bool):
            raise ValueError("max_choice_criteria must be an integer, not a boolean")
        if isinstance(value, float) and value.is_integer():
            return int(value)
        return value

    @field_validator("instructions")
    @classmethod
    def _instructions_are_nonblank(cls, value: str | None) -> str | None:
        if value is not None and not value.strip():
            raise ValueError("classification instructions must not be blank")
        return value

    @field_validator("pool")
    @classmethod
    def _pool_id_is_nonblank(cls, value: str | None) -> str | None:
        if value is not None and not value.strip():
            raise ValueError("classification pool must not be blank")
        return value

    @field_validator("model")
    @classmethod
    def _model_reference_is_valid(cls, value: str | None) -> str | None:
        if value is None:
            return None
        return validate_model_reference(value, field_name="classification model")


def _result(
    *,
    status: Literal["no_match", "uncertain"],
) -> ClassificationResult:
    return ClassificationResult(
        status=status,
        selected_option_id=None,
        reason_code=status,
    )


def _classification_budget_scopes(
    router_manifest: JsonDict,
    tool_declaration: JsonDict | None,
    tool_settings: JsonDict,
    *,
    pool_id: str | None,
    caller_limit: int | None,
    deployment_limit: int,
) -> tuple[int | None, int | None, int | None]:
    """Resolve run, pool, and invocation ceilings without mixing their lifetimes."""
    router_config = router_manifest.get("config")
    config = router_config if is_json_dict(router_config) else {}
    conductor = config.get("conductor")
    conductor_config = conductor if is_json_dict(conductor) else {}
    project_budget = conductor_config.get("budget")

    pool_budget: object = None
    model_pools = config.get("model_pools")
    if pool_id is not None and is_json_dict(model_pools):
        pool = model_pools.get(pool_id)
        if is_json_dict(pool):
            pool_budget = pool.get("budget")

    declaration_value = (
        tool_declaration.get("max_cost_micros") if tool_declaration is not None else None
    )
    if declaration_value is None:
        declaration_value = tool_settings.get("max_cost_micros")

    try:
        declaration_limit = (
            validate_max_cost_micros(
                declaration_value,
                field_name="classification tool declaration max_cost_micros",
            )
            if declaration_value is not None
            else None
        )
        run_limit = minimum_budget_limit(
            deployment_limit,
            budget_limit_from_config(project_budget, field_name="router conductor budget"),
        )
        pool_limit = budget_limit_from_config(pool_budget, field_name="model pool budget")
        invocation_limit = minimum_budget_limit(
            declaration_limit,
            caller_limit,
        )
        return run_limit, pool_limit, invocation_limit
    except ValueError as exc:
        raise ConfigurationError(str(exc)) from exc


async def _execute_classify(
    state: PlatformState,
    config: ClassifyConfig,
) -> PlatformResult:
    """Classify a bounded request through its declared model pool."""
    raw_request = read_state_input(state, config.input_key, default=None)
    try:
        request = ClassificationRequest.model_validate(raw_request)
    except ValidationError as exc:
        raise PlatformServiceError(
            message="Classification tool input failed validation",
            tool_binding="classify",
        ) from exc
    if config.instructions is not None and not config.instructions.strip():
        raise PlatformServiceError(
            message="Classification tool instructions failed validation",
            tool_binding="classify",
        )
    if not request.options:
        result = _result(status="no_match")
    else:
        try:
            result = await _invoke_classification(
                request,
                state,
                model_override=config.model,
                shield_key_name=config.model_secret_ref,
                max_choice_criteria=config.max_choice_criteria,
                pool_override=config.pool,
                node_instructions=config.instructions,
                max_cost_micros=config.max_cost_micros,
            )
        except ModelExhaustedError:
            result = _result(status="uncertain")
        try:
            validate_classification_result(result, request)
        except ValueError as exc:
            raise PlatformServiceError(
                message="Classification tool result escaped the submitted option space",
                tool_binding="classify",
            ) from exc

    wire_result = coerce_struct_data(result.model_dump(mode="json"))
    if not is_json_dict(wire_result):
        raise PlatformServiceError(
            message="Classification tool result is not a JSON object",
            tool_binding="classify",
        )
    return {config.output_key: wire_result}


async def _invoke_classification(
    request: ClassificationRequest,
    state: PlatformState,
    *,
    model_override: str | None = None,
    shield_key_name: str | None = None,
    max_choice_criteria: int | None = None,
    pool_override: str | None = None,
    node_instructions: str | None = None,
    max_cost_micros: int | None = None,
) -> ClassificationResult:
    """Resolve a tool pool and invoke each candidate through Router policy."""
    tenant_id, _token = resolve_tenant_and_token(state, binding="classify")
    router_config = get_core_config()
    router_manifest = _router_manifest_from_state(state)
    active_tool_id = _tool_id_from_state(state)
    compiler_virtual_pool_id, compiler_virtual_pool = _compiler_virtual_pool_from_state(
        state,
        active_tool_id=active_tool_id,
    )
    tool_declaration = _resolve_classify_tool_declaration(
        router_manifest,
        pool_override,
        active_tool_id=_tool_id_from_state(state),
        compiler_virtual_pool_id=compiler_virtual_pool_id,
    )
    declared_pool = _optional_nonblank_string(
        tool_declaration.get("pool") if tool_declaration is not None else None,
        field_name="classify tool pool",
    )
    if pool_override is not None and declared_pool is not None and pool_override != declared_pool:
        raise ConfigurationError("Classification pool override is outside the tool declaration")
    pool_id = pool_override or declared_pool
    manifest_instructions = _optional_nonblank_string(
        tool_declaration.get("instructions") if tool_declaration is not None else None,
        field_name="classify tool instructions",
    )
    tool_settings = _tool_settings(tool_declaration)
    run_budget_limit, pool_budget_limit, invocation_budget_limit = _classification_budget_scopes(
        router_manifest,
        tool_declaration,
        tool_settings,
        pool_id=pool_id,
        caller_limit=max_cost_micros,
        deployment_limit=router_config.verdict.max_cost_micros,
    )
    manager_limit = minimum_budget_limit(
        run_budget_limit,
        pool_budget_limit,
        invocation_budget_limit,
    )
    tool_capacity = _optional_positive_integer(
        tool_settings.get("max_choice_criteria"),
        field_name="classify max_choice_criteria",
    )
    manifest_model = _optional_nonblank_string(
        tool_declaration.get("model") if tool_declaration is not None else None,
        field_name="classify tool model",
    )
    selected_model = (
        validate_model_reference(model_override, field_name="classification model")
        if model_override is not None
        else (
            validate_model_reference(manifest_model, field_name="classification model")
            if manifest_model is not None
            else None
        )
    )

    if compiler_virtual_pool_id is not None:
        if pool_id is not None and pool_id != compiler_virtual_pool_id:
            raise ConfigurationError(
                "Classification pool override is outside the compiler virtual pool"
            )
        pool_id = compiler_virtual_pool_id
    elif pool_id is None and selected_model is not None and active_tool_id is not None:
        raise ConfigurationError(
            "Direct classification models must be compiled into a virtual pool"
        )

    entries, strategy = _resolve_pool_entries(
        router_manifest,
        pool_id=pool_id,
        selected_model=selected_model,
        legacy_model=router_config.models.default_llm,
        compiler_virtual_pool_id=compiler_virtual_pool_id,
        compiler_virtual_pool=compiler_virtual_pool,
    )
    if strategy == "parallel":
        raise ConfigurationError(
            "platform:classify requires a pool strategy that returns one classification result"
        )
    if shield_key_name is not None:
        target_model = selected_model
        if target_model is None and len(entries) == 1:
            target_model = entries[0].name
        if target_model is None:
            raise ConfigurationError(
                "model_secret_ref requires a model selected from the classification pool"
            )
        for entry in entries:
            if entry.name == target_model and entry.secret_ref not in (None, shield_key_name):
                raise ConfigurationError(
                    "Classification model secret override conflicts with its pool"
                )
            if entry.name == target_model:
                entry.secret_ref = shield_key_name

    # Validate every candidate and prompt before constructing a provider or issuing I/O.
    prepared: list[
        tuple[str, str | None, JsonDict, ClassificationRequest, int | None, JsonDict]
    ] = []
    request_instructions = (
        request.instructions
        if request.instructions is not None and request.instructions.strip()
        else None
    )
    for entry in entries:
        model_key = entry.name
        settings = entry.settings
        candidate_prompt = _optional_nonblank_string(
            settings.get("prompt"),
            field_name=f"classification model {model_key} prompt",
        )
        instructions = (
            request_instructions or node_instructions or manifest_instructions or candidate_prompt
        )
        if instructions is None:
            raise ConfigurationError("No instructions or prompt provided for tool invocation")
        if len(instructions) > 2048:
            raise ConfigurationError("Classification instructions exceed the 2048 character limit")
        candidate_capacity = _optional_positive_integer(
            settings.get("max_choice_criteria"),
            field_name=f"classification model {model_key} max_choice_criteria",
        )
        provider_config = _classification_provider_config(settings, model_key=model_key)
        capacity = candidate_capacity or tool_capacity or max_choice_criteria
        if capacity is not None and model_key != "subq/classifier":
            raise ConfigurationError(
                "classify max_choice_criteria is supported only by the SubQ classifier",
                provider=model_key.partition("/")[0],
            )
        request_data: dict[str, object] = request.model_dump(mode="python")
        request_data["instructions"] = instructions
        try:
            candidate_request = ClassificationRequest.model_validate(request_data)
        except ValidationError as exc:
            raise ConfigurationError("Classification instructions failed validation") from exc
        prepared.append(
            (model_key, entry.secret_ref, settings, candidate_request, capacity, provider_config)
        )

    candidates: list[ModelPoolCandidate] = []
    candidate_requests: dict[str, ClassificationRequest] = {}
    candidate_provider_configs: dict[str, JsonDict] = {}
    for model_key, secret_ref, settings, candidate_request, capacity, provider_config in prepared:
        if secret_ref is None and not model_registry.has_managed_credentials_for_classification(
            model_key,
            config=router_config,
        ):
            continue
        provider_options: dict[str, object] = {
            "tenant_id": tenant_id,
            "shield_key_name": secret_ref,
        }
        if capacity is not None:
            provider_options["max_choice_criteria"] = capacity
        models = model_registry.create_classification_candidates(
            model_key,
            config=router_config,
            **provider_options,
        )
        if len(models) != 1:
            raise ConfigurationError(
                f"Classification model {model_key!r} must resolve to exactly one candidate"
            )
        candidate = ModelPoolCandidate(
            candidate_id=model_key,
            model=models[0],
            settings=settings,
        )
        candidates.append(candidate)
        candidate_requests[model_key] = candidate_request
        candidate_provider_configs[model_key] = provider_config
    if not candidates:
        raise ConfigurationError(
            f"Classification model pool {pool_id!r} has no candidates with available credentials"
        )

    from contextunity.router.modules.models.runtime_gateway import (
        create_runtime_model_invocation_gateway,
    )

    gateway = create_runtime_model_invocation_gateway()
    executor = ModelPoolExecutor()
    fatal_failures: list[Exception] = []
    active_budget_manager = get_active_budget_manager()
    budget_token = None
    if active_budget_manager is None:
        active_budget_manager = graph_run_budget_manager_for_classification(
            run_limit_micros=run_budget_limit,
            pool_id=pool_id,
            pool_limit_micros=pool_budget_limit,
            invocation_limit_micros=invocation_budget_limit,
        )
        if active_budget_manager is None:
            active_budget_manager = BudgetManager(manager_limit)
        budget_token = set_active_budget_manager(active_budget_manager)

    def estimate_candidate_cost(candidate: ModelPoolCandidate) -> int:
        """Price the provider-bound classification request before scheduling."""
        candidate_request = candidate_requests[candidate.candidate_id]
        if (
            isinstance(candidate.model, BaseLLM)
            and ModelCapability.STRUCTURED_OUTPUT in candidate.model.model_capabilities
        ):
            from contextunity.router.modules.models.classifier.fallback import (
                build_classification_model_request,
            )

            budget_request = build_classification_model_request(
                candidate_request,
                provider_config=candidate_provider_configs[candidate.candidate_id],
            )
        else:
            budget_request = ModelRequest(
                parts=[TextPart(text=candidate_request.model_dump_json())],
            )
        return candidate.model.estimate_cost(budget_request)

    async def invoke_candidate(candidate: ModelPoolCandidate) -> ClassificationResult:
        """Invoke one candidate with its isolated prompt and provider settings."""
        candidate_request = candidate_requests[candidate.candidate_id]
        try:
            return await gateway.classify(
                candidate_request,
                (candidate.model,),
                context=ModelInvocationContext.platform_classify(),
                retry_policy=RetryPolicy(max_attempts=1),
                provider_config=candidate_provider_configs[candidate.candidate_id],
            )
        except ModelExhaustedError as exc:
            cause = exc.__cause__
            if isinstance(cause, (ModelBudgetExceededError, ModelCapabilityError)):
                fatal_failures.append(cause)
                raise cause from None
            if isinstance(cause, ModelError):
                if not isinstance(
                    cause, ModelQuotaExhaustedError
                ) and not candidate.model.is_retryable(cause, RetryPolicy(max_attempts=1)):
                    fatal_failures.append(cause)
                raise cause from cause.__cause__
            raise
        except Exception as exc:
            if not isinstance(exc, ModelQuotaExhaustedError) and not candidate.model.is_retryable(
                exc, RetryPolicy(max_attempts=1)
            ):
                fatal_failures.append(exc)
            raise

    try:
        try:
            result = await executor.execute(
                candidates,
                strategy=strategy,
                retry_policy=RetryPolicy(max_attempts=1),
                operation=invoke_candidate,
                budget_manager=active_budget_manager,
                estimate_cost=estimate_candidate_cost,
            )
        except ModelExhaustedError:
            if fatal_failures:
                raise fatal_failures[0]
            raise
    finally:
        if budget_token is not None:
            reset_active_budget_manager(budget_token)
    if not isinstance(result, ClassificationResult):
        raise ConfigurationError("Classification pool did not return one typed result")
    return result


def _router_manifest_from_state(state: PlatformState) -> JsonDict:
    """Read Router config from project metadata or the active registered graph."""
    metadata = state.get("metadata")
    if not is_object_dict(metadata):
        return {}
    project_config = metadata.get("project_config")
    if project_config is None:
        return {}
    if not is_json_dict(project_config):
        raise ConfigurationError("Router project config must be a JSON object")
    router_manifest = project_config.get("router")
    if router_manifest is not None:
        if not is_json_dict(router_manifest):
            raise ConfigurationError("Router manifest config must be a JSON object")
        return router_manifest

    config: JsonDict = {}
    policy = project_config.get("policy")
    if is_json_dict(policy):
        model_pools = policy.get("model_pools")
        if is_json_dict(model_pools):
            config["model_pools"] = model_pools
    conductor = project_config.get("conductor")
    if is_json_dict(conductor):
        config["conductor"] = conductor
    manifest: JsonDict = {"config": config}
    standalone_tools = project_config.get("standalone_tools")
    if is_json_dict(standalone_tools):
        manifest["tools"] = standalone_tools
    if config or "tools" in manifest:
        return manifest

    graph_entry = active_graph_entry(state)
    if graph_entry is None:
        return {}
    graph_config = graph_entry.get("config")
    if graph_config is None:
        return {}
    if not is_json_dict(graph_config):
        raise ConfigurationError("Router graph config must be a JSON object")
    graph_router = graph_config.get("router")
    if graph_router is not None:
        if not is_json_dict(graph_router):
            raise ConfigurationError("Router graph config must be a JSON object")
        return graph_router

    graph_manifest: JsonDict = {"config": graph_config}
    tool_declarations = graph_config.get("tools")
    if is_json_dict(tool_declarations):
        graph_manifest["tools"] = tool_declarations
    return graph_manifest


def _tool_id_from_state(state: PlatformState) -> str | None:
    """Return the system-selected standalone tool identity from execution metadata."""
    metadata = state.get("metadata")
    if not is_object_dict(metadata):
        return None
    tool_id = metadata.get("tool_id")
    if tool_id is None:
        return None
    if not isinstance(tool_id, str) or not tool_id.strip():
        raise ConfigurationError("Router execution tool id must be a nonblank string")
    return tool_id


def _resolve_classify_tool_declaration(
    router_manifest: JsonDict,
    pool_override: str | None,
    *,
    active_tool_id: str | None,
    compiler_virtual_pool_id: str | None,
) -> JsonDict | None:
    """Select the active platform:classify declaration and requested pool."""
    tools = router_manifest.get("tools")
    if tools is None:
        return None
    if not is_json_dict(tools):
        raise ConfigurationError("Router tool declarations must be a JSON object")
    matches: list[tuple[str, JsonDict]] = []
    for declared_tool_id, declaration in tools.items():
        if active_tool_id is not None and declared_tool_id != active_tool_id:
            continue
        if not is_json_dict(declaration):
            continue
        if declaration.get("tool") != "platform:classify":
            continue
        declared_tool_pool = declaration.get("pool")
        declared_config = declaration.get("config")
        if declared_tool_pool is None and is_json_dict(declared_config):
            declared_tool_pool = declared_config.get("pool")
        if pool_override is not None and declared_tool_pool != pool_override:
            declared_model = declaration.get("model")
            if declared_model is None and is_json_dict(declared_config):
                declared_model = declared_config.get("model")
            is_compiler_virtual_binding = (
                compiler_virtual_pool_id == pool_override
                and pool_override == f"__virtual__/{declared_tool_id}"
                and declared_tool_pool is None
                and isinstance(declared_model, str)
            )
            if not is_compiler_virtual_binding:
                continue
        matches.append((declared_tool_id, declaration))
    if len(matches) == 1:
        return matches[0][1]
    if len(matches) > 1:
        raise ConfigurationError("Classification tool declaration is ambiguous")
    if pool_override is not None and active_tool_id is None:
        declared_classifiers = [
            declaration
            for declaration in tools.values()
            if is_json_dict(declaration) and declaration.get("tool") == "platform:classify"
        ]
        if declared_classifiers:
            raise ConfigurationError("Classification pool override is outside the tool declaration")
    return None


def _tool_settings(tool_declaration: JsonDict | None) -> JsonDict:
    """Return the validated tool-local config object."""
    if tool_declaration is None:
        return {}
    settings = tool_declaration.get("config")
    if settings is None:
        return {}
    if not is_json_dict(settings):
        raise ConfigurationError("Classification tool config must be a JSON object")
    return settings


def _resolve_pool_entries(
    router_manifest: JsonDict,
    *,
    pool_id: str | None,
    selected_model: str | None,
    legacy_model: str,
    compiler_virtual_pool_id: str | None = None,
    compiler_virtual_pool: object | None = None,
) -> tuple[list[_ClassificationPoolEntry], ModelPoolStrategy]:
    """Resolve and validate candidate declarations before model construction."""
    if pool_id is None:
        model_key = selected_model or validate_model_reference(
            legacy_model,
            field_name="classification model",
        )
        return [_ClassificationPoolEntry(name=model_key, secret_ref=None, settings={})], "fallback"

    if compiler_virtual_pool_id is not None:
        if pool_id != compiler_virtual_pool_id or compiler_virtual_pool is None:
            raise ConfigurationError("Classification compiler virtual pool identity is invalid")
        raw_pool = compiler_virtual_pool
        allow_compiler_virtual_id = True
    else:
        router_config = router_manifest.get("config")
        if not is_json_dict(router_config):
            raise ConfigurationError(f"Classification model pool {pool_id!r} is not configured")
        model_pools = router_config.get("model_pools")
        if not is_json_dict(model_pools):
            raise ConfigurationError(f"Classification model pool {pool_id!r} is not configured")
        raw_pool = model_pools.get(pool_id)
        if not is_json_dict(raw_pool):
            raise ConfigurationError(f"Classification model pool {pool_id!r} is not configured")
        allow_compiler_virtual_id = False
    compiled_pool = compile_model_pool(
        pool_id,
        raw_pool,
        allow_compiler_virtual_id=allow_compiler_virtual_id,
    )
    if compiled_pool.type != "classifier" and not (
        allow_compiler_virtual_id and compiled_pool.type == "llm"
    ):
        raise ConfigurationError(
            f"Classification model pool {pool_id!r} must have type 'classifier'"
        )
    strategy: ModelPoolStrategy = compiled_pool.strategy
    entries: list[_ClassificationPoolEntry] = []
    names: set[str] = set()
    for candidate in compiled_pool.models:
        model_key = validate_model_reference(candidate.name, field_name="classification model")
        if model_key in names:
            raise ConfigurationError(f"Classification model pool {pool_id!r} has duplicate models")
        names.add(model_key)
        secret_ref = candidate.secret_ref
        candidate_settings = candidate.settings
        if candidate_settings is None:
            settings_dict: JsonDict = {}
        elif is_json_dict(candidate_settings):
            settings_dict = dict(candidate_settings)
        else:
            raise ConfigurationError(
                f"Classification model {model_key!r} settings must be a JSON object"
            )
        entries.append(
            _ClassificationPoolEntry(
                name=model_key,
                secret_ref=secret_ref,
                settings=settings_dict,
            )
        )
    if selected_model is not None:
        if selected_model not in names:
            raise ConfigurationError("Classification model override is outside the declared pool")
        entries = [entry for entry in entries if entry.name == selected_model]
    return entries, strategy


def _compiler_virtual_pool_from_state(
    state: PlatformState,
    *,
    active_tool_id: str | None,
) -> tuple[str | None, object | None]:
    """Read a system-created virtual pool only when its id matches the active tool."""
    metadata = state.get("metadata")
    if not is_object_dict(metadata):
        return None, None
    pool_id = metadata.get("compiler_virtual_model_pool_id")
    raw_pool = metadata.get("compiler_virtual_model_pool")
    if pool_id is None and raw_pool is None:
        return None, None
    if (
        not isinstance(pool_id, str)
        or not isinstance(active_tool_id, str)
        or pool_id != f"__virtual__/{active_tool_id}"
        or raw_pool is None
    ):
        raise ConfigurationError("Classification compiler virtual pool identity is invalid")
    return pool_id, raw_pool


def _classification_provider_config(settings: JsonDict, *, model_key: str) -> JsonDict:
    """Validate and retain provider settings for one classification candidate."""
    provider_config: JsonDict = {
        key: value
        for key, value in settings.items()
        if key not in {"prompt", "max_choice_criteria"}
    }
    for field_name in ("max_output_tokens", "max_tokens", "max_completion_tokens"):
        if field_name not in provider_config:
            continue
        value = provider_config[field_name]
        output_limit = _optional_positive_integer(
            value,
            field_name=f"classification model {model_key} {field_name}",
        )
        if output_limit is not None:
            provider_config[field_name] = output_limit
    return provider_config


def _optional_nonblank_string(value: object, *, field_name: str) -> str | None:
    """Validate an optional manifest string without silently accepting blank text."""
    if value is None:
        return None
    if not isinstance(value, str) or not value.strip():
        raise ConfigurationError(f"{field_name} must be a nonblank string")
    return value


def _optional_positive_integer(value: object, *, field_name: str) -> int | None:
    """Validate an optional positive integer setting without accepting booleans."""
    if value is None:
        return None
    if isinstance(value, bool):
        raise ConfigurationError(f"{field_name} must be a positive integer")
    if isinstance(value, float) and value.is_integer():
        value = int(value)
    if not isinstance(value, int) or value < 1:
        raise ConfigurationError(f"{field_name} must be a positive integer")
    return value


def register_classify_tool(registry: PlatformToolRegistry) -> None:
    """Register the bounded classification tool with Router execution scope."""
    register_tool_specs(
        registry,
        [
            ToolRegistrationSpec(
                binding="classify",
                executor=_execute_classify,
                config_schema=ClassifyConfig,
                required_scopes=["router:execute_tool"],
            )
        ],
    )


__all__ = ["ClassifyConfig", "register_classify_tool"]
