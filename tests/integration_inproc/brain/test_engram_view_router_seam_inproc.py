"""Router's View-or-fresh-Markdown seam through a real Brain grpc.aio server."""

from __future__ import annotations

from hashlib import sha256
from pathlib import Path

import pytest
from contextunity.brain.core.config import load_config, reset_core_config, set_core_config
from contextunity.brain.core.config.main import EngramViewConfig
from contextunity.brain.engrams.edge_evidence_receipts import EngramVerifiedSubject
from contextunity.brain.service.composition import create_brain_server_composition
from contextunity.brain.storage.sqlite import SqliteBrainStore
from contextunity.core import BrainClient, TokenBuilder
from contextunity.core.config import get_core_config
from contextunity.core.engram_view import (
    EngramViewIndex,
    EngramViewLine,
    EngramViewPromptCacheMetadata,
    EngramViewRequest,
)
from contextunity.core.engrams import EngramRecord
from contextunity.core.narrowing import as_json_dict, as_json_dict_list, json_dict_list_as_json
from contextunity.core.parsing import json_dumps
from contextunity.core.permissions import Permissions
from contextunity.core.search_cells import SearchScope
from contextunity.core.signing import HmacBackend
from contextunity.core.tokens import ContextToken, ProjectBound
from contextunity.router.cortex.compiler.platform_tools.brain.executors import brain_get_engram_executor
from contextunity.router.cortex.compiler.platform_tools.brain.schemas import BrainGetEngramConfig
from contextunity.router.cortex.types import GraphState

from services.brain.tests.engram_evidence_test_support import engram_command, source_cell_id
from tests.integration.brain.engram_test_support import brain_server, brain_service
from tests.integration.brain.engram_test_support import engram_config as make_engram_config

pytestmark = [pytest.mark.integration, pytest.mark.inproc]


def _router_state(token: ContextToken) -> GraphState:
    return {
        "messages": [],
        "metadata": {},
        "tenant_id": "tenant-a",
        "session_id": "",
        "platform": "test",
        "access_token": token,
        "iteration": 0,
        "max_iterations": 1,
        "allowed_tools": [],
        "denied_tools": [],
        "trace_id": None,
        "_start_ts": 0.0,
        "__token__": token,
        "final_output": {},
        "structured_output": "",
        "intermediate_results": {},
        "_last_node": "",
        "_raw_output": "",
        "dynamic": {},
    }


def _obsolete_section_digest(view: EngramViewIndex) -> str:
    """Return the legacy aggregate receipt with only one persisted codec changed."""
    payload = as_json_dict(view.model_dump(mode="json", exclude={"content_hash"}))
    sections = as_json_dict_list(payload.get("sections"))
    if not sections:
        raise AssertionError("View fixture must contain one JSON section")
    obsolete = dict(sections[0])
    obsolete["codec"] = "toon"
    payload["sections"] = json_dict_list_as_json([obsolete, *sections[1:]])
    serialized = json_dumps(payload, sort_keys=True, ensure_ascii=False)
    return sha256(serialized.encode()).hexdigest()


@pytest.mark.asyncio
async def test_router_reauthorizes_fresh_markdown_after_a_persisted_invalid_view(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    config = make_engram_config()
    config.engram_view = EngramViewConfig(enabled=True)
    config.security.platform_secret = "test-secret-1234"
    set_core_config(config)
    store = SqliteBrainStore(str(tmp_path / "router-view.sqlite3"), vector_dim=8)
    token = TokenBuilder().mint_root(
        user_ctx={},
        permissions=(Permissions.BRAIN_READ, Permissions.BRAIN_WRITE, Permissions.ADMIN_WRITE),
        allowed_tenants=("tenant-a",),
        project_binding=ProjectBound("test-project"),
        user_id="user-a",
        ttl_s=60,
    )
    try:
        async with brain_server(brain_service(store), config) as host:
            async with BrainClient(
                host=host,
                token=token,
                tenant_id="tenant-a",
                auth_backend=HmacBackend("test-project", project_secret="test-secret-1234"),
            ) as client:
                curated = await client.curate_engram(engram_command(await source_cell_id(store)))
                current_view = await store.get_engram_view(
                    tenant_id="tenant-a",
                    parent=curated,
                    engram_id=str(curated.engram_id),
                    expected_revision=curated.revision,
                    expected_source_hash=curated.source_hash,
                    expected_content_hash=curated.content_hash,
                )
                assert current_view is not None
                with store.get_sqlite_connection() as db:
                    canonical_before = db.execute(
                        "SELECT source_hash, content_hash FROM engram_revisions WHERE tenant_id = ? AND engram_id = ? AND revision = ?",
                        ("tenant-a", str(curated.engram_id), curated.revision),
                    ).fetchone()
                    db.execute(
                        "UPDATE engram_view_indexes SET content_hash = ? WHERE tenant_id = ? AND engram_id = ?",
                        (_obsolete_section_digest(current_view), "tenant-a", str(curated.engram_id)),
                    )
                    db.execute(
                        "UPDATE engram_view_sections SET codec = 'toon' WHERE tenant_id = ? AND engram_id = ?",
                        ("tenant-a", str(curated.engram_id)),
                    )
                assert (
                    await client.get_engram_view(
                        EngramViewRequest(
                            engram_id=curated.engram_id,
                            scope=SearchScope(mode="tenant"),
                            expected_revision=curated.revision,
                            expected_source_hash=curated.source_hash,
                            expected_content_hash=curated.content_hash,
                        )
                    )
                    is None
                )
                monkeypatch.setattr(get_core_config(), "brain_url", host)
                result = await brain_get_engram_executor(
                    _router_state(token), BrainGetEngramConfig(engram_id=curated.engram_id)
                )
                with store.get_sqlite_connection() as db:
                    assert (
                        db.execute(
                            "SELECT source_hash, content_hash FROM engram_revisions WHERE tenant_id = ? AND engram_id = ? AND revision = ?",
                            ("tenant-a", str(curated.engram_id), curated.revision),
                        ).fetchone()
                        == canonical_before
                    )
                    assert (
                        db.execute(
                            "SELECT codec FROM engram_view_sections WHERE tenant_id = ? AND engram_id = ?",
                            ("tenant-a", str(curated.engram_id)),
                        ).fetchone()["codec"]
                        == "toon"
                    )
    finally:
        reset_core_config()

    assert result["kind"] == "markdown"
    assert result["markdown"] == curated.model_dump(mode="json")


@pytest.mark.asyncio
async def test_yaml_disabled_view_omits_projection_and_router_returns_authorized_markdown(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """The resolved C0 View gate disables Curator projection without disabling canonical fallback."""
    monkeypatch.setenv("BRAIN_ENGRAMS_ENABLED", "")
    monkeypatch.setenv("BRAIN_ENGRAM_VIEW_ENABLED", "")
    config_path = tmp_path / "brain.yml"
    config_path.write_text(
        "debug: true\n"
        "redis:\n  enabled: false\n"
        "postgres:\n  vector_dim: 8\n"
        "embeddings:\n  provider: deterministic\n  dimension: 8\n  space_id: yaml-view-off-v1\n"
        "engrams:\n  enabled: true\n"
        "engram_view:\n  enabled: false\n",
        encoding="utf-8",
    )
    config = load_config(str(config_path))
    assert config.engram_view.enabled is False
    config.local_mode = True
    config.security.platform_secret = "test-secret-1234"
    set_core_config(config)
    store = SqliteBrainStore(str(tmp_path / "yaml-view-off.sqlite3"), vector_dim=8)
    composition = create_brain_server_composition(config=config, storage=store)
    token = TokenBuilder().mint_root(
        user_ctx={},
        permissions=(Permissions.BRAIN_READ, Permissions.BRAIN_WRITE, Permissions.ADMIN_WRITE),
        allowed_tenants=("tenant-a",),
        project_binding=ProjectBound("test-project"),
        user_id="user-a",
        ttl_s=60,
    )
    port = composition.server.add_insecure_port("127.0.0.1:0")
    await composition.server.start()
    try:
        async with BrainClient(
            host=f"127.0.0.1:{port}",
            token=token,
            tenant_id="tenant-a",
            auth_backend=HmacBackend("test-project", project_secret="test-secret-1234"),
        ) as client:
            curated = await client.curate_engram(engram_command(await source_cell_id(store)))
            assert (
                await store.get_engram_view_generation_outcome(
                    tenant_id="tenant-a",
                    engram_id=str(curated.engram_id),
                    expected_revision=curated.revision,
                    expected_source_hash=curated.source_hash,
                    expected_content_hash=curated.content_hash,
                )
                is None
            )
            monkeypatch.setattr(get_core_config(), "brain_url", f"127.0.0.1:{port}")
            result = await brain_get_engram_executor(
                _router_state(token), BrainGetEngramConfig(engram_id=curated.engram_id)
            )
    finally:
        await composition.server.stop(0)
        reset_core_config()

    assert result == {"kind": "markdown", "markdown": curated.model_dump(mode="json")}


@pytest.mark.asyncio
async def test_router_fails_closed_when_fresh_reauthorization_is_denied(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    config = make_engram_config()
    config.engram_view = EngramViewConfig(enabled=True)
    config.security.platform_secret = "test-secret-1234"
    set_core_config(config)
    store = SqliteBrainStore(str(tmp_path / "router-view-denial.sqlite3"), vector_dim=8)
    token = TokenBuilder().mint_root(
        user_ctx={},
        permissions=(Permissions.BRAIN_READ, Permissions.BRAIN_WRITE, Permissions.ADMIN_WRITE),
        allowed_tenants=("tenant-a",),
        project_binding=ProjectBound("test-project"),
        user_id="user-a",
        ttl_s=60,
    )
    denied_engram_ids: set[str] = set()
    original_get_engram = store.get_engram

    async def deny_fresh_read(
        *,
        subject: EngramVerifiedSubject,
        tenant_id: str,
        user_id: str,
        project_id: str,
        engram_id: str,
        scope: SearchScope,
    ) -> EngramRecord | None:
        if engram_id in denied_engram_ids:
            return None
        return await original_get_engram(
            subject=subject,
            tenant_id=tenant_id,
            user_id=user_id,
            project_id=project_id,
            engram_id=engram_id,
            scope=scope,
        )

    monkeypatch.setattr(store, "get_engram", deny_fresh_read)
    try:
        async with brain_server(brain_service(store), config) as host:
            async with BrainClient(
                host=host,
                token=token,
                tenant_id="tenant-a",
                auth_backend=HmacBackend("test-project", project_secret="test-secret-1234"),
            ) as client:
                curated = await client.curate_engram(engram_command(await source_cell_id(store)))
                await store.put_engram_view(
                    tenant_id="tenant-a",
                    parent=curated,
                    view=EngramViewIndex(
                        engram_id=curated.engram_id,
                        revision=curated.revision,
                        source_hash=curated.source_hash,
                        parent_content_hash=curated.content_hash,
                        content_hash="e" * 64,
                        prompt_cache_metadata=EngramViewPromptCacheMetadata.from_parent(curated),
                        lines=(EngramViewLine(line_id="summary", text="Invalid derived View"),),
                        sections=(),
                        references=(),
                        token_estimate=1,
                        token_reduction_percent=0,
                        codec_decision="json",
                        status="fidelity_failed",
                        pin_state="pin_set",
                    ),
                )
                denied_engram_ids.add(str(curated.engram_id))
                monkeypatch.setattr(get_core_config(), "brain_url", host)
                result = await brain_get_engram_executor(
                    _router_state(token), BrainGetEngramConfig(engram_id=curated.engram_id)
                )
    finally:
        reset_core_config()

    assert result == {"eligible": False, "reason": "not_authorized_or_not_found"}
