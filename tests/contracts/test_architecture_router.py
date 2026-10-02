"""Router-owned architecture boundaries: models, guidance, delivery, telemetry."""

from __future__ import annotations

import ast

import pytest

from ._architecture_scan import (
    MONOREPO_ROOT,
    SERVICES_DIR,
    collect_python_files,
)

pytestmark = pytest.mark.contract

ROUTER_MODEL_GATEWAY_ADAPTER_ROOTS = {
    "services/router/src/contextunity/router/modules/models/base.py",
    "services/router/src/contextunity/router/modules/models/invocation_gateway.py",
    "services/router/src/contextunity/router/modules/models/langchain_gateway.py",
    "services/router/src/contextunity/router/modules/models/registry/fallback.py",
}
ROUTER_MODEL_GATEWAY_ADAPTER_PREFIXES = ("services/router/src/contextunity/router/modules/models/llm/",)
ROUTER_MODEL_METHOD_NAMES = {"generate", "stream", "ainvoke", "invoke", "astream"}
ROUTER_GUIDANCE_GATEWAY_METHOD_NAMES = {"generate", "stream", "invoke_tool_bound"}
ROUTER_GUIDANCE_ORIGIN_CONSTRUCTORS = {
    "graph_llm_node",
    "compiled_agent",
    "dispatcher_agent",
    "platform_generation",
    "platform_classify",
    "platform_generate_content",
    "platform_review_content",
    "platform_filter_content",
    "platform_plan_content",
    "platform_match_semantic",
    "platform_sql",
    "platform_intent",
    "platform_no_results",
    "platform_rlm",
    "platform_suggest",
    "platform_synthesizer",
    "ner_extraction",
    "keyphrase_extraction",
    "auto_extract",
    "cli_model_probe",
}
ROUTER_GUIDANCE_ORIGIN_CALLSITES = {
    "services/router/src/contextunity/router/cli/models.py": frozenset({"cli_model_probe"}),
    "services/router/src/contextunity/router/cortex/compiler/node_executors/agent.py": frozenset({"compiled_agent"}),
    "services/router/src/contextunity/router/cortex/compiler/node_executors/llm_invocation.py": frozenset(
        {"graph_llm_node"}
    ),
    "services/router/src/contextunity/router/cortex/compiler/node_executors/llm_result.py": frozenset(
        {"graph_llm_node"}
    ),
    "services/router/src/contextunity/router/cortex/memory/auto_extract_extraction.py": frozenset({"auto_extract"}),
    "services/router/src/contextunity/router/cortex/consolidation/runner.py": frozenset({"platform_generation"}),
    "services/router/src/contextunity/router/cortex/compiler/platform_tools/jev_classify.py": frozenset(
        {"platform_classify"}
    ),
    "services/router/src/contextunity/router/cortex/compiler/platform_tools/content.py": frozenset(
        {
            "platform_classify",
            "platform_generate_content",
            "platform_review_content",
            "platform_filter_content",
            "platform_plan_content",
            "platform_match_semantic",
        }
    ),
    "services/router/src/contextunity/router/cortex/compiler/platform_tools/generate.py": frozenset(
        {"platform_generation"}
    ),
    "services/router/src/contextunity/router/cortex/compiler/platform_tools/helpers/sql.py": frozenset(
        {"platform_sql"}
    ),
    "services/router/src/contextunity/router/cortex/compiler/platform_tools/intent.py": frozenset({"platform_intent"}),
    "services/router/src/contextunity/router/cortex/compiler/platform_tools/no_results.py": frozenset(
        {"platform_no_results"}
    ),
    "services/router/src/contextunity/router/cortex/compiler/platform_tools/rlm.py": frozenset({"platform_rlm"}),
    "services/router/src/contextunity/router/cortex/compiler/platform_tools/suggest.py": frozenset(
        {"platform_suggest"}
    ),
    "services/router/src/contextunity/router/cortex/compiler/platform_tools/synthesizer.py": frozenset(
        {"platform_synthesizer"}
    ),
    "services/router/src/contextunity/router/cortex/dispatcher_agent/nodes/agent.py": frozenset({"dispatcher_agent"}),
    "services/router/src/contextunity/router/modules/transformers/keyphrases.py": frozenset({"keyphrase_extraction"}),
    "services/router/src/contextunity/router/modules/transformers/ner.py": frozenset({"ner_extraction"}),
}
ROUTER_GUIDANCE_CONTEXT_OWNER = "services/router/src/contextunity/router/modules/models/invocation_gateway.py"
ROUTER_GUIDANCE_GATEWAY_FACTORIES = {
    "services/router/src/contextunity/router/modules/models/runtime_gateway.py",
    "services/router/src/contextunity/router/modules/models/langchain_gateway.py",
}
ROUTER_MODEL_FACTORY_METHOD_NAMES = {"create_llm", "get_llm", "get_llm_with_fallback"}
ROUTER_DELIVERY_BOUNDARY_ALLOWLIST = {
    "services/router/src/contextunity/router/cortex/compiler/node_executors/federated.py",
    "services/router/src/contextunity/router/service/mixins/stream.py",
    "services/router/src/contextunity/router/service/server.py",
    "services/router/src/contextunity/router/service/stream_executors.py",
}


def _attribute_receiver_name(node: ast.expr) -> str | None:
    """Return a model receiver name through bound-call and attribute wrappers."""
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        if isinstance(node.value, ast.Name) and node.value.id == "self":
            return node.attr
        return _attribute_receiver_name(node.value)
    if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute):
        return _attribute_receiver_name(node.func.value)
    return None


def _assignment_target_names(node: ast.expr) -> set[str]:
    """Return local or ``self``-attribute identifiers assigned one model value."""
    if isinstance(node, ast.Name):
        return {node.id}
    if isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name) and node.value.id == "self":
        return {node.attr}
    return set()


def _annotation_mentions_model(annotation: ast.expr | None) -> bool:
    """Recognize Router-owned model boundary annotations without import resolution."""
    if isinstance(annotation, ast.Name):
        return annotation.id in {"BaseLLM", "FallbackModel", "ToolBoundModelAdapter"}
    if isinstance(annotation, ast.Attribute):
        return annotation.attr in {"BaseLLM", "FallbackModel", "ToolBoundModelAdapter"}
    return False


def _is_model_factory_call(node: ast.expr | None) -> bool:
    """Recognize known registry calls that return a Router model boundary."""
    return (
        isinstance(node, ast.Call)
        and isinstance(node.func, ast.Attribute)
        and node.func.attr in ROUTER_MODEL_FACTORY_METHOD_NAMES
    )


def _is_model_receiver(node: ast.expr, model_names: set[str]) -> bool:
    """Follow aliases, known factories, and bound-runnable wrappers."""
    receiver_name = _attribute_receiver_name(node)
    if receiver_name in model_names:
        return True
    if _is_model_factory_call(node):
        return True
    return (
        isinstance(node, ast.Call)
        and isinstance(node.func, ast.Attribute)
        and _is_model_receiver(node.func.value, model_names)
    )


def _model_receiver_names(tree: ast.AST) -> set[str]:
    """Follow model-factory assignments and aliases before checking direct calls."""
    assignments = [node for node in ast.walk(tree) if isinstance(node, (ast.Assign, ast.AnnAssign))]
    model_names: set[str] = set()

    for node in ast.walk(tree):
        if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        for argument in (*node.args.posonlyargs, *node.args.args, *node.args.kwonlyargs):
            if _annotation_mentions_model(argument.annotation):
                model_names.add(argument.arg)

    changed = True
    while changed:
        changed = False
        for assignment in assignments:
            value = assignment.value
            targets: set[str] = set()
            if isinstance(assignment, ast.Assign):
                for target in assignment.targets:
                    targets.update(_assignment_target_names(target))
            else:
                targets.update(_assignment_target_names(assignment.target))
            is_factory_call = _is_model_factory_call(value)
            receiver_name = _attribute_receiver_name(value) if value is not None else None
            if targets and (is_factory_call or receiver_name in model_names):
                previous_count = len(model_names)
                model_names.update(targets)
                changed = changed or len(model_names) > previous_count
    return model_names


@pytest.mark.parametrize(
    ("source", "receiver_name"),
    (
        (
            "self._model = model_registry.create_llm('test/model')\nself._model.generate(request)",
            "_model",
        ),
        (
            "llm = model_registry.create_llm('test/model')\n"
            "candidate = llm\n"
            "candidate.bind_tools(tools).ainvoke(messages)",
            "candidate",
        ),
        (
            "llm = model_registry.get_llm_with_fallback('test/model')\nllm.stream(request)",
            "llm",
        ),
    ),
)
def test_router_model_invocation_guard_reaches_wrapped_receivers(
    source: str,
    receiver_name: str,
) -> None:
    """Reject direct calls hidden behind common bound-model wrappers."""
    tree = ast.parse(source)
    call = next(
        node
        for node in ast.walk(tree)
        if isinstance(node, ast.Call)
        and isinstance(node.func, ast.Attribute)
        and node.func.attr in ROUTER_MODEL_METHOD_NAMES
    )
    assert isinstance(call.func, ast.Attribute)
    assert _attribute_receiver_name(call.func.value) == receiver_name
    assert receiver_name in _model_receiver_names(tree)


@pytest.mark.parametrize(
    "source",
    (
        "model_registry.get_llm('test/model').generate(request)",
        "model_registry.get_llm_with_fallback('test/model').bind_tools(tools).ainvoke(messages)",
    ),
)
def test_router_model_invocation_guard_reaches_direct_registry_results(source: str) -> None:
    """Reject direct calls made on a registry result without an alias."""
    tree = ast.parse(source)
    call = next(
        node
        for node in ast.walk(tree)
        if isinstance(node, ast.Call)
        and isinstance(node.func, ast.Attribute)
        and node.func.attr in ROUTER_MODEL_METHOD_NAMES
    )
    assert isinstance(call.func, ast.Attribute)
    assert _is_model_receiver(call.func.value, _model_receiver_names(tree))


def test_router_model_invocations_stay_in_gateway_or_provider_adapters() -> None:
    """Reject direct Router model/bound-runnable calls outside adapters."""
    router_root = SERVICES_DIR / "router" / "src" / "contextunity" / "router"
    violations: list[str] = []
    for filepath in collect_python_files(router_root):
        relative_path = filepath.relative_to(MONOREPO_ROOT).as_posix()
        if relative_path in ROUTER_MODEL_GATEWAY_ADAPTER_ROOTS or relative_path.startswith(
            ROUTER_MODEL_GATEWAY_ADAPTER_PREFIXES
        ):
            continue
        tree = ast.parse(filepath.read_text(encoding="utf-8"), filename=str(filepath))
        model_receivers = _model_receiver_names(tree)
        for node in ast.walk(tree):
            if not isinstance(node, ast.Call) or not isinstance(node.func, ast.Attribute):
                continue
            receiver_name = _attribute_receiver_name(node.func.value)
            if _is_model_receiver(node.func.value, model_receivers) and node.func.attr in ROUTER_MODEL_METHOD_NAMES:
                display_name = receiver_name or "<registry-model>"
                violations.append(f"{relative_path}:{node.lineno}:{display_name}.{node.func.attr}")

    assert not violations, (
        "Router model invocation must use ModelInvocationGateway; direct calls are allowed only "
        f"inside gateway/provider adapters: {violations}"
    )


def test_external_telemetry_profile_owns_the_only_export_boundary() -> None:
    """Forbid alternate OTLP clients and project-owned destinations."""
    router_root = SERVICES_DIR / "router" / "src" / "contextunity" / "router"
    otlp_owner = router_root / "modules" / "observability" / "otlp_profile.py"
    violations: list[str] = []
    for path in router_root.rglob("*.py"):
        if path == otlp_owner:
            continue
        source = path.read_text(encoding="utf-8")
        if "OTLPSpanExporter(" in source or "TracerProvider(" in source:
            violations.append(str(path.relative_to(MONOREPO_ROOT)))
    assert not violations, "alternate OTLP providers bypass profile isolation: " + ", ".join(violations)

    manifest_source = (
        MONOREPO_ROOT / "packages" / "core" / "src" / "contextunity" / "core" / "manifest" / "models.py"
    ).read_text(encoding="utf-8")
    tracing_block = manifest_source.split("class ObservabilityTracingConfig", 1)[1].split("# Core Project", 1)[0]
    for forbidden in ("endpoint", "credential", "authorization", "header"):
        assert f"\n    {forbidden}:" not in tracing_block


def test_router_guidance_origin_and_policy_cannot_be_caller_controlled() -> None:
    """Require named origins and one gateway-owned policy resolution path."""
    router_root = SERVICES_DIR / "router" / "src" / "contextunity" / "router"
    violations: list[str] = []
    owned_origins: set[str] = set()
    for origins in ROUTER_GUIDANCE_ORIGIN_CALLSITES.values():
        owned_origins.update(origins)
    if owned_origins != ROUTER_GUIDANCE_ORIGIN_CONSTRUCTORS:
        missing = sorted(ROUTER_GUIDANCE_ORIGIN_CONSTRUCTORS - owned_origins)
        unknown = sorted(owned_origins - ROUTER_GUIDANCE_ORIGIN_CONSTRUCTORS)
        violations.append(f"origin-ownership-registry:missing={missing}:unknown={unknown}")
    forbidden_keywords = {
        "origin",
        "invocation_origin",
        "purpose",
        "invocation_purpose",
        "mode",
        "outcome",
        "guidance",
        "agentic_guidance",
        "guidance_mode",
        "descriptor",
        "artifact_id",
        "artifact_version",
        "artifact_digest",
        "content_digest",
        "policy_version",
        "policy_digest",
        "release_id",
    }

    for filepath in collect_python_files(router_root):
        relative_path = filepath.relative_to(MONOREPO_ROOT).as_posix()
        tree = ast.parse(filepath.read_text(encoding="utf-8"), filename=str(filepath))
        for node in ast.walk(tree):
            if not isinstance(node, ast.Call):
                continue
            function_name = (
                node.func.id
                if isinstance(node.func, ast.Name)
                else node.func.attr
                if isinstance(node.func, ast.Attribute)
                else None
            )
            if function_name == "ModelInvocationContext" and relative_path != ROUTER_GUIDANCE_CONTEXT_OWNER:
                violations.append(f"{relative_path}:{node.lineno}:direct-context-construction")
            if (
                isinstance(node.func, ast.Attribute)
                and isinstance(node.func.value, ast.Name)
                and node.func.value.id == "ModelInvocationContext"
                and node.func.attr in {"model_validate", "model_construct"}
                and relative_path != ROUTER_GUIDANCE_CONTEXT_OWNER
            ):
                violations.append(f"{relative_path}:{node.lineno}:generic-context-factory")
            if function_name == "model_copy":
                for keyword in node.keywords:
                    if keyword.arg != "update" or not isinstance(keyword.value, ast.Dict):
                        continue
                    update_keys = {
                        key.value
                        for key in keyword.value.keys
                        if isinstance(key, ast.Constant) and isinstance(key.value, str)
                    }
                    mutated_policy = sorted(update_keys & forbidden_keywords)
                    if mutated_policy:
                        violations.append(f"{relative_path}:{node.lineno}:policy-mutation={','.join(mutated_policy)}")
            if function_name == "ModelInvocationGateway" and relative_path not in ROUTER_GUIDANCE_GATEWAY_FACTORIES:
                violations.append(f"{relative_path}:{node.lineno}:alternate-gateway-construction")
            if function_name in ROUTER_GUIDANCE_ORIGIN_CONSTRUCTORS:
                allowed_origins = ROUTER_GUIDANCE_ORIGIN_CALLSITES.get(relative_path, frozenset())
                if function_name not in allowed_origins:
                    violations.append(f"{relative_path}:{node.lineno}:origin-not-owned={function_name}")
                keyword_names = {keyword.arg for keyword in node.keywords if keyword.arg is not None}
                caller_policy = sorted(keyword_names & forbidden_keywords)
                if caller_policy:
                    violations.append(f"{relative_path}:{node.lineno}:origin-policy={','.join(caller_policy)}")

            gateway_receiver = False
            if isinstance(node.func, ast.Attribute):
                receiver_name = _attribute_receiver_name(node.func.value)
                gateway_receiver = receiver_name == "gateway"
                if isinstance(node.func.value, ast.Call):
                    factory = node.func.value.func
                    factory_name = (
                        factory.id
                        if isinstance(factory, ast.Name)
                        else factory.attr
                        if isinstance(factory, ast.Attribute)
                        else None
                    )
                    gateway_receiver = gateway_receiver or factory_name in {
                        "create_runtime_model_invocation_gateway",
                        "create_langchain_model_invocation_gateway",
                    }
            if function_name in ROUTER_GUIDANCE_GATEWAY_METHOD_NAMES and gateway_receiver:
                keyword_names = {keyword.arg for keyword in node.keywords if keyword.arg is not None}
                if "context" not in keyword_names and relative_path != ROUTER_GUIDANCE_CONTEXT_OWNER:
                    violations.append(f"{relative_path}:{node.lineno}:missing-origin-context")
                caller_policy = sorted(keyword_names & forbidden_keywords)
                if caller_policy:
                    violations.append(f"{relative_path}:{node.lineno}:caller-policy={','.join(caller_policy)}")

    assert not violations, (
        "Router model callers must use named origin constructors and cannot construct or override "
        f"the guidance policy: {violations}"
    )


def _delivery_manager_execute_calls(tree: ast.AST) -> list[ast.Call]:
    """Find execute calls on receivers derived from the delivery manager factory."""
    manager_names: set[str] = set()
    guarded_factories = {
        "StreamExecutorManager",
        "get_stream_executor_manager",
        "_get_stream_executor_manager",
    }
    factory_names = set(guarded_factories)
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            for argument in (*node.args.posonlyargs, *node.args.args, *node.args.kwonlyargs):
                annotation = argument.annotation
                if (
                    isinstance(annotation, ast.Name)
                    and annotation.id == "StreamExecutorManager"
                    or isinstance(annotation, ast.Attribute)
                    and annotation.attr == "StreamExecutorManager"
                ):
                    manager_names.add(argument.arg)
        if isinstance(node, ast.ImportFrom):
            for alias in node.names:
                if alias.name in guarded_factories:
                    factory_names.add(alias.asname or alias.name)
    assignments = [node for node in ast.walk(tree) if isinstance(node, (ast.Assign, ast.AnnAssign))]
    changed = True
    while changed:
        changed = False
        for assignment in assignments:
            if isinstance(assignment, ast.Assign):
                if len(assignment.targets) != 1:
                    continue
                target = assignment.targets[0]
                value = assignment.value
            else:
                target = assignment.target
                value = assignment.value
            targets = _assignment_target_names(target)
            if not targets or value is None:
                continue
            factory_alias = (
                isinstance(value, ast.Name)
                and value.id in factory_names
                or isinstance(value, ast.Attribute)
                and value.attr in guarded_factories
            )
            if factory_alias:
                previous = len(factory_names)
                factory_names.update(targets)
                changed = changed or len(factory_names) > previous
                continue
            factory = isinstance(value, ast.Call) and (
                isinstance(value.func, ast.Name)
                and value.func.id in factory_names
                or isinstance(value.func, ast.Attribute)
                and value.func.attr in guarded_factories
            )
            alias = _attribute_receiver_name(value) in manager_names
            if factory or alias:
                previous = len(manager_names)
                manager_names.update(targets)
                changed = changed or len(manager_names) > previous

    def is_manager_receiver(node: ast.expr) -> bool:
        if _attribute_receiver_name(node) in manager_names:
            return True
        return isinstance(node, ast.Call) and (
            isinstance(node.func, ast.Name)
            and node.func.id in factory_names
            or isinstance(node.func, ast.Attribute)
            and node.func.attr in guarded_factories
        )

    return [
        node
        for node in ast.walk(tree)
        if isinstance(node, ast.Call)
        and isinstance(node.func, ast.Attribute)
        and node.func.attr == "execute"
        and is_manager_receiver(node.func.value)
    ]


def _delivery_manager_execute_lines(tree: ast.AST) -> list[int]:
    return [call.lineno for call in _delivery_manager_execute_calls(tree)]


@pytest.mark.parametrize(
    "source",
    [
        "manager = get_stream_executor_manager()\nalias = manager\nawait alias.execute('p', 't', {})",
        "self.manager = module.get_stream_executor_manager()\nawait self.manager.execute('p', 't', {})",
        "await module.get_stream_executor_manager().execute('p', 't', {})",
        "manager: StreamExecutorManager = get_stream_executor_manager()\nawait manager.execute('p', 't', {})",
        "from contextunity.router.service.stream_executors import get_stream_executor_manager as factory\nmanager = factory()\nawait manager.execute('p', 't', {})",
        "factory = get_stream_executor_manager\nmanager = factory()\nawait manager.execute('p', 't', {})",
        "async def bypass(manager: StreamExecutorManager):\n    await manager.execute('p', 't', {})",
        "factory = module.get_stream_executor_manager\nmanager = factory()\nawait manager.execute('p', 't', {})",
    ],
)
def test_delivery_manager_guard_detects_direct_and_aliased_execute_calls(source: str) -> None:
    """Fail if alias/factory/annotation bypasses stop being visible to the production scan."""
    assert _delivery_manager_execute_lines(ast.parse(source))


def _is_descendant_of(
    node: ast.AST,
    ancestor: ast.AST,
    parent_by_node: dict[ast.AST, ast.AST],
) -> bool:
    current: ast.AST | None = node
    while current is not None:
        if current is ancestor:
            return True
        current = parent_by_node.get(current)
    return False


def test_federated_delivery_manager_stays_behind_closed_gateway_boundaries() -> None:
    """Prevent new direct manager owners and alternate delivery paths."""
    router_root = SERVICES_DIR / "router" / "src" / "contextunity" / "router"
    violations: list[str] = []
    guarded_names = {"StreamExecutorManager", "get_stream_executor_manager", "_get_stream_executor_manager"}
    for filepath in collect_python_files(router_root):
        relative_path = filepath.relative_to(MONOREPO_ROOT).as_posix()
        tree = ast.parse(filepath.read_text(encoding="utf-8"), filename=str(filepath))
        execute_lines = _delivery_manager_execute_lines(tree)
        if execute_lines and relative_path != (
            "services/router/src/contextunity/router/cortex/compiler/node_executors/federated.py"
        ):
            violations.extend(f"{relative_path}:{line}:delivery-manager.execute" for line in execute_lines)
        if relative_path in ROUTER_DELIVERY_BOUNDARY_ALLOWLIST:
            continue
        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom) and node.module == ("contextunity.router.service.stream_executors"):
                for alias in node.names:
                    if alias.name in guarded_names:
                        violations.append(f"{relative_path}:{node.lineno}:import {alias.name}")
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
                if node.func.id in guarded_names:
                    violations.append(f"{relative_path}:{node.lineno}:{node.func.id}()")

    federated_path = router_root / "cortex" / "compiler" / "node_executors" / "federated.py"
    federated_tree = ast.parse(federated_path.read_text(encoding="utf-8"))
    execute_calls = _delivery_manager_execute_calls(federated_tree)
    assert len(execute_calls) == 1
    parent_by_node = {child: parent for parent in ast.walk(federated_tree) for child in ast.iter_child_nodes(parent)}
    enclosing: ast.AST | None = execute_calls[0]
    while enclosing is not None and not isinstance(enclosing, ast.AsyncFunctionDef):
        enclosing = parent_by_node.get(enclosing)
    assert isinstance(enclosing, ast.AsyncFunctionDef) and enclosing.name == "_execute"
    owner = parent_by_node.get(enclosing)
    while owner is not None and not isinstance(owner, ast.AsyncFunctionDef):
        owner = parent_by_node.get(owner)
    assert isinstance(owner, ast.AsyncFunctionDef) and owner.name == "federated_executor"

    telemetry_calls = [
        node
        for node in ast.walk(federated_tree)
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == "tool_telemetry"
    ]
    assert any(
        any(
            keyword.arg == "execute_fn" and isinstance(keyword.value, ast.Name) and keyword.value.id == "_execute"
            for keyword in call.keywords
        )
        for call in telemetry_calls
        if _is_descendant_of(call, owner, parent_by_node)
    ), "federated manager operation must remain the execute_fn owned by ToolInvocationGateway"

    assert not violations, (
        "Federated delivery must enter ToolInvocationGateway and the closed delivery adapter; "
        f"new StreamExecutorManager owners are forbidden: {violations}"
    )


def test_router_execution_has_no_incremental_or_active_trace_control_calls() -> None:
    """Execution Trace remains a terminal-only product record."""
    execution_root = SERVICES_DIR / "router" / "src" / "contextunity" / "router" / "service" / "mixins" / "execution"
    forbidden_calls = {"StartTrace", "AppendSteps", "GetTraces", "start_trace", "append_steps"}
    violations: list[str] = []
    for filepath in collect_python_files(execution_root):
        tree = ast.parse(filepath.read_text(encoding="utf-8"), filename=str(filepath))
        for node in ast.walk(tree):
            if not isinstance(node, ast.Call):
                continue
            function = node.func
            name = function.attr if isinstance(function, ast.Attribute) else None
            if name in forbidden_calls:
                rel = filepath.relative_to(MONOREPO_ROOT)
                violations.append(f"{rel}:{node.lineno}:{name}")

    assert not violations, f"Router execution must not start/append traces or poll active state: {violations}"


def test_vendor_callback_sdk_is_structurally_absent() -> None:
    """Vendor observability is OTLP-only; no Python callback/SDK seam may return."""
    router_root = MONOREPO_ROOT / "services" / "router"
    observability = router_root / "src" / "contextunity" / "router" / "modules" / "observability"
    assert not (observability / "langfuse.py").exists()
    assert not (observability / "langfuse_client.py").exists()

    forbidden_symbols = (
        "get_langfuse_callbacks",
        "LangfuseRequestCtx",
        "langfuse.openai",
        "LANGFUSE_SECRET_KEY",
        "LANGFUSE_PUBLIC_KEY",
    )
    for path in (router_root / "src").rglob("*.py"):
        source = path.read_text(encoding="utf-8")
        assert not any(symbol in source for symbol in forbidden_symbols), path

    dependency_files = (
        router_root / "pyproject.toml",
        MONOREPO_ROOT / "services" / "brain" / "pyproject.toml",
        MONOREPO_ROOT / "uv.lock",
    )
    for path in dependency_files:
        assert "langfuse" not in path.read_text(encoding="utf-8").lower(), path
