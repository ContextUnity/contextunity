"""Public execution contracts for secure-node capability composition."""

import pytest
from contextunity.core.exceptions import SecurityError
from contextunity.core.tokens import ContextToken
from langchain_core.runnables import RunnableConfig

from contextunity.router.core.context import get_accumulated_provenance, get_current_access_token
from contextunity.router.cortex.compiler.types import CompilerNodeSpec
from contextunity.router.cortex.secure_node import make_secure_node
from contextunity.router.cortex.types import (
    ExecutionMetadata,
    GraphState,
    NodeAction,
    NodeFunc,
    RegisteredProjectConfig,
    StateUpdate,
)

from .secure_node_test_support import (
    _async_node,
    _sync_node,
)
from .secure_node_test_support import (
    _set_token as set_token_fixture,
)
from .secure_node_test_support import (
    root_token as root_token_fixture,
)

_REGISTERED_FIXTURES = (root_token_fixture, set_token_fixture)

_FULL_ROOT_PERMISSIONS = frozenset(
    {
        "router:execute",
        "shield:secrets:read",
        "shield:secrets:read:default/api_keys/planner/model_secret_ref",
        "brain:search",
        "tool:medical_sql",
        "tool:medical_sql:execute",
        "privacy:anonymize",
        "privacy:deanonymize",
        "privacy:check_pii",
    }
)
_SERVICE_SCOPE_PERMISSIONS = frozenset({"brain:search"})
_LLM_SCOPE_PERMISSIONS = frozenset(
    {
        "shield:secrets:read",
        "shield:secrets:read:default/api_keys/planner/model_secret_ref",
    }
)
_PII_SCOPE_PERMISSIONS = frozenset(
    {"privacy:anonymize", "privacy:deanonymize", "privacy:check_pii"}
)
_TOOL_SCOPE_PERMISSIONS = frozenset({"tool:medical_sql", "tool:medical_sql:execute"})
_NO_PERMISSIONS: frozenset[str] = frozenset()


def _capability_observer() -> NodeAction:
    """Build a node that reports its public active capability set."""

    async def observe(state: GraphState, config: RunnableConfig) -> StateUpdate:
        _ = state, config
        token = get_current_access_token()
        if token is None:
            raise SecurityError("secure-node execution lost its active token")
        return {
            "result": "capabilities-observed",
            "effective_tenants": list(token.allowed_tenants),
            "effective_permissions": sorted(token.permissions),
        }

    return observe


def _state(*, shield_enabled: bool | None = None) -> GraphState:
    project_config: RegisteredProjectConfig = {
        "project_id": "default",
        "allowed_tenants": ["default"],
        "policy": {},
        "conductor": {},
        "observability": {},
        "services": {},
        "tools": [],
        "graph": {},
        "nodes": [],
        "registration_hash": "a" * 64,
    }
    if shield_enabled is not None:
        project_config["services"] = {"shield": {"enabled": shield_enabled}}
    metadata: ExecutionMetadata = {"project_config": project_config}
    return {
        "messages": [],
        "metadata": metadata,
        "tenant_id": "default",
        "session_id": "session",
        "platform": "test",
        "access_token": ContextToken(
            token_id="state-token",
            user_id="test-user",
            allowed_tenants=("default",),
            permissions=(),
        ),
        "iteration": 0,
        "max_iterations": 1,
        "allowed_tools": [],
        "denied_tools": [],
        "trace_id": None,
        "_start_ts": 0.0,
        "final_output": {},
        "structured_output": {},
        "intermediate_results": {},
        "_last_node": "",
        "_raw_output": "",
        "dynamic": {},
    }


@pytest.mark.asyncio
async def test_secure_execution_rejects_missing_token() -> None:
    executions: list[str] = []

    def blocked_node(state: GraphState, config: RunnableConfig) -> StateUpdate:
        _ = state, config
        executions.append("executed")
        return {"result": "unexpected"}

    blocked_action: NodeAction = blocked_node
    secure: NodeFunc = make_secure_node("blocked_node", blocked_action, requires_llm=False)

    with pytest.raises(SecurityError):
        await secure(_state(), {})

    assert executions == []


@pytest.mark.asyncio
@pytest.mark.parametrize(
    (
        "node_name, spec, requires_llm, execute_tools, service_scopes, "
        "pass_through_token, expected_permissions"
    ),
    [
        (
            "narrow_node",
            {"pii_masking": False},
            False,
            None,
            ["brain:search"],
            False,
            _SERVICE_SCOPE_PERMISSIONS,
        ),
        (
            "infra_node",
            {"pii_masking": False},
            False,
            None,
            None,
            True,
            _FULL_ROOT_PERMISSIONS,
        ),
        (
            "planner",
            {"pii_masking": False, "model_secret_ref": "openai-key"},
            True,
            None,
            None,
            False,
            _LLM_SCOPE_PERMISSIONS,
        ),
        (
            "pii_node",
            {"pii_masking": True},
            False,
            None,
            None,
            False,
            _PII_SCOPE_PERMISSIONS,
        ),
        (
            "clean_node",
            {"pii_masking": False},
            False,
            None,
            None,
            False,
            _NO_PERMISSIONS,
        ),
        (
            "tool_node",
            {"pii_masking": False},
            False,
            ["medical_sql"],
            None,
            False,
            _TOOL_SCOPE_PERMISSIONS,
        ),
    ],
    ids=["service-scope", "pass-through", "llm-shield", "pii-on", "pii-off", "tool-scopes"],
)
@pytest.mark.usefixtures(set_token_fixture.__name__)
async def test_secure_execution_exposes_exact_capabilities(
    node_name: str,
    spec: CompilerNodeSpec,
    requires_llm: bool,
    execute_tools: list[str] | None,
    service_scopes: list[str] | None,
    pass_through_token: bool,
    expected_permissions: frozenset[str],
    root_token: ContextToken,
) -> None:
    node_action: NodeAction = _capability_observer()
    secure: NodeFunc = make_secure_node(
        node_name,
        node_action,
        spec,
        requires_llm=requires_llm,
        execute_tools=execute_tools,
        service_scopes=service_scopes,
        pass_through_token=pass_through_token,
    )

    result = await secure(_state(), {})

    assert result["result"] == "capabilities-observed"
    assert result["effective_tenants"] == ["default"]
    assert result["effective_permissions"] == sorted(expected_permissions)
    if pass_through_token:
        assert frozenset(root_token.permissions) == _FULL_ROOT_PERMISSIONS
        assert result["effective_permissions"] == sorted(_FULL_ROOT_PERMISSIONS)


@pytest.mark.asyncio
@pytest.mark.parametrize("shield_enabled", [True, False], ids=["shield-on", "shield-off"])
@pytest.mark.usefixtures(set_token_fixture.__name__)
async def test_secure_execution_emits_public_provenance(shield_enabled: bool) -> None:
    node_action: NodeAction = _sync_node
    secure: NodeFunc = make_secure_node(
        "planner",
        node_action,
        {"pii_masking": False, "model_secret_ref": "openai-key"},
        requires_llm=True,
    )

    await secure(_state(shield_enabled=shield_enabled), {})

    history = get_accumulated_provenance()
    assert "node:planner" in history
    shield_entries = [
        entry
        for entry in history
        if isinstance(entry, str) and entry.startswith("shield:secrets:read:")
    ]
    assert bool(shield_entries) is shield_enabled


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("node_func", "expected"),
    [(_sync_node, "ok"), (_async_node, "async_ok")],
    ids=["sync", "async"],
)
@pytest.mark.usefixtures(set_token_fixture.__name__)
async def test_secure_execution_preserves_sync_async_wiring(
    node_func: NodeAction,
    expected: str,
) -> None:
    secure: NodeFunc = make_secure_node(
        "execution_node",
        node_func,
        {"pii_masking": False},
        requires_llm=False,
    )

    result = await secure(_state(), {})

    assert result["result"] == expected


pytestmark = pytest.mark.ordinary
