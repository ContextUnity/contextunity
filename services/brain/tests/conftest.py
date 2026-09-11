"""Pytest bootstrap for Brain service tests."""

from __future__ import annotations

import os
from collections.abc import Callable
from pathlib import Path

import pytest
from contextunity.core.authz.context import VerifiedAuthContext
from contextunity.core.tokens import ProjectBound, TokenBuilder

from contextunity.brain.engrams.edge_evidence_receipts import EngramVerifiedSubject
from contextunity.brain.storage.sqlite import SqliteBrainStore

type EngramSubjectFactory = Callable[[str, str, str], EngramVerifiedSubject]


@pytest.fixture(scope="session", name="brain_test_dsn")
def brain_test_dsn_fixture(pytestconfig: pytest.Config) -> str:
    """Bind the root-owned live endpoint resolver for legacy Brain tests."""
    try:
        configured = pytestconfig.getoption("brain_test_dsn")
    except ValueError:
        configured = None
    value = (configured or os.environ.get("BRAIN_TEST_DSN") or "").strip()
    if value:
        return value
    if os.environ.get("CU_REQUIRE_LIVE") == "1":
        pytest.fail("BRAIN_TEST_DSN is required when CU_REQUIRE_LIVE=1")
    pytest.skip("BRAIN_TEST_DSN not set — skipping live-Postgres Brain test")


@pytest.fixture
def sqlite_store(tmp_path: Path) -> SqliteBrainStore:
    return SqliteBrainStore(db_path=str(tmp_path / "brain.sqlite3"), vector_dim=8)


@pytest.fixture
def engram_subject_factory() -> EngramSubjectFactory:
    """Mint an interceptor-shaped token and derive a Brain-private Engram subject."""

    def make_subject(tenant_id: str, user_id: str, project_id: str) -> EngramVerifiedSubject:
        project = ProjectBound(project_id)
        token = TokenBuilder().mint_root(
            user_ctx={},
            permissions=("brain:write",),
            ttl_s=60,
            project_binding=project,
            allowed_tenants=(tenant_id,),
            user_id=user_id,
            agent_id="engram-test",
        )
        auth_context = VerifiedAuthContext.from_token(
            token, "test-token", project_binding=project, active_tenant=tenant_id
        )
        return EngramVerifiedSubject.from_auth_context(auth_context, tenant_id=tenant_id)

    return make_subject


@pytest.fixture
def engram_subject(
    engram_subject_factory: EngramSubjectFactory,
) -> EngramVerifiedSubject:
    """Provide the canonical Engram test principal through the verified factory."""
    return engram_subject_factory("tenant-a", "user-a", "project-a")
