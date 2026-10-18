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
from contextunity.router.modules.models.invocation_gateway import ModelInvocationContext
from contextunity.router.modules.models.pool_executor import (
    ModelPoolCandidate,
    ModelPoolExecutor,
)
from contextunity.router.modules.models.types import (
    ModelBudgetExceededError,
    ModelCapabilityError,
    ModelError,
    ModelExhaustedError,
    ModelPoolStrategy,
)

if TYPE_CHECKING:
    from contextunity.router.cortex.compiler.platform_registry import PlatformToolRegistry


@dataclass(slots=True)
class _ClassificationPoolEntry:
    """Hold one validated manifest candidate before provider construction."""

    name: str
    secret_ref: str | None
    settings: dict[str, object]


class ClassifyConfig(BaseModel, frozen=True):
    """Provide optional node instructions and typed graph input/output keys."""

    model_config: ClassVar[ConfigDict] = ConfigDict(extra="forbid")

    instructions: str | None = Field(default=None, min_length=1, max_length=2048)
    model: str | None = None
    model_secret_ref: str | None = None
    pool: str | None = Field(default=None, min_length=1, max_length=128)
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
            )
        except ModelBudgetExceededError:
            raise
        except ModelCapabilityError:
            raise
        except ModelError:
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
) -> ClassificationResult:
    """Resolve a tool pool and invoke each candidate through Router policy."""
    tenant_id, _token = resolve_tenant_and_token(state, binding="classify")
    router_config = get_core_config()
    router_manifest = _router_manifest_from_state(state)
    tool_declaration = _resolve_classify_tool_declaration(router_manifest, pool_override)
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

    entries, strategy = _resolve_pool_entries(
        router_manifest,
        pool_id=pool_id,
        selected_model=selected_model,
        legacy_model=router_config.models.default_llm,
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
        tuple[str, str | None, dict[str, object], ClassificationRequest, int | None]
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
        prepared.append((model_key, entry.secret_ref, settings, candidate_request, capacity))

    candidates: list[ModelPoolCandidate] = []
    candidate_requests: dict[str, ClassificationRequest] = {}
    for model_key, secret_ref, settings, candidate_request, capacity in prepared:
        provider_options: dict[str, object] = {"tenant_id": tenant_id}
        if secret_ref is not None:
            provider_options["shield_key_name"] = secret_ref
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

    from contextunity.router.modules.models.runtime_gateway import (
        create_runtime_model_invocation_gateway,
    )

    gateway = create_runtime_model_invocation_gateway()
    executor = ModelPoolExecutor()
    fatal_failures: list[ModelBudgetExceededError | ModelCapabilityError] = []

    async def invoke_candidate(candidate: ModelPoolCandidate) -> ClassificationResult:
        """Invoke one candidate with its isolated prompt and provider settings."""
        candidate_request = candidate_requests[candidate.candidate_id]
        try:
            return await gateway.classify(
                candidate_request,
                (candidate.model,),
                context=ModelInvocationContext.platform_classify(),
                retry_policy=RetryPolicy(max_attempts=1),
            )
        except ModelExhaustedError as exc:
            cause = exc.__cause__
            if isinstance(cause, (ModelBudgetExceededError, ModelCapabilityError)):
                fatal_failures.append(cause)
                raise cause from None
            if isinstance(cause, ModelError):
                raise cause from None
            raise
        except (ModelBudgetExceededError, ModelCapabilityError) as exc:
            fatal_failures.append(exc)
            raise

    try:
        result = await executor.execute(
            candidates,
            strategy=strategy,
            retry_policy=RetryPolicy(max_attempts=1),
            operation=invoke_candidate,
        )
    except ModelExhaustedError:
        if fatal_failures:
            raise fatal_failures[0]
        raise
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

    manifest: JsonDict = {"config": graph_config}
    tool_declarations = graph_config.get("tools")
    if is_json_dict(tool_declarations):
        manifest["tools"] = tool_declarations
    return manifest


def _resolve_classify_tool_declaration(
    router_manifest: JsonDict,
    pool_override: str | None,
) -> JsonDict | None:
    """Select the unique platform:classify declaration bound to the requested pool."""
    tools = router_manifest.get("tools")
    if tools is None:
        return None
    if not is_json_dict(tools):
        raise ConfigurationError("Router tool declarations must be a JSON object")
    matches: list[tuple[str, JsonDict]] = []
    for tool_id, declaration in tools.items():
        if not is_json_dict(declaration):
            continue
        if declaration.get("tool") != "platform:classify":
            continue
        declared_tool_pool = declaration.get("pool")
        if pool_override is not None and declared_tool_pool != pool_override:
            continue
        matches.append((tool_id, declaration))
    if len(matches) == 1:
        return matches[0][1]
    if len(matches) > 1:
        raise ConfigurationError("Classification tool declaration is ambiguous")
    if pool_override is not None:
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
) -> tuple[list[_ClassificationPoolEntry], ModelPoolStrategy]:
    """Resolve and validate candidate declarations before model construction."""
    if pool_id is None:
        model_key = selected_model or validate_model_reference(
            legacy_model,
            field_name="classification model",
        )
        return [_ClassificationPoolEntry(name=model_key, secret_ref=None, settings={})], "fallback"

    router_config = router_manifest.get("config")
    if not is_json_dict(router_config):
        raise ConfigurationError(f"Classification model pool {pool_id!r} is not configured")
    model_pools = router_config.get("model_pools")
    if not is_json_dict(model_pools):
        raise ConfigurationError(f"Classification model pool {pool_id!r} is not configured")
    pool = model_pools.get(pool_id)
    if not is_json_dict(pool):
        raise ConfigurationError(f"Classification model pool {pool_id!r} is not configured")
    strategy_value = pool.get("strategy")
    strategies: dict[str, ModelPoolStrategy] = {
        "fallback": "fallback",
        "first_win": "first_win",
        "parallel": "parallel",
    }
    if not isinstance(strategy_value, str) or strategy_value not in strategies:
        raise ConfigurationError(f"Classification model pool {pool_id!r} has an invalid strategy")
    strategy = strategies[strategy_value]
    raw_models = pool.get("models")
    if not isinstance(raw_models, list) or not raw_models:
        raise ConfigurationError(f"Classification model pool {pool_id!r} must declare models")
    entries: list[_ClassificationPoolEntry] = []
    names: set[str] = set()
    secret_refs: list[bool] = []
    for index, raw_model in enumerate(raw_models):
        if not is_json_dict(raw_model):
            raise ConfigurationError(f"Classification model pool entry {index} must be an object")
        model_key = _required_nonblank_string(raw_model.get("name"), field_name="pool model name")
        model_key = validate_model_reference(model_key, field_name="classification model")
        if model_key in names:
            raise ConfigurationError(f"Classification model pool {pool_id!r} has duplicate models")
        names.add(model_key)
        secret_ref = _optional_nonblank_string(
            raw_model.get("secret_ref"),
            field_name=f"classification model {model_key} secret_ref",
        )
        secret_refs.append(secret_ref is not None)
        settings = raw_model.get("settings")
        if settings is None:
            settings_dict: dict[str, object] = {}
        elif is_json_dict(settings):
            settings_dict = dict(settings)
        else:
            raise ConfigurationError(
                f"Classification model {model_key!r} settings must be an object"
            )
        entries.append(
            _ClassificationPoolEntry(
                name=model_key,
                secret_ref=secret_ref,
                settings=settings_dict,
            )
        )
    if any(secret_refs) and not all(secret_refs):
        raise ConfigurationError(
            "Every model in a classification pool must declare secret_ref when one candidate does"
        )
    if selected_model is not None:
        if selected_model not in names:
            raise ConfigurationError("Classification model override is outside the declared pool")
        entries = [entry for entry in entries if entry.name == selected_model]
    return entries, strategy


def _required_nonblank_string(value: object, *, field_name: str) -> str:
    """Return a required nonblank string from manifest JSON."""
    resolved = _optional_nonblank_string(value, field_name=field_name)
    if resolved is None:
        raise ConfigurationError(f"{field_name} must be a nonblank string")
    return resolved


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
