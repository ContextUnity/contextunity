from __future__ import annotations

from uuid import uuid4

import pytest

from tests_support.phase4_runbook import (
    PHASE4_OWNER_TEST_REFS,
    Phase4RunbookEvidence,
    Phase4SuiteEvidence,
    publish_phase4_runbook,
    render_phase4_runbook,
)

pytestmark = pytest.mark.inproc


def _evidence() -> Phase4RunbookEvidence:
    suites = tuple(
        Phase4SuiteEvidence.model_validate(
            {
                "owner": owner,
                "test_ref": test_ref,
                "status": "passed",
                "passed": 1,
                "failed": 0,
                "skipped": 0,
            }
        )
        for owner, test_ref in PHASE4_OWNER_TEST_REFS.items()
    )
    return Phase4RunbookEvidence(
        evidence_kind="compositional_fixture",
        receipt_hash=f"sha256:{'c' * 64}",
        suite_results=suites,
        trace_ids=(str(uuid4()),),
    )


@pytest.mark.asyncio
async def test_phase4_runbook_publication_roundtrip_is_bounded_and_idempotent(
    brain_grpc_addr: str,
    token_builder,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.core.config import get_core_config
    from contextunity.core.sdk import BrainClient

    monkeypatch.setattr(get_core_config(), "brain_url", brain_grpc_addr)
    docs_token = token_builder.mint_root(
        user_ctx={},
        permissions=("docs:read", "docs:write"),
        allowed_tenants=("_doc",),
        ttl_s=3600.0,
    )
    client = BrainClient(host=brain_grpc_addr, token=docs_token, tenant_id="_doc")
    evidence = _evidence()
    rendered = render_phase4_runbook(evidence)
    try:
        first = await publish_phase4_runbook(client, evidence, enabled=True)
        second = await publish_phase4_runbook(client, evidence, enabled=True)
        stored = await client.query_cells(
            tenant_id="_doc",
            cell_kind="documentation",
            source_type="documentation",
            scope_path="_doc.phase4.runbooks",
            metadata_filter={"runbook_hash": rendered.content_hash},
            limit=2,
        )
    finally:
        await client.channel.close()

    assert first is not None
    assert second is not None
    assert first["id"] == second["id"] == rendered.cell_id
    assert first["content_hash"] == second["content_hash"] == rendered.content_hash
    assert len(stored) == 1
    assert stored[0]["id"] == rendered.cell_id
    assert stored[0]["content_hash"] == rendered.content_hash
    assert stored[0]["content"] == rendered.content
