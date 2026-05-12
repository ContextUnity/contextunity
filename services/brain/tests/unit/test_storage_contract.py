"""Verify both storage backends expose the handler-facing contract.

This test checks structural compliance: method existence and signature
shape.  It does NOT exercise runtime behavior — that belongs in parity
tests (Phase 3).

Run: ``uv run pytest services/brain/tests/unit/test_storage_contract.py -v``
"""

from __future__ import annotations

import inspect

import pytest

from contextunity.brain.storage.contracts import KnowledgeStoreProtocol

# ── Required methods extracted from handlers ──────────────────────

REQUIRED_METHODS: list[str] = [
    # Schema
    "ensure_schema",
    # Blackboard
    "write_blackboard",
    "read_blackboard",
    "prune_expired_blackboard",
    # Traces
    "log_trace",
    "get_traces",
    # Taxonomy
    "upsert_taxonomy",
    "get_all_taxonomy",
    # Knowledge Graph
    "upsert_graph",
    "graph_search",
    "hybrid_search",
    # Episodic Memory
    "add_episode",
    "get_recent_episodes",
    "count_episodes",
    "get_old_episodes",
    "delete_old_episodes",
    # User Facts
    "upsert_fact",
    "get_user_facts",
]


def _get_backend_classes():
    """Import both backends.  Skip Postgres if psycopg is unavailable."""
    backends = []

    # SQLite backend (always available)
    from contextunity.brain.storage.sqlite import SqliteVecStorageBackend

    backends.append(("SqliteVecStorageBackend", SqliteVecStorageBackend))

    # Postgres backend (may require psycopg)
    try:
        from contextunity.brain.storage.postgres.store import PostgresKnowledgeStore

        backends.append(("PostgresKnowledgeStore", PostgresKnowledgeStore))
    except ImportError:
        pass

    return backends


BACKENDS = _get_backend_classes()


# ── Tests ─────────────────────────────────────────────────────────


class TestProtocolMethodExistence:
    """Every required method must exist on each backend."""

    @pytest.mark.parametrize("method_name", REQUIRED_METHODS)
    @pytest.mark.parametrize("backend_name,backend_cls", BACKENDS, ids=[b[0] for b in BACKENDS])
    def test_method_exists(self, backend_name: str, backend_cls: type, method_name: str):
        attr = getattr(backend_cls, method_name, None)
        assert attr is not None, f"{backend_name} is missing required method '{method_name}'"
        assert callable(attr), f"{backend_name}.{method_name} exists but is not callable"

    @pytest.mark.parametrize("backend_name,backend_cls", BACKENDS, ids=[b[0] for b in BACKENDS])
    def test_method_is_async(self, backend_name: str, backend_cls: type):
        """All contract methods must be async (coroutine functions)."""
        for method_name in REQUIRED_METHODS:
            attr = getattr(backend_cls, method_name, None)
            if attr is None:
                continue  # Caught by test_method_exists
            assert inspect.iscoroutinefunction(attr), f"{backend_name}.{method_name} must be async"


class TestBlackboardSignatureParity:
    """Blackboard methods must have exact handler-facing signatures.

    This is the critical bug surface: handlers call write_blackboard/
    read_blackboard, not blackboard_write/blackboard_read.
    """

    @pytest.mark.parametrize("backend_name,backend_cls", BACKENDS, ids=[b[0] for b in BACKENDS])
    def test_write_blackboard_params(self, backend_name: str, backend_cls: type):
        sig = inspect.signature(getattr(backend_cls, "write_blackboard"))
        param_names = set(sig.parameters.keys()) - {"self"}
        required = {"tenant_id", "scope_path", "content"}
        assert required.issubset(param_names), (
            f"{backend_name}.write_blackboard missing params: {required - param_names}"
        )

    @pytest.mark.parametrize("backend_name,backend_cls", BACKENDS, ids=[b[0] for b in BACKENDS])
    def test_read_blackboard_params(self, backend_name: str, backend_cls: type):
        sig = inspect.signature(getattr(backend_cls, "read_blackboard"))
        param_names = set(sig.parameters.keys()) - {"self"}
        required = {"ids", "tenant_id"}
        assert required.issubset(param_names), (
            f"{backend_name}.read_blackboard missing params: {required - param_names}"
        )


class TestGraphSearchSignature:
    """graph_search must accept entrypoint_ids and max_hops."""

    @pytest.mark.parametrize("backend_name,backend_cls", BACKENDS, ids=[b[0] for b in BACKENDS])
    def test_graph_search_params(self, backend_name: str, backend_cls: type):
        sig = inspect.signature(getattr(backend_cls, "graph_search"))
        param_names = set(sig.parameters.keys()) - {"self"}
        required = {"tenant_id", "entrypoint_ids", "max_hops"}
        assert required.issubset(param_names), (
            f"{backend_name}.graph_search missing params: {required - param_names}"
        )


class TestProtocolIsRuntime:
    """KnowledgeStoreProtocol must be runtime_checkable."""

    def test_protocol_is_runtime_checkable(self):
        assert hasattr(KnowledgeStoreProtocol, "__protocol_attrs__") or hasattr(
            KnowledgeStoreProtocol, "_is_runtime_protocol"
        ), "KnowledgeStoreProtocol must be @runtime_checkable"
