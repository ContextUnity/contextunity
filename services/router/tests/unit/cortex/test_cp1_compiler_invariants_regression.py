"""Regression: memory-system work (Blackboard, PassByRef, etc.) must never
weaken the graph compiler's core security/telemetry contract.

Covers the following invariants in one place so a Blackboard-focused change
trips a single, obviously-named test file:

1. Every compiled node — including the Blackboard platform tool nodes — is
   wrapped by `make_secure_node()`.
2. Registration still rejects root-level `tools` (superseded by graph-scoped
   `federated_tools`) — full end-to-end coverage already lives in
   `services/router/tests/manifest/test_registration_push.py::test_register_manifest_rejects_root_tools`;
   this file adds a direct, lightweight assertion of the same invariant.
3. `tool_result` telemetry carries `status`, `duration_ms`, `tool_kind`,
   `tool_binding`, and a stable `{code, message, retryable}` error envelope.
4. `apiVersion: contextunity/v1alpha8` is accepted; unknown versions fail closed.
"""

from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from contextunity.core.tokens import ContextToken

from contextunity.router.cortex.compiler.node_executors.platform import make_platform_node


def _blackboard_nodes_and_edges() -> tuple[list[dict], list[dict]]:
    """Two `type: tool` nodes bound to the Blackboard platform tools."""
    return (
        [
            {
                "name": "write_intermediate",
                "type": "tool",
                "tool_binding": "platform:brain_blackboard_write",
                "config": {
                    "tool_config": {"scope_path": "contextmed.phase1.run", "ttl_seconds": 900}
                },
            },
            {
                "name": "read_intermediate",
                "type": "tool",
                "tool_binding": "platform:brain_blackboard_read",
                "config": {"tool_config": {"ids": []}},
            },
        ],
        [
            {"from_node": "__start__", "to_node": "write_intermediate"},
            {"from_node": "write_intermediate", "to_node": "read_intermediate"},
            {"from_node": "read_intermediate", "to_node": "__end__"},
        ],
    )


class TestBlackboardNodesAreSecureWrapped:
    """1.1 — every compiled node is wrapped by make_secure_node(), no exceptions."""

    @patch("contextunity.router.cortex.secure_node.make_secure_node")
    def test_both_blackboard_nodes_wrapped(self, mock_secure):
        from contextunity.router.cortex.compiler.builder import build_local_graph

        mock_secure.side_effect = lambda name, fn, spec=None, **kwargs: fn
        nodes, edges = _blackboard_nodes_and_edges()

        build_local_graph(nodes, edges, {"services": {"brain": {"enabled": True}}})

        wrapped_names = {call.args[0] for call in mock_secure.call_args_list}
        assert {"write_intermediate", "read_intermediate"} <= wrapped_names

    @patch("contextunity.router.cortex.secure_node.make_secure_node")
    def test_wrapped_nodes_carry_resolved_platform_binding(self, mock_secure):
        """The resolved node spec passed to make_secure_node must resolve the
        `platform:` prefix into tool_kind='platform' and the bare tool name."""
        from contextunity.router.cortex.compiler.builder import build_local_graph

        mock_secure.side_effect = lambda name, fn, spec=None, **kwargs: fn
        nodes, edges = _blackboard_nodes_and_edges()

        build_local_graph(nodes, edges, {"services": {"brain": {"enabled": True}}})

        write_call = next(
            call for call in mock_secure.call_args_list if call.args[0] == "write_intermediate"
        )
        resolved_spec = write_call.args[2]
        assert resolved_spec["tool_kind"] == "platform"
        assert resolved_spec["tool_name"] == "brain_blackboard_write"
        assert resolved_spec["tool_binding"] == "platform:brain_blackboard_write"
        # requires_llm=False is required for platform tool nodes (compiler_builder.py)
        assert write_call.kwargs.get("requires_llm") is False

    @patch("contextunity.router.cortex.secure_node.make_secure_node")
    def test_unknown_platform_tool_prefix_rejected(self, mock_secure):
        """Regression guard: an unregistered tool_binding must still fail closed."""
        from contextunity.router.core.exceptions import RouterGraphBuilderError
        from contextunity.router.cortex.compiler.builder import build_local_graph

        mock_secure.side_effect = lambda name, fn, spec=None, **kwargs: fn
        nodes = [
            {
                "name": "bogus",
                "type": "tool",
                "tool_binding": "platform:does_not_exist",
            }
        ]
        edges = [
            {"from_node": "__start__", "to_node": "bogus"},
            {"from_node": "bogus", "to_node": "__end__"},
        ]
        with pytest.raises(RouterGraphBuilderError):
            build_local_graph(nodes, edges, {"services": {"brain": {"enabled": True}}})


class TestRootLevelToolsStillRejected:
    """Graph-scoped `federated_tools` replaced root-level `tools`; the old shape
    must keep failing closed. Full integration coverage:
    `services/router/tests/manifest/test_registration_push.py::test_register_manifest_rejects_root_tools`.
    """

    @pytest.mark.asyncio
    async def test_root_tools_key_rejected(self):
        import grpc

        from contextunity.router.service.mixins.registration import RegistrationMixin

        class _StubGrpcContext:
            def invocation_metadata(self):
                return ()

            def set_trailing_metadata(self, metadata):
                _ = metadata

            async def abort(self, code, details):
                _ = code, details

            def set_code(self, code):
                self._code = code

            def set_details(self, details):
                self._details = details

        class _DummyService(RegistrationMixin):
            def __init__(self):
                self._project_tools = {}
                self._project_graphs = {}
                self._project_configs = {}
                self._project_router_callbacks = {}

            async def _persist_registration(self, pid, bundle):
                pass

            async def _persist_registration_atomic(self, pid, bundle, *, manifest_hash):
                _ = pid, bundle, manifest_hash

            async def _check_manifest_hash(self, pid, h):
                return False

            async def _save_manifest_hash(self, pid, h):
                pass

            def _register_graph(self, pid, config, **kwargs):
                self._project_graphs[pid] = config.name
                return config.name

        bad_bundle = {
            "project_id": "tenant_a",
            "allowed_tenants": ["tenant_a"],
            "tools": [],
            "default_graph": "my_graph",
            "graph": {
                "my_graph": {
                    "nodes": [{"name": "process", "type": "llm", "model": "openai/gpt-5-mini"}],
                    "edges": [
                        {"from_node": "__start__", "to_node": "process"},
                        {"from_node": "process", "to_node": "__end__"},
                    ],
                }
            },
        }
        mock_unit = MagicMock()
        mock_unit.payload = {"bundle": bad_bundle}
        mock_unit.trace_id = __import__("uuid").uuid4()
        from contextunity.core import SecurityScopes

        mock_unit.security = SecurityScopes(write=["tools:register:tenant_a"])

        service = _DummyService()
        mock_context = _StubGrpcContext()

        with (
            patch(
                "contextunity.router.service.mixins.registration.parse_unit",
                return_value=mock_unit,
            ),
            patch(
                "contextunity.core.token_utils.verify_token_string",
                return_value=ContextToken(
                    token_id="t",
                    permissions=("tools:register:tenant_a",),
                    allowed_tenants=("tenant_a",),
                ),
            ),
        ):
            await service.RegisterManifest(MagicMock(), mock_context)

        assert mock_context._code == grpc.StatusCode.PERMISSION_DENIED


class TestToolResultTelemetryShape:
    """1.1 — tool_result telemetry has a stable shape for Blackboard tool nodes."""

    def _node_spec(self, *, tool_binding: str = "brain_blackboard_write") -> dict:
        return {
            "name": "write_intermediate",
            "type": "tool",
            "tool_binding": tool_binding,
            "tool_name": tool_binding,
            "tool_kind": "platform",
            "meta": {"handler": tool_binding, "source": "platform_registry"},
            "config": {},
        }

    def _state(self) -> dict:
        return {
            "tenant_id": "test_tenant",
            "messages": [],
            "__token__": ContextToken(
                token_id="cp1-regression",
                user_id="test-user",
                allowed_tenants=("test_tenant",),
                permissions=("memory:read", "memory:write"),
            ),
            "metadata": {"project_id": "test_project"},
        }

    @pytest.mark.asyncio
    async def test_success_payload_has_required_fields(self):
        mock_registry = MagicMock()
        mock_registration = MagicMock()
        mock_registration.executor = AsyncMock(return_value={"id": "bb-1"})
        mock_registry.get.return_value = mock_registration
        mock_registry.validate_config.return_value = {}

        dispatched: list[tuple[str, dict]] = []

        with (
            patch(
                "contextunity.router.cortex.compiler.node_executors.platform._get_platform_registry",
                return_value=mock_registry,
            ),
            patch(
                "contextunity.router.cortex.compiler.node_executors.telemetry.dispatch_custom_event",
                side_effect=lambda name, data: dispatched.append((name, data)),
            ),
        ):
            executor = make_platform_node(self._node_spec(), {})
            await executor(self._state(), {})

        events = [d for _, d in dispatched if d.get("event", {}).type == "tool_result"]
        assert len(events) == 1
        payload = events[0]["event"].data
        for key in ("status", "duration_ms", "tool_kind", "tool_binding"):
            assert key in payload, f"tool_result payload missing '{key}'"
        assert payload["status"] == "ok"
        assert payload["tool_kind"] == "platform"
        assert payload["tool_binding"] == "brain_blackboard_write"
        assert isinstance(payload["duration_ms"], int)
        assert payload["error"] is None

    @pytest.mark.asyncio
    async def test_error_payload_has_stable_envelope(self):
        from contextunity.core.exceptions import PlatformServiceError

        mock_registry = MagicMock()
        mock_registration = MagicMock()
        mock_registration.executor = AsyncMock(
            side_effect=PlatformServiceError(message="Blackboard write failed")
        )
        mock_registry.get.return_value = mock_registration
        mock_registry.validate_config.return_value = {}

        dispatched: list[tuple[str, dict]] = []

        with (
            patch(
                "contextunity.router.cortex.compiler.node_executors.platform._get_platform_registry",
                return_value=mock_registry,
            ),
            patch(
                "contextunity.router.cortex.compiler.node_executors.telemetry.dispatch_custom_event",
                side_effect=lambda name, data: dispatched.append((name, data)),
            ),
            pytest.raises(PlatformServiceError),
        ):
            executor = make_platform_node(self._node_spec(), {})
            await executor(self._state(), {})

        events = [d for _, d in dispatched if d.get("event", {}).type == "tool_result"]
        assert len(events) == 1
        payload = events[0]["event"].data
        assert payload["status"] == "error"
        error = payload["error"]
        assert error is not None
        for key in ("code", "message", "retryable"):
            assert key in error, f"error envelope missing '{key}'"
        assert error["code"] == "platform_service_error"
        assert error["retryable"] is False


class TestManifestApiVersionFailClosed:
    """apiVersion: contextunity/v1alpha8 is accepted; unknown versions fail closed."""

    def test_v1alpha8_accepted(self):
        from contextunity.core.manifest.models import ContextUnityProject

        manifest_data = {
            "apiVersion": "contextunity/v1alpha8",
            "kind": "ContextUnityProject",
            "project": {"id": "test", "name": "Test"},
            "services": {"router": {"enabled": True}},
            "router": {
                "graph": {"main": {"template": "yaml:retrieval_augmented"}},
                "config": {
                    "policy": {"models": {"llm": {"default": "vertex/gemini-2.5-flash"}}},
                },
            },
        }
        project = ContextUnityProject.model_validate(manifest_data)
        assert project.apiVersion == "contextunity/v1alpha8"

    @pytest.mark.parametrize(
        "bad_version",
        ["contextunity/v1alpha7", "contextunity/v1alpha6", "contextunity/v2", "bogus"],
    )
    def test_unknown_apiversion_fails_closed(self, bad_version):
        import pydantic
        from contextunity.core.manifest.models import ContextUnityProject

        manifest_data = {
            "apiVersion": bad_version,
            "kind": "ContextUnityProject",
            "project": {"id": "test", "name": "Test"},
            "services": {"router": {"enabled": True}},
            "router": {
                "graph": {"main": {"template": "yaml:retrieval_augmented"}},
                "config": {
                    "policy": {"models": {"llm": {"default": "vertex/gemini-2.5-flash"}}},
                },
            },
        }
        with pytest.raises(pydantic.ValidationError):
            ContextUnityProject.model_validate(manifest_data)
