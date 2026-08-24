"""Architecture conformance tests for all ContextUnity services.

These tests enforce architectural invariants across the ENTIRE monorepo:

1. NO direct os.environ/os.getenv for settings that should come from config
2. NO duplicated SecurityConfig — must extend SharedSecurityConfig or be clearly scoped
3. ALL services must have proper __all__ exports
4. ALL gRPC services must use contextunity.core proto stubs
5. NO hardcoded secrets, passwords, or API keys in source code
6. Token handling must use contextunity.core.token_utils, not inline crypto
7. JSON/YAML parsing in packages/core must go through contextunity.core.parsing
8. SDK transport layers must use sdk.payload getters, not raw payload .get()

Run:
    uv run pytest tests/test_architecture_conformance.py -v
"""

from __future__ import annotations

import ast
import re
from pathlib import Path

import pytest

pytestmark = pytest.mark.contract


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


# Root of the monorepo
MONOREPO_ROOT = Path(__file__).parent.parent
SERVICES_DIR = MONOREPO_ROOT / "services"
EXTENSIONS_DIR = MONOREPO_ROOT / "extensions"
PACKAGES_DIR = MONOREPO_ROOT / "packages"

# Services to scan (directory names under services/)
SERVICE_NAMES = [
    "brain",
    "router",
    "shield",
    "view",
    "worker",
    "zero",
    "spatial",
    "workshop",
]

# Extensions to scan (directory names under extensions/)
EXTENSION_NAMES = [
    "commerce",
    "rag",
    "django-grid",
]

# Packages to scan (directory names under packages/)
PACKAGE_NAMES = [
    "core",
    "cli",
]

# Env vars that MUST come from config, never direct os.getenv
FORBIDDEN_GETENV_PATTERNS = [
    r"os\.getenv\(",
    r"os\.environ\.get",
    r"os\.environ\[",
]

# Files where config loading IS allowed (the config modules themselves)
CONFIG_ALLOWLIST = {
    "config.py",
    "factory.py",  # contextunity.core.config.factory (env → SharedConfig)
    "env.py",  # contextunity.core.config.env (get_env, read_credential)
    "loader.py",  # contextunity.core.config.loader (file discovery, CU_*_CONFIG_FILE env)
    "settings.py",  # Django settings
    "guard.py",  # BOOTSTRAP EXCEPTION for CU_SHIELD_ENABLED
    "base.py",  # Pydantic base config classes
    "env_store.py",  # contextunity.shield secret resolution
    "app_settings.py",  # RAG pydantic-settings loader
}

# Bootstrap-only exceptions: specific file paths (relative to monorepo root)
# where limited os.environ access is allowed for process bootstrap (dotenv
# loading) OR for code-generation templates where the
# emitted (not executed) code contains ``os.getenv`` calls.
BOOTSTRAP_FILE_ALLOWLIST = {
    # Local CLI: scoped process environment for supervised child services.
    "packages/cli/src/contextunity/cli/local/runtime_env.py",
    # Shield CLI: inline .env bootstrap loader.
    "services/shield/src/contextunity/shield/cli.py",
    # Workshop: Jinja templates that *emit* generated code containing os.getenv.
    "services/workshop/src/contextunity/workshop/compiler/codegen.py",
}

# Patterns that indicate hardcoded secrets
SECRET_PATTERNS = [
    r'(?:password|passwd|secret|api_key|apikey)\s*=\s*["\'][^"\']{8,}["\']',
]

# Files to exclude from scanning
EXCLUDE_PATTERNS = {
    "__pycache__",
    ".pyc",
    "node_modules",
    ".git",
    "migrations",
    "_pb2.py",  # Generated gRPC code
    "_pb2_grpc.py",  # Generated gRPC code
}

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
LEGACY_TOOL_DELIVERY_ACTIONS = {"ready", "execute", "result", "error"}


def _collect_python_files(src_dir: Path) -> list[Path]:
    """Recursively collect non-generated Python files under src_dir."""
    if not src_dir.exists():
        return []
    files: list[Path] = []
    for path in src_dir.rglob("*.py"):
        if any(excl in str(path) for excl in EXCLUDE_PATTERNS):
            continue
        files.append(path)
    return files


def _get_python_files(service_name: str) -> list[Path]:
    """Get all Python files for a service (src only, not tests)."""
    return _collect_python_files(SERVICES_DIR / service_name / "src")


def _get_all_python_files() -> list[Path]:
    """Get all Python source files across services, extensions, and packages."""
    all_files: list[Path] = []
    for service in SERVICE_NAMES:
        all_files.extend(_get_python_files(service))
    for ext in EXTENSION_NAMES:
        all_files.extend(_collect_python_files(EXTENSIONS_DIR / ext / "src"))
    for pkg in PACKAGE_NAMES:
        all_files.extend(_collect_python_files(PACKAGES_DIR / pkg / "src"))
    return all_files


def _get_all_test_python_files() -> list[Path]:
    """Get root, service, extension, and package Python tests."""
    roots = [MONOREPO_ROOT / "tests"]
    roots.extend(SERVICES_DIR / service / "tests" for service in SERVICE_NAMES)
    roots.extend(EXTENSIONS_DIR / extension / "tests" for extension in EXTENSION_NAMES)
    roots.extend(PACKAGES_DIR / package / "tests" for package in PACKAGE_NAMES)
    return sorted({path for root in roots for path in _collect_python_files(root)})


def _retired_brain_test_surface_names(source: str, retired_names: set[str]) -> set[str]:
    """Find structural retired Brain RPC use without banning unrelated prose/APIs."""
    if not any(name in source for name in retired_names):
        return set()
    tree = ast.parse(source)
    found: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Attribute) and node.attr in retired_names:
            found.add(node.attr)
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            if node.name in retired_names:
                found.add(node.name)
            docstring = ast.get_docstring(node, clean=False) or ""
            if "Brain" in docstring:
                found.update(name for name in retired_names if re.search(rf"\b{name}\b", docstring))
        if not isinstance(node, ast.Call):
            continue
        function = node.func
        if (
            isinstance(function, ast.Name)
            and function.id == "getattr"
            and len(node.args) >= 2
            and isinstance(node.args[1], ast.Constant)
            and node.args[1].value in retired_names
        ):
            found.add(str(node.args[1].value))
        if (
            isinstance(function, ast.Name)
            and function.id in {"_extract_rpc_name", "_make_details"}
            and node.args
            and isinstance(node.args[0], ast.Constant)
            and isinstance(node.args[0].value, str)
        ):
            rpc_name = node.args[0].value.rsplit("/", maxsplit=1)[-1]
            if rpc_name in retired_names:
                found.add(rpc_name)
    return found


def _rpc_permission_map_keys(source: str) -> set[str]:
    """Read literal RPC_PERMISSION_MAP keys from the Brain authorization boundary."""
    tree = ast.parse(source)
    for node in tree.body:
        if not isinstance(node, ast.AnnAssign) or not isinstance(node.target, ast.Name):
            continue
        if node.target.id != "RPC_PERMISSION_MAP" or not isinstance(node.value, ast.Dict):
            continue
        return {
            str(key.value) for key in node.value.keys if isinstance(key, ast.Constant) and isinstance(key.value, str)
        }
    return set()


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
            targets = (
                set().union(*(_assignment_target_names(target) for target in assignment.targets))
                if isinstance(assignment, ast.Assign)
                else _assignment_target_names(assignment.target)
            )
            is_factory_call = _is_model_factory_call(value)
            receiver_name = _attribute_receiver_name(value) if value is not None else None
            if targets and (is_factory_call or receiver_name in model_names):
                previous_count = len(model_names)
                model_names.update(targets)
                changed = changed or len(model_names) > previous_count
    return model_names


def test_router_model_invocations_stay_in_gateway_or_provider_adapters() -> None:
    """Reject direct Router model/bound-runnable calls outside adapters."""
    router_root = SERVICES_DIR / "router" / "src" / "contextunity" / "router"
    violations: list[str] = []
    for filepath in _collect_python_files(router_root):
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


def test_external_telemetry_has_one_profile_owned_export_boundary() -> None:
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

    finalizer_source = (router_root / "service" / "mixins" / "execution" / "runtime_evidence_finalizer.py").read_text(
        encoding="utf-8"
    )
    assert finalizer_source.index("if _receipt_matches_snapshot(receipt, snapshot):") < finalizer_source.index(
        "export_terminal_trace_optional("
    )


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

    for filepath in _collect_python_files(router_root):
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
    for filepath in _collect_python_files(router_root):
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
    assert _delivery_manager_execute_lines(ast.parse(source))


def test_legacy_tool_delivery_action_maps_cannot_reappear_in_source() -> None:
    """Permanently reject the retired ad-hoc action-map protocol."""
    violations: list[str] = []
    for filepath in _get_all_python_files():
        tree = ast.parse(filepath.read_text(encoding="utf-8"), filename=str(filepath))
        relative_path = filepath.relative_to(MONOREPO_ROOT).as_posix()
        for node in ast.walk(tree):
            if not isinstance(node, ast.Dict):
                continue
            pairs = zip(node.keys, node.values, strict=True)
            for key, value in pairs:
                if (
                    isinstance(key, ast.Constant)
                    and key.value == "action"
                    and isinstance(value, ast.Constant)
                    and value.value in LEGACY_TOOL_DELIVERY_ACTIONS
                ):
                    violations.append(f"{relative_path}:{node.lineno}:action={value.value}")

    assert not violations, f"Legacy federated action-map protocol is forbidden: {violations}"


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


def test_router_execution_has_no_incremental_or_active_trace_control_calls() -> None:
    """Execution Trace remains a terminal-only product record."""
    execution_root = SERVICES_DIR / "router" / "src" / "contextunity" / "router" / "service" / "mixins" / "execution"
    forbidden_calls = {"StartTrace", "AppendSteps", "GetTraces", "start_trace", "append_steps"}
    violations: list[str] = []
    for filepath in _collect_python_files(execution_root):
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


def test_forge_legacy_documentation_queue_cannot_reappear() -> None:
    """Generic Forge jobs are the sole documentation maintenance queue authority."""
    legacy = SERVICES_DIR / "forge" / "src" / "contextunity" / "forge" / "lab" / "mcp" / "tools" / "doc_jobs.py"
    assert not legacy.exists()
    cli = (SERVICES_DIR / "forge" / "src" / "contextunity" / "forge" / "cli" / "docs.py").read_text(encoding="utf-8")
    assert "doc_jobs" not in cli
    assert "DocJobQueue" not in cli
    assert "open_doc_job_queue" not in cli


def test_forge_workspace_jobs_have_one_generic_worker_and_code_map_publisher() -> None:
    """Forge maintenance effects stay behind the generic worker and durable handler."""
    forge_root = SERVICES_DIR / "forge" / "src" / "contextunity" / "forge"
    legacy_root = forge_root / "local_evidence"
    if legacy_root.exists():
        assert not any(legacy_root.rglob("*.py"))
    assert (forge_root / "jobs" / "worker.py").is_file()

    direct_builds: list[str] = []
    for filepath in _collect_python_files(forge_root):
        tree = ast.parse(filepath.read_text(encoding="utf-8"), filename=str(filepath))
        for node in ast.walk(tree):
            if not isinstance(node, ast.Call) or not isinstance(node.func, ast.Attribute):
                continue
            if (
                isinstance(node.func.value, ast.Name)
                and node.func.value.id == "index_builder"
                and node.func.attr == "build"
            ):
                direct_builds.append(f"{filepath.relative_to(MONOREPO_ROOT)}:{node.lineno}")

    assert len(direct_builds) == 1
    assert direct_builds[0].startswith("services/forge/src/contextunity/forge/workspace/code_map/refresh_job.py:")
    docs_cli = (forge_root / "cli" / "docs.py").read_text(encoding="utf-8")
    assert "ForgeJobRegistry(" not in docs_cli
    assert "forge-doc-worker.lock" not in docs_cli


def test_forge_workspace_and_jobs_facades_stay_below_god_module_limit() -> None:
    """Review-remediation facades must not re-accumulate unrelated owners."""
    forge_root = SERVICES_DIR / "forge" / "src" / "contextunity" / "forge"
    split_modules = [
        forge_root / "workspace" / name
        for name in (
            "service.py",
            "identity.py",
            "ast_search.py",
            "checkpoint_admission.py",
            "checkpoint_service.py",
            "checkpoint_support.py",
            "code_map_service.py",
        )
    ]
    split_modules.extend((forge_root / "jobs").glob("repository*.py"))
    limits = {path: 400 for path in split_modules}
    violations = {
        str(path.relative_to(MONOREPO_ROOT)): len(path.read_text(encoding="utf-8").splitlines())
        for path, limit in limits.items()
        if len(path.read_text(encoding="utf-8").splitlines()) > limit
    }
    assert not violations, f"Forge facades exceed owner boundary: {violations}"


def test_braincell_legacy_public_surface_cannot_reappear() -> None:
    """Retire replaced BrainCell and legacy graph RPC/SDK names."""
    retired = {
        "".join(("Query", "Memory")),
        "".join(("Search", "Payload")),
        "".join(("Upsert", "Payload")),
    }
    retired_graph_rpcs = {"".join(("Graph", "Search")), "".join(("Create", "KGRelation"))}
    retired_rpcs = {
        "".join(("Search",)),
        "".join(("Upsert",)),
        *retired,
        *retired_graph_rpcs,
    }
    retired_call_names = {name for name in retired_rpcs if not name.endswith("Payload")}
    proto = PACKAGES_DIR / "core" / "protos" / "brain.proto"
    proto_text = proto.read_text(encoding="utf-8")
    violations = [
        f"{proto.relative_to(MONOREPO_ROOT)}:{name}"
        for name in retired_rpcs
        if re.search(rf"\brpc\s+{re.escape(name)}\b", proto_text)
    ]
    for retained in ("UpsertCell", "QueryCells", "GetCell"):
        assert re.search(rf"\brpc\s+{retained}\b", proto_text), f"retained RPC missing: {retained}"

    brain_sdk_root = PACKAGES_DIR / "core" / "src" / "contextunity" / "core" / "sdk" / "clients" / "brain"
    runtime_roots = (
        brain_sdk_root,
        SERVICES_DIR / "brain" / "src" / "contextunity" / "brain" / "payloads",
        SERVICES_DIR / "brain" / "src" / "contextunity" / "brain" / "service" / "handlers",
        SERVICES_DIR / "router" / "src",
        SERVICES_DIR / "forge" / "src",
        MONOREPO_ROOT / "extensions" / "commerce" / "src",
    )
    runtime_files = [
        *(filepath for root in runtime_roots for filepath in root.rglob("*.py")),
        PACKAGES_DIR / "core" / "src" / "contextunity" / "core" / "sdk" / "contextunit.py",
    ]
    for filepath in runtime_files:
        content = filepath.read_text(encoding="utf-8", errors="replace")
        for name in retired:
            if re.search(rf"\b{re.escape(name)}\b", content):
                violations.append(f"{filepath.relative_to(MONOREPO_ROOT)}:{name}")
        needs_ast_scan = any(name in content for name in retired_call_names) or (
            filepath.is_relative_to(brain_sdk_root)
            and any(name in content for name in ("search", "upsert", "query_memory"))
        )
        if not needs_ast_scan:
            continue
        tree = ast.parse(content, filename=str(filepath))
        for node in ast.walk(tree):
            if isinstance(node, ast.Call):
                function = node.func
                if isinstance(function, ast.Attribute) and function.attr in retired_call_names:
                    violations.append(f"{filepath.relative_to(MONOREPO_ROOT)}:{node.lineno}:{function.attr}")
                if (
                    isinstance(function, ast.Name)
                    and function.id == "getattr"
                    and len(node.args) >= 2
                    and isinstance(node.args[1], ast.Constant)
                    and node.args[1].value in retired_call_names
                ):
                    violations.append(f"{filepath.relative_to(MONOREPO_ROOT)}:{node.lineno}:{node.args[1].value}")
            if (
                filepath.is_relative_to(brain_sdk_root)
                and isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
                and node.name in {"search", "upsert", "query_memory"}
            ):
                violations.append(f"{filepath.relative_to(MONOREPO_ROOT)}:{node.lineno}:{node.name}")

    interceptor = SERVICES_DIR / "brain" / "src" / "contextunity" / "brain" / "service" / "interceptors.py"
    assert _rpc_permission_map_keys('RPC_PERMISSION_MAP: dict[str, str] = {"Search": "brain:read"}') == {"Search"}
    permission_keys = _rpc_permission_map_keys(interceptor.read_text(encoding="utf-8"))
    for name in retired_call_names:
        if name in permission_keys:
            violations.append(f"{interceptor.relative_to(MONOREPO_ROOT)}:permission map:{name}")

    public_roots = (
        MONOREPO_ROOT / "docs" / "reference" / "api",
        MONOREPO_ROOT / "docs" / "policy",
        MONOREPO_ROOT / "website" / "src",
        MONOREPO_ROOT / ".agents" / "workflows",
        MONOREPO_ROOT / ".agents" / "skills" / "commerce-operations",
        MONOREPO_ROOT / ".agents" / "skills" / "router-integration",
    )
    for root in public_roots:
        assert root.is_dir(), f"public contract root is missing: {root.relative_to(MONOREPO_ROOT)}"
    public_files = [
        *(filepath for root in public_roots for filepath in root.rglob("*")),
        PACKAGES_DIR / "core" / "README.md",
        MONOREPO_ROOT / "docs" / "handoff" / "forgelibrarian_docs_seed.md",
    ]
    for filepath in public_files:
        if filepath.suffix not in {".md", ".mdx", ".d2"}:
            continue
        content = filepath.read_text(encoding="utf-8", errors="replace")
        for name in retired:
            if re.search(rf"\b{re.escape(name)}\b", content):
                violations.append(f"{filepath.relative_to(MONOREPO_ROOT)}:{name}")
        for name in retired_call_names:
            if re.search(
                rf"(?:\brpc\s+{re.escape(name)}\b|`{re.escape(name)}`|\.{re.escape(name)}\s*\()",
                content,
            ):
                violations.append(f"{filepath.relative_to(MONOREPO_ROOT)}:{name}")
        if re.search(r"\b(?:client|brain)\.(?:search|upsert)\s*\(", content):
            violations.append(f"{filepath.relative_to(MONOREPO_ROOT)}:retired SDK call")

    structural_examples = {
        "stub.Search(request)": {"Search"},
        'getattr(stub, "Upsert", None)(request)': {"Upsert"},
        "async def QueryMemory(request):\n    return request": {"QueryMemory"},
        '_make_details("Search", token=token)': {"Search"},
        '_extract_rpc_name("/brain.BrainService/Upsert")': {"Upsert"},
    }
    for source, expected in structural_examples.items():
        assert _retired_brain_test_surface_names(source, retired_call_names) == expected
    assert not _retired_brain_test_surface_names("client.search(request)", retired_call_names)

    test_files = _get_all_test_python_files()
    test_paths = {filepath.relative_to(MONOREPO_ROOT).as_posix() for filepath in test_files}
    assert any(path.startswith("tests/") for path in test_paths)
    assert any(path.startswith("services/brain/tests/") for path in test_paths)
    assert any(path.startswith("packages/core/tests/") for path in test_paths)
    assert any(path.startswith("extensions/commerce/tests/") for path in test_paths)
    for filepath in test_files:
        relative = filepath.relative_to(MONOREPO_ROOT).as_posix()
        found = _retired_brain_test_surface_names(
            filepath.read_text(encoding="utf-8", errors="replace"),
            retired_call_names,
        )
        for name in sorted(found):
            violations.append(f"{relative}:retired test surface:{name}")

    assert not violations, f"Retired BrainCell public surface reintroduced: {violations}"


def test_conversation_history_legacy_episode_surface_cannot_reappear() -> None:
    """Permit legacy table names only inside fail-closed migration code."""
    forbidden_runtime_names = {
        "AddEpisode",
        "GetRecentEpisodes",
        "GetOldEpisodes",
        "GetEpisodeStats",
        "RetentionCleanup",
        "AdminGetRelatedEpisodes",
        "AdminSearchEpisodes",
        "EpisodeRecord",
        "add_episode",
        "get_recent_episodes",
        "get_old_episodes",
        "get_episode_stats",
        "retention_cleanup",
        "search_episodes",
    }
    legacy_storage_names = {"episodic_events", "vec_episodic_events"}
    storage_migration_allowlist = {
        "services/brain/src/contextunity/brain/storage/postgres/schema.py",
        "services/brain/src/contextunity/brain/storage/sqlite/schema.py",
    }
    violations: list[str] = []

    proto = PACKAGES_DIR / "core" / "protos" / "brain.proto"
    proto_text = proto.read_text(encoding="utf-8")
    for name in forbidden_runtime_names:
        if re.search(rf"\b{re.escape(name)}\b", proto_text):
            violations.append(f"{proto.relative_to(MONOREPO_ROOT)}:{name}")

    for filepath in _get_all_python_files():
        rel_path = filepath.relative_to(MONOREPO_ROOT).as_posix()
        content = filepath.read_text(encoding="utf-8", errors="replace")
        for name in forbidden_runtime_names:
            if re.search(rf"\b{re.escape(name)}\b", content):
                violations.append(f"{rel_path}:{name}")
        if rel_path not in storage_migration_allowlist:
            for name in legacy_storage_names:
                if re.search(rf"\b{re.escape(name)}\b", content):
                    violations.append(f"{rel_path}:{name}")

    assert not violations, (
        f"Legacy Episode contracts/callers/storage may exist only as explicit migration evidence: {violations}"
    )


# =========================================
# Local auth posture is a CLI-owned boundary
# =========================================


def test_local_auth_posture_has_no_service_or_deployment_switch() -> None:
    """Only ``contextunity.cli.local`` may activate the simplified runtime."""
    cli_local_root = "packages/cli/src/contextunity/cli/local/"
    cli_local_commands = {"packages/cli/src/contextunity/cli/commands/local_auth.py"}
    activation_import = "contextunity.cli.local.activation"
    local_mode_writes = (
        re.compile(r"\blocal_mode\s*=\s*True\b"),
        re.compile(r"[\"']local_mode[\"']\s*:\s*True\b"),
    )
    violations: list[str] = []

    for filepath in _get_all_python_files():
        rel_path = filepath.relative_to(MONOREPO_ROOT).as_posix()
        if rel_path.startswith(cli_local_root) or rel_path in cli_local_commands:
            continue
        content = filepath.read_text(encoding="utf-8", errors="replace")
        if activation_import in content or any(pattern.search(content) for pattern in local_mode_writes):
            violations.append(rel_path)

    deployment_files = [MONOREPO_ROOT / "docker-compose.yml"]
    deployment_files.extend(path for path in (MONOREPO_ROOT / "infrastructure").rglob("*") if path.is_file())
    for pattern in ("*.env*", "*.yml", "*.yaml", "*.toml"):
        deployment_files.extend(path for path in SERVICES_DIR.rglob(pattern) if path.is_file())
    for filepath in deployment_files:
        if "CU_LOCAL_MODE" in filepath.read_text(encoding="utf-8", errors="replace"):
            violations.append(filepath.relative_to(MONOREPO_ROOT).as_posix())

    assert not violations, f"Local auth downgrade surface outside CLI ownership: {sorted(set(violations))}"


# =========================================
# Test 1: No direct os.getenv for managed settings
# =========================================


class TestNoDirectOsGetenv:
    """Ensure services use config objects instead of direct os.getenv."""

    @pytest.fixture
    def violations(self) -> list[tuple[str, int, str]]:
        """Find all os.getenv violations across services, extensions, packages."""
        results = []
        for filepath in _get_all_python_files():
            # Skip config files (they're allowed to read env)
            if filepath.name in CONFIG_ALLOWLIST:
                continue

            # Skip test files
            if "test" in filepath.name or "tests" in filepath.parts:
                continue

            # Skip bootstrap-only allowlisted entrypoints
            try:
                rel_path = str(filepath.relative_to(MONOREPO_ROOT))
            except ValueError:
                rel_path = str(filepath)
            if rel_path in BOOTSTRAP_FILE_ALLOWLIST:
                continue

            content = filepath.read_text(encoding="utf-8", errors="replace")
            for line_num, line in enumerate(content.split("\n"), 1):
                # Skip comments and explicit bypasses
                stripped = line.strip()
                if stripped.startswith("#") or "nosec" in line:
                    continue
                for pattern in FORBIDDEN_GETENV_PATTERNS:
                    if re.search(pattern, line):
                        results.append((rel_path, line_num, stripped))
        return results

    def test_no_forbidden_getenv(self, violations):
        """No managed settings should be read via direct os.getenv."""
        if violations:
            msg = "Direct os.getenv for managed settings found:\n"
            for filepath, line_num, line in violations:
                msg += f"  {filepath}:{line_num}: {line}\n"
            msg += (
                "\nUse SharedConfig or service/extension-specific config instead. "
                "See contextunity.core-rules.md #4 and AGENTS.md."
            )
            pytest.fail(msg)


# =========================================
# Test 2: No duplicated SharedSecurityConfig
# =========================================


class TestNoSecurityConfigDuplication:
    """Ensure services don't re-define SharedSecurityConfig from scratch.

    Legitimate SecurityConfig names exist in:
    - contextunity.core/config/models.py → SharedSecurityConfig (the canonical base)
    - contextunity.core/security.py → SecurityConfig (guard/interceptor dataclass, different purpose)
    - contextunity.brain/core/config/security.py → SecurityConfig (domain-specific policies)

    These are NOT duplicates — they serve different roles.
    This test flags any *new* standalone SecurityConfig that:
    1. Is a Pydantic BaseModel
    2. Contains 'signing_backend' or 'secret_key' fields
    3. Does NOT reference SharedSecurityConfig
    """

    def test_no_cloned_shared_security_config(self):
        """No service should clone SharedSecurityConfig fields."""
        violations = []
        for filepath in _get_all_python_files():
            try:
                rel_str = str(filepath.relative_to(MONOREPO_ROOT))
            except ValueError:
                rel_str = str(filepath)
            # Skip contextunity.core (it defines the bases)
            if rel_str.startswith("packages/core/"):
                continue
            # Skip contextunity.brain's domain-specific security config
            if rel_str.startswith("services/brain/") and filepath.name == "security.py":
                continue

            content = filepath.read_text(encoding="utf-8", errors="replace")

            # Only flag if it defines SecurityConfig with signing fields — that's a real clone
            if "class SecurityConfig" in content:
                if "signing_backend" in content and "SharedSecurityConfig" not in content:
                    rel = filepath.relative_to(MONOREPO_ROOT)
                    violations.append(str(rel))

        if violations:
            msg = "Cloned SharedSecurityConfig found (should extend SharedSecurityConfig):\n"
            for v in violations:
                msg += f"  {v}\n"
            msg += (
                "\nMigrate to: from contextunity.core.config import SharedSecurityConfig\n"
                "and extend it with service-specific fields."
            )
            pytest.fail(msg)


# =========================================
# Test 3: Public API modules have __all__
# =========================================


def _get_public_api_modules() -> list[Path]:
    """Get modules that are part of a service's PUBLIC API surface.

    Only checks modules imported from the **top-level package __init__.py**
    (e.g. contextunity.core/__init__.py, contextunity.brain/__init__.py).

    Internal sub-package __init__.py files (e.g. graphs/__init__.py,
    ingestion/__init__.py) are NOT considered public API boundaries.
    Their modules are internal wiring and don't need __all__.
    """
    imported_modules: set[Path] = set()
    for service in SERVICE_NAMES:
        src_dir = SERVICES_DIR / service / "src"
        if not src_dir.exists():
            continue

        # Find the top-level package dir(s) under src/
        for pkg_dir in src_dir.iterdir():
            if not pkg_dir.is_dir():
                continue
            init_file = pkg_dir / "__init__.py"
            if not init_file.exists():
                continue

            content = init_file.read_text(encoding="utf-8", errors="replace")
            for line in content.split("\n"):
                stripped = line.strip()
                # Match: from .module import ... or from .subpackage.module import ...
                m = re.match(r"from\s+\.(\w[\w.]*)\s+import\s+", stripped)
                if m:
                    parts = m.group(1).split(".")
                    candidate = pkg_dir / "/".join(parts)
                    py_file = candidate.with_suffix(".py")
                    if py_file.exists():
                        imported_modules.add(py_file)

    return sorted(imported_modules)


class TestExplicitExports:
    """Ensure public API modules define __all__.

    Only checks modules that are imported from __init__.py files,
    i.e., modules that form the service's public API surface.
    Internal modules (graph nodes, state files, subagent internals)
    are NOT required to have __all__.
    """

    @pytest.fixture
    def modules_without_all(self) -> list[str]:
        """Find public API modules that lack __all__."""
        violations = []
        for filepath in _get_public_api_modules():
            # Skip generated files
            if any(excl in str(filepath) for excl in EXCLUDE_PATTERNS):
                continue

            content = filepath.read_text(encoding="utf-8", errors="replace")

            # Only flag if the module defines public names
            has_public = False
            for line in content.split("\n"):
                stripped = line.strip()
                if stripped.startswith("class ") and not stripped.startswith("class _"):
                    has_public = True
                    break
                if stripped.startswith("def ") and not stripped.startswith("def _"):
                    has_public = True
                    break

            if has_public and "__all__" not in content:
                rel = filepath.relative_to(MONOREPO_ROOT)
                violations.append(str(rel))

        return violations

    def test_all_public_modules_have_exports(self, modules_without_all):
        """Public API modules must define __all__ for explicit API surface."""
        if modules_without_all:
            msg = "Public API modules without __all__:\n"
            for v in modules_without_all:
                msg += f"  {v}\n"
            msg += "\nAdd __all__ = [...] to each module. See contextunity.core-rules.md #2."
            pytest.fail(msg)


# =========================================
# Test 4: No hardcoded secrets
# =========================================


class TestNoHardcodedSecrets:
    """Ensure no hardcoded secrets in source code."""

    def test_no_hardcoded_secrets(self):
        """Source code must not contain hardcoded secrets."""
        violations = []
        for filepath in _get_all_python_files():
            # Skip test files
            if "test" in filepath.name:
                continue
            # Skip examples
            if "example" in str(filepath):
                continue

            content = filepath.read_text(encoding="utf-8", errors="replace")
            for line_num, line in enumerate(content.split("\n"), 1):
                stripped = line.strip()
                if stripped.startswith("#"):
                    continue
                if "nosec" in line:
                    continue
                # Skip docstrings — triple-quoted or lines inside them
                if stripped.startswith(('"""', "'''")):
                    continue
                for pattern in SECRET_PATTERNS:
                    if re.search(pattern, line, re.IGNORECASE):
                        # Exclude obvious non-secrets
                        if any(
                            safe in line.lower()
                            for safe in [
                                'default=""',
                                "default=''",
                                "description=",
                                '""',
                                "Field(",
                                "env=",
                                "supports both",  # docstring mentions
                            ]
                        ):
                            continue
                        rel = filepath.relative_to(MONOREPO_ROOT)
                        violations.append((str(rel), line_num, stripped[:120]))

        if violations:
            msg = "Possible hardcoded secrets found:\n"
            for filepath, line_num, line in violations[:10]:  # Limit output
                msg += f"  {filepath}:{line_num}: {line}\n"
            msg += "\nMove secrets to config/env. See contextunity.core-rules.md #4."
            pytest.fail(msg)


# =========================================
# Test 5: Token handling uses contextunity.core
# =========================================


class TestTokenHandlingCentralized:
    """Ensure token handling goes through contextunity.core.token_utils."""

    # Non-token-handling HMAC usages (e.g. graph structural integrity) are
    # allowed — add their relative paths here.
    HMAC_NON_TOKEN_ALLOWLIST = {
        # Graph provenance HMAC: seals compiled graph structure, unrelated to
        # ContextToken signing.
        "services/router/src/contextunity/router/cortex/graphs/compiler/provenance.py",
        "services/router/src/contextunity/router/cortex/compiler/provenance.py",
    }

    def test_no_inline_hmac_in_services(self):
        """Services should not have inline HMAC token code."""
        violations = []
        for filepath in _get_all_python_files():
            # Skip the canonical signing module under packages/core
            if filepath.name == "signing.py" and "core" in filepath.parts:
                continue

            try:
                rel = str(filepath.relative_to(MONOREPO_ROOT))
            except ValueError:
                rel = str(filepath)
            if rel in self.HMAC_NON_TOKEN_ALLOWLIST:
                continue

            content = filepath.read_text(encoding="utf-8", errors="replace")

            # Look for inline HMAC usage (not imported from contextunity.core)
            if "hmac.new(" in content or "hmac.HMAC(" in content:
                # Check if it's imported from contextunity.core
                if "from contextunity.core" not in content:
                    violations.append(rel)

        if violations:
            msg = "Inline HMAC token code found (should use contextunity.core.token_utils):\n"
            for v in violations:
                msg += f"  {v}\n"
            msg += "\nUse: from contextunity.core import serialize_token, parse_token_string"
            pytest.fail(msg)


# =========================================
# Test 6: gRPC proto imports from contextunity.core
# =========================================


class TestGrpcProtosFromCore:
    """Ensure gRPC proto stubs are imported from contextunity.core, not local copies."""

    def test_no_local_proto_imports(self):
        """Services must import proto stubs from contextunity.core, not local copies."""
        violations = []
        for filepath in _get_all_python_files():
            # Skip contextunity.core itself (it defines the protos)
            try:
                rel = filepath.relative_to(MONOREPO_ROOT)
            except ValueError:
                rel = filepath
            if str(rel).startswith("packages/core/"):
                continue

            content = filepath.read_text(encoding="utf-8", errors="replace")

            for line_num, line in enumerate(content.split("\n"), 1):
                stripped = line.strip()
                if stripped.startswith("#"):
                    continue

                # Check for local proto imports (not from contextunity.core)
                if re.search(r"from\s+\.\s*import\s+\w+_pb2", stripped):
                    rel = filepath.relative_to(MONOREPO_ROOT)
                    violations.append((str(rel), line_num, stripped))
                elif re.search(
                    r"import\s+(?:brain|commerce|worker|router|contextunit)_pb2",
                    stripped,
                ):
                    if "contextunity.core" not in stripped:
                        rel = filepath.relative_to(MONOREPO_ROOT)
                        violations.append((str(rel), line_num, stripped))

        if violations:
            msg = "Local proto imports found (should use contextunity.core):\n"
            for filepath, line_num, line in violations:
                msg += f"  {filepath}:{line_num}: {line}\n"
            msg += "\nUse: from contextunity.core import brain_pb2, brain_pb2_grpc\nSee contextunity.core-rules.md #1."
            pytest.fail(msg)


# =========================================
# Test 9: JSON parsing boundary (packages/core)
# =========================================


class TestJsonParsingBoundary:
    """Ensure packages/core routes JSON through contextunity.core.parsing."""

    PARSING_MODULE = PACKAGES_DIR / "core" / "src" / "contextunity" / "core" / "parsing.py"
    JSON_CALL_PATTERN = re.compile(r"\bjson\.(?:loads|dumps)\s*\(")

    def test_no_direct_json_loads_dumps_in_core_src(self):
        """Only parsing.py may call json.loads/json.dumps in packages/core/src."""
        core_src = PACKAGES_DIR / "core" / "src"
        violations: list[tuple[str, int, str]] = []
        for filepath in _collect_python_files(core_src):
            if filepath.resolve() == self.PARSING_MODULE.resolve():
                continue
            content = filepath.read_text(encoding="utf-8", errors="replace")
            for line_num, line in enumerate(content.split("\n"), 1):
                stripped = line.strip()
                if stripped.startswith("#"):
                    continue
                if self.JSON_CALL_PATTERN.search(line):
                    rel = filepath.relative_to(MONOREPO_ROOT)
                    violations.append((str(rel), line_num, stripped))

        if violations:
            msg = "Direct json.loads/json.dumps found outside parsing.py:\n"
            for filepath, line_num, line in violations:
                msg += f"  {filepath}:{line_num}: {line}\n"
            msg += "\nUse contextunity.core.parsing helpers instead."
            pytest.fail(msg)


# =========================================
# Test 10: ContextUnit payload accessors (SDK + authz transport)
# =========================================


class TestContextUnitPayloadAccess:
    """ContextUnit/gRPC payload maps must use sdk.payload getters, not raw .get()."""

    CORE_ROOT = PACKAGES_DIR / "core" / "src" / "contextunity" / "core"
    SCAN_DIRS = (
        CORE_ROOT / "sdk" / "clients",
        CORE_ROOT / "authz",
        CORE_ROOT / "sdk" / "bootstrap",
        CORE_ROOT / "sdk" / "streaming",
    )
    ALLOWLIST_FILES = frozenset(
        {
            CORE_ROOT / "sdk" / "responses.py",
        }
    )
    PAYLOAD_GET_PATTERN = re.compile(r"\.payload\.get\s*\(")
    # ContextUnit payload variables commonly named result/payload_dict after from_protobuf.
    PAYLOAD_VAR_GET_PATTERN = re.compile(r"\b(?:result|payload_dict|input_payload|event_data)\.get\s*\(")

    def test_no_direct_payload_get_in_transport_layers(self):
        violations: list[tuple[str, int, str]] = []
        for scan_dir in self.SCAN_DIRS:
            if not scan_dir.is_dir():
                continue
            for filepath in _collect_python_files(scan_dir):
                if filepath.resolve() in self.ALLOWLIST_FILES:
                    continue
                content = filepath.read_text(encoding="utf-8", errors="replace")
                for line_num, line in enumerate(content.split("\n"), 1):
                    stripped = line.strip()
                    if stripped.startswith("#"):
                        continue
                    if self.PAYLOAD_GET_PATTERN.search(line) or self.PAYLOAD_VAR_GET_PATTERN.search(line):
                        rel = filepath.relative_to(MONOREPO_ROOT)
                        violations.append((str(rel), line_num, stripped))

        if violations:
            msg = "Direct payload .get() in SDK/authz transport (use sdk.payload getters):\n"
            for filepath, line_num, line in violations:
                msg += f"  {filepath}:{line_num}: {line}\n"
            pytest.fail(msg)


# =========================================
# Test 7: Signing module integrity
# =========================================


class TestSigningModuleIntegrity:
    """Verify the signing module exports and protocol conformance."""

    def test_hmac_backend_implements_protocol(self):
        """HmacBackend must satisfy AuthBackend protocol."""
        from contextunity.core.signing import AuthBackend, HmacBackend

        backend = HmacBackend("test-project", "test-secret")
        assert isinstance(backend, AuthBackend)

    def test_hmac_backend_sign_verify_roundtrip(self):
        """HmacBackend sign/verify roundtrip works."""
        from contextunity.core.signing import HmacBackend

        backend = HmacBackend("test-project", "test-secret")
        payload = b'{"token_id":"abc","permissions":["read"]}'
        signed = backend.sign(payload)
        assert "test-project" in signed.kid
        assert signed.algorithm == "hmac"

        serialized = signed.serialize()
        verified = backend.verify(serialized)
        assert verified == payload

    def test_hmac_backend_composite_kid(self):
        """HmacBackend produces composite kid (project_id:key_version)."""
        from contextunity.core.signing import HmacBackend

        backend = HmacBackend("my-project", "my-secret", kid="hmac-002")
        assert backend.active_kid == "my-project:hmac-002"
        assert backend.project_id == "my-project"

    def test_hmac_backend_verify_empty_string(self):
        """HmacBackend returns None for empty input."""
        from contextunity.core.signing import HmacBackend

        backend = HmacBackend("test", "secret")
        assert backend.verify("") is None
        assert backend.verify("   ") is None

    def test_hmac_backends_verify_only_the_matching_secret(self):
        """Raw HMAC verification rejects a signature from another secret."""
        from contextunity.core.signing import HmacBackend

        backend_a = HmacBackend("project-a", "secret-a")
        backend_b = HmacBackend("project-b", "secret-b")

        payload = b'{"token_id":"test"}'
        signed = backend_a.sign(payload)
        serialized = signed.serialize()

        # B cannot verify A's token
        assert backend_b.verify(serialized) is None
        # A can verify its own token
        assert backend_a.verify(serialized) == payload

    def test_get_signing_backend_requires_platform_secret_without_shield(self):
        """No-Shield factory raises when CU_PLATFORM_SECRET is empty."""
        from contextunity.core.exceptions import ConfigurationError
        from contextunity.core.signing import get_signing_backend, reset_signing_backend

        reset_signing_backend()
        with pytest.raises(ConfigurationError, match="CU_PLATFORM_SECRET"):
            get_signing_backend(project_id="test", project_secret="", platform_secret="")

    def test_get_signing_backend_requires_project_id(self):
        """Factory raises when no project_id and no cached backend."""
        from contextunity.core.exceptions import ConfigurationError
        from contextunity.core.signing import get_signing_backend, reset_signing_backend

        reset_signing_backend()
        with pytest.raises(ConfigurationError, match="signing backend"):
            get_signing_backend(project_id="", project_secret="secret")

    def test_get_signing_backend_hmac_mode(self):
        """Factory returns HmacBackend from the no-Shield platform root."""
        from contextunity.core.signing import HmacBackend, get_signing_backend, reset_signing_backend

        reset_signing_backend()
        backend = get_signing_backend(
            project_id="test",
            project_secret="",
            platform_secret="my-secret",
            shield_url="",
        )
        assert isinstance(backend, HmacBackend)
        reset_signing_backend()

    def test_get_signing_backend_caches(self):
        """Factory caches backend for subsequent calls."""
        from contextunity.core.signing import (
            HmacBackend,
            get_signing_backend,
            reset_signing_backend,
            set_signing_backend,
        )

        reset_signing_backend()
        backend = HmacBackend("cached-project", "cached-secret")
        set_signing_backend(backend)

        # Calling without args returns the cached backend
        result = get_signing_backend()
        assert result is backend
        reset_signing_backend()

    def test_unsigned_backend_removed(self):
        """UnsignedBackend must NOT exist in signing module."""
        import contextunity.core.signing as signing_mod

        assert not hasattr(signing_mod, "UnsignedBackend"), (
            "UnsignedBackend is deprecated and must be removed. Security is always enforced."
        )

    def test_enforcement_mode_removed(self):
        """EnforcementMode must NOT exist in security module."""
        import contextunity.core.security.interceptors as interceptors_mod

        assert not hasattr(interceptors_mod, "EnforcementMode"), (
            "EnforcementMode is deprecated. Security is always enforced."
        )

    def test_signed_payload_serialize_format(self):
        """SignedPayload.serialize() produces kid.payload.signature format."""
        from contextunity.core.signing import SignedPayload

        sp = SignedPayload(payload="abc", signature="def", kid="key-1", algorithm="test")
        assert sp.serialize() == "key-1.abc.def"


# =========================================
# Test 8: SharedSecurityConfig conformance
# =========================================


class TestSharedSecurityConfig:
    """Verify SharedSecurityConfig works correctly."""

    def test_default_values(self):
        """Default config should load without error."""
        from contextunity.core.config import SharedSecurityConfig

        cfg = SharedSecurityConfig()
        assert isinstance(cfg, SharedSecurityConfig)

    def test_shared_config_has_security(self):
        """SharedConfig.security is a SharedSecurityConfig."""
        from contextunity.core.config import SharedConfig, SharedSecurityConfig

        cfg = SharedConfig()
        assert isinstance(cfg.security, SharedSecurityConfig)

    def test_legacy_fields_removed(self):
        """SharedSecurityConfig must NOT have legacy fields."""
        from contextunity.core.config import SharedSecurityConfig

        cfg = SharedSecurityConfig()
        assert not hasattr(cfg, "enabled"), "enabled field is deprecated"
        assert not hasattr(cfg, "signing_backend"), "signing_backend field is deprecated"
        assert not hasattr(cfg, "shared_secret"), "shared_secret field is deprecated"
        assert not hasattr(cfg, "signing_key_id"), "signing_key_id field is deprecated"
        assert not hasattr(cfg, "private_key_path"), "private_key_path field is deprecated"
        assert not hasattr(cfg, "public_key_path"), "public_key_path field is deprecated"
        assert not hasattr(cfg, "kms_key_resource"), "kms_key_resource field is deprecated"
        assert not hasattr(cfg, "token_ttl_seconds"), "token_ttl_seconds field is deprecated"
        assert not hasattr(cfg, "token_issuer"), "token_issuer field is deprecated"
        retired_redis_key_field = "redis" + "_secret_key"
        assert not hasattr(cfg, retired_redis_key_field), "retired Redis project-secret field must stay removed"

    def test_signing_backend_type_removed(self):
        """SigningBackendType enum must NOT exist in config."""
        import contextunity.core.config as config_mod

        assert not hasattr(config_mod, "SigningBackendType"), (
            "SigningBackendType is deprecated. Security is driven by "
            "CU_PLATFORM_SECRET / CU_PROJECT_SECRET / CU_SHIELD_GRPC_URL environment variables."
        )
