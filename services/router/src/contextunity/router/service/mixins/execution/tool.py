"""ExecuteTool mixin -- handles direct tool execution RPCs without a graph."""

from __future__ import annotations

import asyncio
import json
import time
from collections.abc import Mapping
from typing import TYPE_CHECKING

from contextunity.core import contextunit_pb2, get_contextunit_logger
from contextunity.core.exceptions import ConfigurationError, SecurityError
from contextunity.core.narrowing import as_json_dict
from contextunity.core.permissions import Permissions
from contextunity.core.project_binding import ProjectBound
from contextunity.core.types import is_json_dict
from grpc.aio import ServicerContext

from contextunity.router.core.config import get_core_config
from contextunity.router.core.context import (
    init_provenance_accumulator,
    reset_current_access_token,
    reset_provenance_accumulator,
    set_current_access_token,
)
from contextunity.router.cortex.compiler.model_pools import compile_virtual_model_pool
from contextunity.router.cortex.compiler.node_executors.platform import get_platform_registry
from contextunity.router.cortex.types import require_graph_state
from contextunity.router.modules.models.budget import (
    BudgetManager,
    budget_limit_from_config,
    minimum_budget_limit,
    reset_active_budget_manager,
    set_active_budget_manager,
    validate_max_cost_micros,
)
from contextunity.router.service.decorators import grpc_error_handler
from contextunity.router.service.helpers import make_response, parse_unit
from contextunity.router.service.payloads import ExecuteAgentPayload, ExecuteToolPayload
from contextunity.router.service.security import sanitize_for_struct

from .helpers import (
    _intersect_tenant_with_project,
    _require_project_binding,
    _resolve_tenant_id,
    build_execution_token,
    get_registered_project_config,
)
from .preparation import BrainAutoTracer
from .runtime_evidence_finalizer import (
    TerminalTracePersistenceError,
    finalize_runtime_evidence,
)
from .runtime_evidence_setup import (
    get_active_model_io_capture,
    reset_runtime_evidence,
    setup_runtime_evidence,
)
from .runtime_scope import reset_execution_scope, setup_execution_scope
from .types import ExecutionMetadata, GraphInput, GraphResult, ProjectConfigMap

if TYPE_CHECKING:
    from contextunity.router.service.execution_ports import DispatcherExecutionPorts

logger = get_contextunit_logger(__name__)

ContextUnit = contextunit_pb2.ContextUnit


class ToolExecutionMixin:
    """Mixin providing the ``ExecuteTool`` gRPC handler for standalone tool execution."""

    _project_configs: ProjectConfigMap = {}
    _execution_ports: DispatcherExecutionPorts

    @grpc_error_handler
    async def ExecuteTool(
        self,
        request: ContextUnit,
        context: ServicerContext[ContextUnit, ContextUnit],
    ) -> ContextUnit:
        """Execute a standalone platform tool directly (unary RPC).

        Validates access, checks tool scopes, resolves manifest defaults merged
        with caller overrides, invokes the tool executor, and returns the result.

        Raises:
            ConfigurationError: If the payload or tool name is invalid.
            SecurityError: If token verification or scope checks fail.
        """
        unit = parse_unit(request)

        try:
            params = ExecuteToolPayload.model_validate(unit.payload or {})
        except Exception as e:
            raise ConfigurationError(
                message=f"Invalid ExecuteTool payload: {e}",
            ) from e

        token = self._execution_ports.access(
            unit,
            context,
            permission=Permissions.ROUTER_EXECUTE_TOOL,
            rpc_name="ExecuteTool",
        )
        tenant_id = _resolve_tenant_id(token)

        # 1. Resolve project authorization fail-closed
        target_project_id = params.project_id
        if not target_project_id and params.tool_name.startswith("project:"):
            from .identity import project_id_from_agent_id

            target_project_id = project_id_from_agent_id(params.tool_name)

        project_binding = token.project_binding
        token_project_id = (
            project_binding.project_id if isinstance(project_binding, ProjectBound) else None
        )
        resolved_query_project_id = target_project_id or token_project_id

        project_config = get_registered_project_config(
            self._project_configs, tenant_id, project_id=resolved_query_project_id
        )
        if not project_config:
            if resolved_query_project_id and resolved_query_project_id in self._project_configs:
                project_config = self._project_configs[resolved_query_project_id]
            elif not resolved_query_project_id and tenant_id in self._project_configs:
                project_config = self._project_configs[tenant_id]

        if not project_config:
            raise SecurityError(
                f"Tenant '{tenant_id}' has no registered project authorization for tool execution."
            )

        configured_project_id = project_config.get("project_id")
        resolved_project_id = (
            configured_project_id
            if isinstance(configured_project_id, str) and configured_project_id
            else resolved_query_project_id
        )
        if resolved_project_id:
            _require_project_binding(token, resolved_project_id)
        tenant_id = _intersect_tenant_with_project(token, tenant_id, project_config)

        # 2. Resolve tool declaration from project manifest (standalone_tools)
        standalone_tools = project_config.get("standalone_tools")
        tool_declaration: dict[str, object] = {}
        manifest_tool_config: dict[str, object] = {}
        target_tool_name = params.tool_name

        if is_json_dict(standalone_tools):
            raw_decl = standalone_tools.get(params.tool_name)
            if not raw_decl:
                raw_decl = standalone_tools.get(params.tool_name.removeprefix("platform:"))
            if is_json_dict(raw_decl):
                tool_declaration = dict(raw_decl)
                bound_target = tool_declaration.get("tool")
                if isinstance(bound_target, str) and bound_target:
                    target_tool_name = bound_target
                inner_cfg = tool_declaration.get("config")
                if is_json_dict(inner_cfg):
                    manifest_tool_config = dict(inner_cfg)
                elif "config" not in tool_declaration:
                    manifest_tool_config = {
                        k: v
                        for k, v in tool_declaration.items()
                        if k
                        not in (
                            "tool",
                            "pool",
                            "model",
                            "model_secret_ref",
                            "instructions",
                            "max_cost_micros",
                            "settings",
                        )
                    }
                for top_level_key in (
                    "pool",
                    "model",
                    "model_secret_ref",
                    "instructions",
                    "max_choice_criteria",
                    "max_cost_micros",
                ):
                    if (
                        top_level_key in tool_declaration
                        and top_level_key not in manifest_tool_config
                    ):
                        manifest_tool_config[top_level_key] = tool_declaration[top_level_key]

        if not tool_declaration:
            raise ConfigurationError(
                message=(
                    f"Tool '{params.tool_name}' is not declared in standalone_tools for project '{resolved_project_id}'. "
                    "Direct tool execution requires an explicit manifest declaration."
                )
            )

        # Unpack settings dictionary if present on tool declaration or inner config
        virtual_model_settings: dict[str, object] = {}
        declaration_settings = tool_declaration.get("settings")
        if is_json_dict(declaration_settings):
            for sk, sv in declaration_settings.items():
                if sk not in manifest_tool_config:
                    virtual_model_settings[sk] = sv
                manifest_tool_config.setdefault(sk, sv)
        nested_settings = manifest_tool_config.get("settings")
        if is_json_dict(nested_settings):
            manifest_tool_config.pop("settings")
            for sk, sv in nested_settings.items():
                if sk not in manifest_tool_config:
                    virtual_model_settings.setdefault(sk, sv)
                manifest_tool_config.setdefault(sk, sv)

        # Unpack settings from caller params.config if present
        caller_config: dict[str, object] = dict(params.config)
        caller_direct_keys = set(caller_config) - {"settings"}
        caller_settings = caller_config.get("settings")
        if is_json_dict(caller_settings):
            caller_config.pop("settings")
            for sk, sv in caller_settings.items():
                if sk not in caller_config:
                    virtual_model_settings[sk] = sv
                else:
                    virtual_model_settings.pop(sk, None)
                caller_config.setdefault(sk, sv)
        for caller_key in caller_direct_keys:
            virtual_model_settings.pop(caller_key, None)

        # Normalize compact model shorthand ("provider/model:SECRET_REF")
        def _normalize_model_shorthand(cfg_dict: dict[str, object]) -> None:
            raw_model = cfg_dict.get("model")
            if isinstance(raw_model, str) and ":" in raw_model:
                m_part, _, s_part = raw_model.partition(":")
                cfg_dict["model"] = m_part.strip()
                if s_part.strip() and not cfg_dict.get("model_secret_ref"):
                    cfg_dict["model_secret_ref"] = s_part.strip()

        _normalize_model_shorthand(tool_declaration)
        _normalize_model_shorthand(manifest_tool_config)
        _normalize_model_shorthand(caller_config)

        if "model_secret_ref" in caller_config:
            raise ConfigurationError(
                message=(
                    "Caller cannot override model_secret_ref; credential references are declared "
                    "by the manifest or Router deployment."
                )
            )

        # Merge configs: manifest_tool_config < caller_config
        merged_config: dict[str, object] = {**manifest_tool_config, **caller_config}
        try:
            declaration_limit = _optional_cost_limit(
                manifest_tool_config.get("max_cost_micros"),
                field_name="standalone tool declaration max_cost_micros",
            )
            caller_limit = _optional_cost_limit(
                caller_config.get("max_cost_micros"),
                field_name="caller max_cost_micros",
            )
            invocation_limit = minimum_budget_limit(declaration_limit, caller_limit)
        except ValueError as exc:
            raise ConfigurationError(message=str(exc)) from exc
        if invocation_limit is not None:
            merged_config["max_cost_micros"] = invocation_limit

        decl_model = tool_declaration.get("model")
        declared_pool = tool_declaration.get("pool")
        configured_pool = manifest_tool_config.get("pool")
        if (
            declared_pool is not None
            and configured_pool is not None
            and declared_pool != configured_pool
        ):
            raise ConfigurationError(
                message=(
                    f"Tool '{params.tool_name}' declares conflicting model pools "
                    f"'{declared_pool}' and '{configured_pool}'."
                )
            )
        decl_pool = declared_pool if declared_pool is not None else configured_pool
        bare_tool = target_tool_name.removeprefix("platform:")
        if decl_pool is not None:
            merged_config["pool"] = decl_pool
        manifest_model = manifest_tool_config.get("model")
        pinned_model = decl_model or manifest_model

        model_pools_raw = (
            project_config.get("model_pools")
            or project_config.get("policy", {}).get("model_pools")
            or {}
        )
        model_pools: Mapping[str, object] = model_pools_raw if is_json_dict(model_pools_raw) else {}
        selected_pool_budget: object = None

        pool_candidate_prompts: dict[str, str] = {}

        if decl_pool:
            if not isinstance(decl_pool, str) or not decl_pool:
                raise ConfigurationError(
                    message=f"Tool '{params.tool_name}' specifies invalid model pool '{decl_pool}'."
                )
            # Pool must exist in model_pools (fail closed even if model_pools is empty)
            if decl_pool not in model_pools:
                raise ConfigurationError(
                    message=f"Tool '{params.tool_name}' references unknown model pool '{decl_pool}'."
                )
            pool_entry = model_pools[decl_pool]
            if not is_json_dict(pool_entry):
                raise ConfigurationError(
                    message=f"Model pool '{decl_pool}' must be a configuration object."
                )
            selected_pool_budget = pool_entry.get("budget")
            raw_candidates = pool_entry.get("models")
            if not isinstance(raw_candidates, (list, tuple)) or not raw_candidates:
                raise ConfigurationError(
                    message=f"Model pool '{decl_pool}' has no permitted candidates."
                )
            pool_candidates: list[str] = []
            pool_secret_refs: dict[str, str] = {}
            for cand in raw_candidates:
                if isinstance(cand, str):
                    c_name, _, c_sec = cand.partition(":")
                    c_name = c_name.strip()
                    if c_name:
                        pool_candidates.append(c_name)
                        if c_sec.strip():
                            pool_secret_refs[c_name] = c_sec.strip()
                elif is_json_dict(cand):
                    c_name = str(cand.get("name", "")).strip()
                    if c_name:
                        pool_candidates.append(c_name)
                    s_ref = cand.get("secret_ref")
                    if isinstance(s_ref, str) and s_ref.strip():
                        pool_secret_refs[c_name] = s_ref.strip()
                    settings = cand.get("settings")
                    if is_json_dict(settings):
                        c_prompt = settings.get("prompt") or settings.get("instructions")
                        if isinstance(c_prompt, str) and c_prompt.strip():
                            pool_candidate_prompts[c_name] = c_prompt.strip()

            if not pool_candidates:
                raise ConfigurationError(
                    message=f"Model pool '{decl_pool}' has no permitted candidates."
                )

            # If tool also has a pinned model declared, validate that it belongs to the pool
            if pinned_model and pinned_model not in pool_candidates:
                raise ConfigurationError(
                    message=(
                        f"Tool '{params.tool_name}' declares model '{pinned_model}' which is not a "
                        f"permitted candidate in pool '{decl_pool}'. Permitted candidates: {pool_candidates}."
                    )
                )

            # If tool has a pinned model, caller cannot override it with a different model
            if pinned_model:
                caller_model = caller_config.get("model")
                if caller_model and caller_model != pinned_model:
                    raise ConfigurationError(
                        message=(
                            f"Tool '{params.tool_name}' is pinned to model '{pinned_model}'. "
                            f"Caller cannot override with '{caller_model}'."
                        )
                    )
                merged_config["model"] = pinned_model
                effective_model = pinned_model
            else:
                effective_model = merged_config.get("model")
                if effective_model:
                    if effective_model not in pool_candidates:
                        raise ConfigurationError(
                            message=(
                                f"Requested model '{effective_model}' is not a permitted candidate "
                                f"in pool '{decl_pool}'. Permitted candidates: {pool_candidates}."
                            )
                        )

            # Resolve secret ref from pool if not already set
            if (
                isinstance(effective_model, str)
                and effective_model in pool_secret_refs
                and not merged_config.get("model_secret_ref")
            ):
                merged_config["model_secret_ref"] = pool_secret_refs[effective_model]
        elif pinned_model:
            effective_model = merged_config.get("model")
            if effective_model and effective_model != pinned_model:
                raise ConfigurationError(
                    message=(
                        f"Tool '{params.tool_name}' is pinned to model '{pinned_model}'. "
                        f"Caller cannot override with '{effective_model}'."
                    )
                )
            merged_config["model"] = pinned_model
            pinned_secret = tool_declaration.get("model_secret_ref") or manifest_tool_config.get(
                "model_secret_ref"
            )
            if pinned_secret and not merged_config.get("model_secret_ref"):
                merged_config["model_secret_ref"] = pinned_secret
        else:
            raise ConfigurationError(
                message=f"Tool '{params.tool_name}' must explicitly declare either 'model' or 'pool'."
            )

        platform_registry = get_platform_registry()
        if not platform_registry.has(bare_tool):
            raise ConfigurationError(
                message=f"Platform tool '{bare_tool}' is not registered.",
            )

        compiler_virtual_pool_id: str | None = None
        compiler_virtual_pool: dict[str, object] | None = None
        if not decl_pool and isinstance(pinned_model, str):
            if caller_config.get("pool") is not None:
                raise ConfigurationError(
                    message=(
                        f"Tool '{params.tool_name}' has a direct model declaration and cannot "
                        "accept a caller model-pool override."
                    )
                )
            secret_ref = merged_config.get("model_secret_ref")
            if secret_ref is not None and not isinstance(secret_ref, str):
                raise ConfigurationError(message="model_secret_ref must be a string")
            config_fields = platform_registry.get(bare_tool).config_schema.model_fields
            candidate_settings = {
                key: value
                for key, value in virtual_model_settings.items()
                if key not in config_fields
            }
            for setting_name in candidate_settings:
                merged_config.pop(setting_name, None)
            compiler_virtual_pool_id, virtual_pool = compile_virtual_model_pool(
                params.tool_name,
                pinned_model,
                secret_ref=secret_ref,
                settings=candidate_settings,
            )
            compiler_virtual_pool = virtual_pool.model_dump(mode="json")
            if "pool" in config_fields:
                merged_config["pool"] = compiler_virtual_pool_id

        # Fail-closed scope check
        platform_registry.check_scopes(bare_tool, token)

        payload_data = dict(params.payload)
        extracted_instructions = None
        if "instructions" in payload_data:
            extracted_instructions = payload_data.pop("instructions")

        # Also inspect nested input keys (classification_request, input, or other dicts)
        for cand_key in ("classification_request", "input"):
            cand_val = payload_data.get(cand_key)
            if is_json_dict(cand_val) and "instructions" in cand_val:
                cand_dict = dict(cand_val)
                nested_inst = cand_dict.pop("instructions", None)
                payload_data[cand_key] = cand_dict
                if not extracted_instructions and nested_inst:
                    extracted_instructions = nested_inst

        # 4-tier prompt resolution:
        # Tier 1: dynamic caller instructions (params.config["instructions"], payload, or nested request)
        # Tier 2: manifest tool defaults (manifest_tool_config["instructions"])
        # Tier 3: candidate model declaration (pool candidate settings prompt/instructions)
        if extracted_instructions and not caller_config.get("instructions"):
            merged_config["instructions"] = extracted_instructions

        effective_model_str = str(merged_config.get("model", ""))
        if not merged_config.get("instructions") and effective_model_str in pool_candidate_prompts:
            merged_config["instructions"] = pool_candidate_prompts[effective_model_str]

        tool_config = platform_registry.validate_config(bare_tool, as_json_dict(merged_config))
        registration = platform_registry.get(bare_tool)

        input_key = getattr(tool_config, "input_key", "input")
        raw_input = payload_data.get(input_key, payload_data)
        if is_json_dict(raw_input) and "instructions" in raw_input:
            raw_input = dict(raw_input)
            raw_input.pop("instructions", None)

        # Build execution token (SPOT)
        execution_token = build_execution_token(
            token,
            agent_id=f"tool:{bare_tool}",
            platform="grpc",
        )

        # Prepare state for tool executor. System keys strictly override caller payload keys.
        actual_input_key = getattr(tool_config, "input_key", input_key)
        execution_metadata: dict[str, object] = {
            "project_config": project_config,
            "tool_id": params.tool_name,
        }
        if compiler_virtual_pool_id is not None and compiler_virtual_pool is not None:
            execution_metadata["compiler_virtual_model_pool_id"] = compiler_virtual_pool_id
            execution_metadata["compiler_virtual_model_pool"] = compiler_virtual_pool
        raw_state: dict[str, object] = {
            **payload_data,
            "metadata": execution_metadata,
            "dynamic": {actual_input_key: raw_input},
            "tenant_id": tenant_id,
            "__token__": execution_token,
        }
        state = require_graph_state(raw_state)

        t0 = time.monotonic()
        result: GraphResult = {}
        token_ref = None
        accum_ref = None
        final_provenance: list[str] = []
        trace_graph_id = f"tool:{bare_tool}"
        trace_metadata: ExecutionMetadata = {
            "agent_id": trace_graph_id,
            "graph_name": trace_graph_id,
            "platform": "grpc",
            "tenant_id": tenant_id,
        }
        trace_params = ExecuteAgentPayload(
            agent_id=trace_graph_id,
            input=dict(params.payload),
        )
        execution_input: GraphInput = dict(params.payload)
        raw_input_text = (
            raw_input
            if isinstance(raw_input, str)
            else json.dumps(raw_input, sort_keys=True, separators=(",", ":"))
        )
        execution_scope = setup_execution_scope()
        conductor = project_config.get("conductor")
        if not is_json_dict(conductor):
            router_manifest = project_config.get("router")
            router_config = router_manifest.get("config") if is_json_dict(router_manifest) else None
            conductor = router_config.get("conductor") if is_json_dict(router_config) else None
        project_budget = conductor.get("budget") if is_json_dict(conductor) else None
        try:
            manager_limit = minimum_budget_limit(
                get_core_config().verdict.max_cost_micros,
                budget_limit_from_config(project_budget, field_name="router conductor budget"),
                budget_limit_from_config(selected_pool_budget, field_name="model pool budget"),
                invocation_limit,
            )
        except ValueError as exc:
            reset_execution_scope(execution_scope)
            raise ConfigurationError(message=str(exc)) from exc
        baseline_tracer = BrainAutoTracer()
        try:
            runtime_evidence = setup_runtime_evidence(
                token=token,
                tenant_id=tenant_id,
                graph_id=trace_graph_id,
                trace_id=unit.trace_id,
                project_config=project_config,
                metadata=trace_metadata,
                callbacks=[baseline_tracer],
                baseline_tracer=baseline_tracer,
            )
        except BaseException:
            reset_execution_scope(execution_scope)
            raise
        if (
            runtime_evidence.run_recorder is not None
            and get_active_model_io_capture().capture == "brain_protected"
            and not token.user_id
        ):
            reset_runtime_evidence(runtime_evidence)
            reset_execution_scope(execution_scope)
            raise SecurityError("Protected model-I/O capture requires a user-bound token")
        budget_token = set_active_budget_manager(BudgetManager(manager_limit))
        execution_failure: BaseException | None = None
        context_cleanup_error: Exception | None = None
        finalization_failure: BaseException | None = None
        wall_ms = 0
        try:
            token_ref = set_current_access_token(execution_token)
            accum_ref = init_provenance_accumulator()

            raw_result = await registration.executor(state, tool_config)
            if is_json_dict(raw_result):
                result = dict(raw_result)

        except asyncio.CancelledError as exc:
            execution_failure = exc
        except Exception as exc:
            logger.exception("ExecuteTool '%s' failed: %s", bare_tool, exc)
            execution_failure = exc
        except BaseException as exc:
            execution_failure = exc

        if accum_ref is not None:
            try:
                from contextunity.router.core.context import get_accumulated_provenance

                final_provenance = [str(item) for item in get_accumulated_provenance()]
            except Exception as cleanup_error:
                context_cleanup_error = cleanup_error
                logger.warning("Failed to read tool provenance during cleanup: %s", cleanup_error)
        if token_ref is not None:
            try:
                reset_current_access_token(token_ref)
            except Exception as cleanup_error:
                context_cleanup_error = context_cleanup_error or cleanup_error
                logger.warning("Failed to reset execution token context: %s", cleanup_error)
        if accum_ref is not None:
            try:
                reset_provenance_accumulator(accum_ref)
            except Exception as cleanup_error:
                context_cleanup_error = context_cleanup_error or cleanup_error
                logger.warning("Failed to reset provenance context: %s", cleanup_error)

        wall_ms = int((time.monotonic() - t0) * 1000)
        terminal_failure = execution_failure or context_cleanup_error
        try:
            await finalize_runtime_evidence(
                setup=runtime_evidence,
                failure=terminal_failure,
                result=result,
                token=execution_token,
                tenant_id=tenant_id,
                params=trace_params,
                metadata=runtime_evidence.metadata,
                effective_user_id=token.user_id,
                graph_name=trace_graph_id,
                wall_ms=wall_ms,
                last_user_msg=raw_input_text,
                guard_result=None,
                execution_input=execution_input,
                terminal_writer=self._execution_ports.terminal_writer,
            )
        except TerminalTracePersistenceError as exc:
            if terminal_failure is None:
                finalization_failure = exc
            else:
                logger.error(
                    "ExecuteTool runtime evidence persistence failed while preserving primary failure"
                )
        except BaseException as exc:
            finalization_failure = exc
        finally:
            try:
                reset_active_budget_manager(budget_token)
            except Exception as cleanup_error:
                context_cleanup_error = context_cleanup_error or cleanup_error
                logger.warning("Failed to reset budget context: %s", cleanup_error)
            try:
                reset_execution_scope(execution_scope)
            except Exception as cleanup_error:
                context_cleanup_error = context_cleanup_error or cleanup_error
                logger.warning("Failed to reset execution scope: %s", cleanup_error)

        if execution_failure is not None:
            raise execution_failure
        if context_cleanup_error is not None:
            raise context_cleanup_error
        if finalization_failure is not None:
            raise finalization_failure

        response_payload = {
            "output": sanitize_for_struct(result),
            "tool_name": params.tool_name,
            "execution_ms": wall_ms,
            "provenance": final_provenance or [f"tool:{bare_tool}"],
        }

        return make_response(
            payload=response_payload,
            trace_id=str(unit.trace_id),
            security=unit.security,
        )


def _optional_cost_limit(value: object, *, field_name: str) -> int | None:
    """Validate an optional standalone declaration or caller cost ceiling."""
    if value is None:
        return None
    return validate_max_cost_micros(value, field_name=field_name)
