"""Live PostgreSQL and Router platform-node contract for curated Engrams."""

from __future__ import annotations

import asyncio
import json
import os
import sys
from collections.abc import Generator
from pathlib import Path
from uuid import uuid4

import pytest
from contextunity.brain.core.config import BrainConfig, reset_core_config, set_core_config
from contextunity.brain.core.config.main import EngramViewConfig
from contextunity.brain.engrams.edge_evidence_receipts import EngramVerifiedSubject
from contextunity.brain.storage.postgres import PostgresBrainStore
from contextunity.core import ContextToken
from contextunity.core.authz.context import VerifiedAuthContext
from contextunity.core.cell_source import (
    CellSourceCommand,
    CellSourceRecord,
    CellSourceRef,
    CellSourceSubject,
    DeleteCellSourceCommand,
    NormalizationProfile,
)
from contextunity.core.engrams import EngramQuery
from contextunity.core.permissions import Permissions
from contextunity.core.sdk.clients.brain import BrainClient
from contextunity.core.search_cells import SearchScope
from contextunity.core.signing import HmacBackend
from contextunity.core.tokens import ProjectBound, TokenBuilder
from contextunity.core.types import is_object_dict
from contextunity.router.cortex.compiler.node_executors.platform import make_platform_node
from contextunity.router.cortex.compiler.platform_tools.brain import read_engram
from contextunity.router.cortex.compiler.types import coerce_compiler_node_spec
from contextunity.router.cortex.types import GraphState, require_graph_state

from services.brain.tests.engram_evidence_test_support import TENANT_ID, USER_ID, engram_command, source_cell
from tests.integration.brain.engram_test_support import (
    PLATFORM_SECRET,
    brain_server,
    brain_service,
    engram_config,
    serialized_test_token,
    store_local_cli_profile,
)
from tests.integration.brain.engram_test_support import (
    build_test_token as make_test_token,
)

pytestmark = [pytest.mark.integration, pytest.mark.integration_live]


def _subject(tenant_id: str, user_id: str, project_id: str) -> EngramVerifiedSubject:
    project = ProjectBound(project_id)
    token: ContextToken = TokenBuilder().mint_root(
        user_ctx={},
        permissions=(Permissions.BRAIN_WRITE,),
        ttl_s=60,
        project_binding=project,
        allowed_tenants=(tenant_id,),
        user_id=user_id,
        agent_id="engram-router-postgres-live",
    )
    auth_context = VerifiedAuthContext.from_token(
        token, "engram-router-postgres-live", project_binding=project, active_tenant=tenant_id
    )
    return EngramVerifiedSubject.from_auth_context(auth_context, tenant_id=tenant_id)


@pytest.fixture
def live_engram_config() -> Generator[BrainConfig, None, None]:
    config = engram_config()
    config.engram_view = EngramViewConfig(enabled=True)
    set_core_config(config)
    try:
        yield config
    finally:
        reset_core_config()


def _router_state(token: ContextToken) -> GraphState:
    return require_graph_state(
        {
            "tenant_id": "untrusted-state-tenant",
            "messages": [],
            "metadata": {"project_id": "platform", "project_config": {}},
            "dynamic": {},
            "__token__": token,
        }
    )


def _exact(path: str) -> SearchScope:
    return SearchScope(mode="exact", path=path)


@pytest.mark.asyncio
async def test_postgres_query_limit_is_applied_after_scope_eligibility_filtering(
    postgres_store: PostgresBrainStore,
) -> None:
    """PostgreSQL returns the older eligible row after filtering newer out-of-scope data."""
    eligible = await source_cell(postgres_store, scope_path="project.parent.child")
    out_of_scope = await source_cell(postgres_store, scope_path="project.sibling")
    expected = await postgres_store.curate_engram(
        subject=_subject(TENANT_ID, USER_ID, "platform"),
        tenant_id=TENANT_ID,
        user_id=USER_ID,
        project_id="platform",
        command=engram_command(eligible.cell_id, markdown="# eligible"),
    )
    await postgres_store.curate_engram(
        subject=_subject(TENANT_ID, USER_ID, "platform"),
        tenant_id=TENANT_ID,
        user_id=USER_ID,
        project_id="platform",
        command=engram_command(out_of_scope.cell_id, markdown="# denied"),
    )

    records = await postgres_store.query_engrams(
        subject=_subject(TENANT_ID, USER_ID, "platform"),
        tenant_id=TENANT_ID,
        user_id=USER_ID,
        project_id="platform",
        query=EngramQuery(limit=1, scope=_exact("project.parent.child")),
    )

    assert records == (expected,)


@pytest.mark.asyncio
async def test_cli_curate_postgres_record_is_read_by_router_then_hidden_after_source_soft_delete(
    postgres_store: PostgresBrainStore,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    live_engram_config: BrainConfig,
) -> None:
    source = CellSourceRef(
        source_key="engram-curation-source",
        source_uri="source://engram-curation-source",
        kind="knowledge",
    )
    created_source = await postgres_store.apply_cell_source_command(
        command=CellSourceCommand(
            operation_id=uuid4(),
            subject=CellSourceSubject(tenant_id=TENANT_ID, user_id=USER_ID),
            expected_revision_id=None,
            source=source,
            scope_path="tenant_a.engrams",
            visibility="user",
            normalization_profile=NormalizationProfile(profile_id="knowledge", profile_version="1.0.0"),
            records=(
                CellSourceRecord(
                    record_key="source:1",
                    search_text="operator-approved source material",
                    title="engram-source.md",
                    payload={"filename": "engram-source.md"},
                ),
            ),
        ),
        producer_source_type="manual",
    )
    snapshot = await postgres_store.read_immutable_source_revision(
        tenant_id=TENANT_ID,
        source_id=created_source.source_id,
        source_revision_id=created_source.revision_id,
    )
    cell_id = snapshot.members[0].manifest_cell_id
    command = engram_command(cell_id, markdown="# Router-visible runbook")
    input_path = tmp_path / "engram.json"
    input_path.write_text(json.dumps(command.model_dump(mode="json")), encoding="utf-8")
    assert input_path.stat().st_size <= 1024 * 1024
    writer_bearer = serialized_test_token(Permissions.BRAIN_WRITE, Permissions.ADMIN_WRITE, Permissions.BRAIN_READ)
    child_env = {
        "CU_CONFIG_DIR": str(tmp_path / "config"),
        "CU_PLATFORM_SECRET": PLATFORM_SECRET,
        "HOME": str(tmp_path / "home"),
        "PATH": os.environ["PATH"],
        "PYTHONNOUSERSITE": "1",
    }
    (tmp_path / "config").mkdir()
    (tmp_path / "home").mkdir()
    store_local_cli_profile(child_env)
    token_path = tmp_path / "writer.token"
    token_path.write_text(writer_bearer, encoding="utf-8")
    reader_token = make_test_token(Permissions.BRAIN_READ)

    async with brain_server(brain_service(postgres_store), live_engram_config) as host:
        process = await asyncio.create_subprocess_exec(
            sys.executable,
            "-m",
            "contextunity.cli.main",
            "memory",
            "engrams",
            "curate",
            "--input",
            str(input_path),
            "--url",
            host,
            "--token-file",
            str(token_path),
            "--json",
            cwd=Path.cwd(),
            env=child_env,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        try:
            stdout, stderr = await asyncio.wait_for(process.communicate(), timeout=15)
        except TimeoutError:
            process.kill()
            await process.wait()
            pytest.fail("Engram CLI process timed out")
        assert process.returncode == 0, stderr.decode()
        curated = json.loads(stdout)
        engram_id = curated["engram_id"]
        record = await postgres_store.get_engram(
            subject=_subject(TENANT_ID, USER_ID, "platform"),
            tenant_id=TENANT_ID,
            user_id=USER_ID,
            project_id="platform",
            engram_id=engram_id,
            scope=_exact("tenant_a.engrams"),
        )
        assert record is not None
        view = await postgres_store.get_engram_view(
            tenant_id=TENANT_ID,
            parent=record,
            engram_id=engram_id,
            expected_revision=record.revision,
            expected_source_hash=record.source_hash,
            expected_content_hash=record.content_hash,
        )
        assert view is not None

        def live_brain_client(tenant_id: str, access_token: ContextToken) -> BrainClient:
            assert tenant_id == TENANT_ID
            assert access_token == reader_token
            return BrainClient(
                host=host,
                tenant_id=tenant_id,
                token=reader_token,
                auth_backend=HmacBackend("platform", PLATFORM_SECRET),
            )

        monkeypatch.setattr(read_engram, "get_brain_client", live_brain_client)
        platform_node = make_platform_node(
            coerce_compiler_node_spec(
                {
                    "name": "brain_get_engram",
                    "type": "tool",
                    "tool_binding": "brain_get_engram",
                    "tool_kind": "platform",
                    "config": {
                        "tool_config": {
                            "engram_id": engram_id,
                            "scope": {"mode": "exact", "path": "tenant_a.engrams"},
                        }
                    },
                }
            ),
            {},
        )
        router_result = await platform_node(_router_state(reader_token), {})
        router_view = router_result["final_output"]
        assert is_object_dict(router_view)
        assert router_view["kind"] == "view"
        assert is_object_dict(router_view["view"])
        assert router_view["view"]["engram_id"] == engram_id

        failed_view = view.model_copy(update={"status": "fidelity_failed"})
        await postgres_store.put_engram_view(
            tenant_id=TENANT_ID,
            parent=record,
            view=failed_view.model_copy(update={"content_hash": failed_view.canonical_digest()}),
        )
        fallback_result = await platform_node(_router_state(reader_token), {})
        router_record = fallback_result["final_output"]
        assert is_object_dict(router_record)
        assert router_record["kind"] == "markdown"
        assert is_object_dict(router_record["markdown"])
        assert router_record["markdown"] == record.model_dump(mode="json")

        deleted = await postgres_store.delete_cell_source(
            command=DeleteCellSourceCommand(
                operation_id=uuid4(),
                subject=CellSourceSubject(tenant_id=TENANT_ID, user_id=USER_ID),
                source=source,
                scope_path="tenant_a.engrams",
                expected_revision_id=created_source.revision_id,
            ),
            producer_source_type="manual",
        )
        assert deleted.outcome == "deleted"

        async with BrainClient(
            host=host,
            tenant_id=TENANT_ID,
            token=reader_token,
            auth_backend=HmacBackend("platform", PLATFORM_SECRET),
        ) as client:
            assert (
                await client.get_engram(
                    engram_id=engram_id,
                    scope=SearchScope(mode="exact", path="tenant_a.engrams"),
                )
                is None
            )
        hidden = await platform_node(_router_state(reader_token), {})
        assert hidden["final_output"] == {
            "eligible": False,
            "reason": "not_authorized_or_not_found",
        }
