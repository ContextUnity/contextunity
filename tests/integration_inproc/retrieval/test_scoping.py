"""C1/C2 compiled Router graph-first boundary scoping contracts."""

from __future__ import annotations

from pathlib import Path

import pytest
from contextunity.router.cortex.compiler.memory_injection.prompt import (
    format_memory_context_for_prompt,
)
from contextunity.router.cortex.fault_spool import get_router_fault_spool

from tests.integration_inproc.brain.harness import RecordingBoundaryInterceptor
from tests.integration_inproc.retrieval._support import (
    FULL_ACCESS_PERMISSIONS,
    PROJECT_ID,
    RESOLVER_MARKER,
    RETRIEVAL_PRIMITIVE_RPCS,
    TENANT_ID,
    UDB_FAULT_RPCS,
    USER_ID,
    compile_memory_graph,
    graph_first_harness,
    invoke_memory_graph,
    router_graph_first_env,
    seed_resolver_engram_with_view,
)

pytestmark = [pytest.mark.integration, pytest.mark.inproc]


@pytest.mark.asyncio
async def test_compiled_router_projects_matched_engram_view_without_raw_cell_or_udb_fault(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Matched graph-first read projects derived EngramView without raw Cell or UDB fault."""
    recorder = RecordingBoundaryInterceptor()
    async with graph_first_harness(recorder=recorder) as harness:
        token = harness.token(
            tenant=TENANT_ID, permissions=FULL_ACCESS_PERMISSIONS, project_id=PROJECT_ID, user_id=USER_ID
        )
        with router_graph_first_env(harness.address, monkeypatch, fault_spool_root=tmp_path / "fault-spool") as cfg:
            assert cfg.memory.graph_first_retrieval.enabled is True
            seeded = await seed_resolver_engram_with_view(harness, token)
            assert seeded.ingest_outcome == "created" and seeded.seeded_cell_count == 1
            assert seeded.curated.eligibility.eligible is True and seeded.view is not None
            compiled = compile_memory_graph()
            recorder.methods.clear()
            observable = await invoke_memory_graph(compiled, token, RESOLVER_MARKER)
            spool_status = get_router_fault_spool().status()
    prompt = format_memory_context_for_prompt(observable)
    assert prompt is not None
    assert all(line.text.strip() in prompt for line in seeded.view.lines)
    assert seeded.curated.markdown not in prompt
    assert RESOLVER_MARKER not in prompt
    assert sum(method.endswith("/RetrieveContext") for method in recorder.methods) == 1
    assert not any(method.endswith(f"/{rpc}") for method in recorder.methods for rpc in RETRIEVAL_PRIMITIVE_RPCS)
    assert not any(method.endswith(f"/{rpc}") for method in recorder.methods for rpc in UDB_FAULT_RPCS)
    assert spool_status.pending_count == spool_status.replayed_count == spool_status.poison_count == 0


@pytest.mark.asyncio
async def test_compiled_router_isolates_terminal_no_evidence_without_leaking_cell_or_engram(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Unmatched graph-first read emits neither seeded Engram Markdown nor raw Cell text."""
    recorder = RecordingBoundaryInterceptor()
    async with graph_first_harness(recorder=recorder) as harness:
        token = harness.token(
            tenant=TENANT_ID, permissions=FULL_ACCESS_PERMISSIONS, project_id=PROJECT_ID, user_id=USER_ID
        )
        with router_graph_first_env(harness.address, monkeypatch, fault_spool_root=tmp_path / "fault-spool"):
            seeded = await seed_resolver_engram_with_view(harness, token)
            assert seeded.view is not None
            compiled = compile_memory_graph()
            recorder.methods.clear()
            observable = await invoke_memory_graph(compiled, token, "unmatched graph-first query")
            spool_status = get_router_fault_spool().status()
    prompt = format_memory_context_for_prompt(observable) or ""
    assert "# Graph-first resolver evidence" not in prompt
    assert RESOLVER_MARKER not in prompt
    assert sum(method.endswith("/RetrieveContext") for method in recorder.methods) == 1
    assert not any(method.endswith(f"/{rpc}") for method in recorder.methods for rpc in RETRIEVAL_PRIMITIVE_RPCS)
    assert not any(method.endswith(f"/{rpc}") for method in recorder.methods for rpc in UDB_FAULT_RPCS)
    assert spool_status.pending_count == spool_status.replayed_count == spool_status.poison_count == 0
