"""Graph-first retrieval traversal and derived EngramView corruption fallback contracts."""

from __future__ import annotations

import pytest
from contextunity.router.cortex.compiler.memory_injection.prompt import (
    format_memory_context_for_prompt,
)

from tests.integration_inproc.brain.harness import RecordingBoundaryInterceptor
from tests.integration_inproc.retrieval._support import (
    FULL_ACCESS_PERMISSIONS,
    PROJECT_ID,
    RESOLVER_MARKER,
    TENANT_ID,
    USER_ID,
    compile_memory_graph,
    graph_first_harness,
    invoke_memory_graph,
    retrieval_family_methods,
    router_graph_first_env,
    seed_resolver_engram_with_view,
)

pytestmark = [pytest.mark.integration, pytest.mark.inproc]


@pytest.mark.asyncio
async def test_corrupt_engram_view_falls_back_to_authorized_parent_markdown_via_sole_retrieve_context(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Corrupt derived EngramView falls back to parent Markdown over sole RetrieveContext RPC."""
    recorder = RecordingBoundaryInterceptor()
    async with graph_first_harness(recorder=recorder) as harness:
        token = harness.token(
            tenant=TENANT_ID,
            permissions=FULL_ACCESS_PERMISSIONS,
            project_id=PROJECT_ID,
            user_id=USER_ID,
        )
        with router_graph_first_env(harness.address, monkeypatch):
            seeded = await seed_resolver_engram_with_view(harness, token)
            assert seeded.view is not None
            with harness.storage.get_sqlite_connection() as db:
                db.execute(
                    "UPDATE engram_view_indexes SET content_hash = ? WHERE tenant_id = ? AND engram_id = ?",
                    ("f" * 64, TENANT_ID, str(seeded.curated.engram_id)),
                )
            compiled = compile_memory_graph()
            recorder.methods.clear()
            observable = await invoke_memory_graph(compiled, token, RESOLVER_MARKER)
    prompt = format_memory_context_for_prompt(observable) or ""
    assert seeded.curated.markdown.strip() in prompt
    assert retrieval_family_methods(recorder.methods) == ("/contextunity.brain.BrainService/RetrieveContext",)
