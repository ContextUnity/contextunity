"""Focused wire-codec coverage for service Engram operation payloads."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from contextunity.core.engram_audience import ProjectEngramAudience
from contextunity.core.engram_operations import (
    CommitEngramConsolidation,
    ServiceEngramDraftV2,
    decode_finalize_engram_consolidation_request,
    encode_finalize_engram_consolidation_request,
)
from contextunity.core.engram_resolution import BrainCellResolutionRef
from contextunity.core.engram_sources import (
    EngramSelectedCell,
    GrantEngramSourceInput,
    SelectEngramSourcesReceipt,
    SetTenantEngramAuthorityInput,
    decode_grant_engram_source_input,
    decode_set_tenant_engram_authority_input,
    encode_grant_engram_source_input,
    encode_set_tenant_engram_authority_input,
)
from contextunity.core.engrams import EngramKind

pytestmark = pytest.mark.unit


def test_project_commit_codec_round_trips_nested_strict_selection() -> None:
    """The selected-source receipt remains typed when the commit draft is normalized."""
    now = datetime.now(UTC).replace(microsecond=0)
    cell_id = uuid4()
    audience = ProjectEngramAudience(kind="project", tenant_id="tenant-a", project_id="project-a")
    selection = SelectEngramSourcesReceipt(
        audience=audience,
        accepted_at_start=now - timedelta(minutes=1),
        accepted_at_end=now + timedelta(minutes=1),
        cells=(
            EngramSelectedCell(
                source_id=str(uuid4()),
                source_revision_id=str(uuid4()),
                accepted_at=now,
                manifest_hash="a" * 64,
                grant_id=str(uuid4()),
                grant_revision=1,
                tenant_authority_revision=None,
                cell_id=str(cell_id),
                record_key="cell/one",
                content="source content",
                content_hash="b" * 64,
            ),
        ),
    )
    request = CommitEngramConsolidation(
        action="commit",
        operation_id=uuid4(),
        audience=audience,
        input_digest_version=2,
        input_digest="c" * 64,
        selection=selection,
        previous_engram_id=None,
        expected_revision=None,
        draft=ServiceEngramDraftV2(
            markdown="# Project runbook",
            kind=EngramKind.RUNBOOK,
            linked_cell_ids=(cell_id,),
            evidence_refs=(BrainCellResolutionRef(id=cell_id),),
            submitted_confidence=0.8,
        ),
    )

    decoded = decode_finalize_engram_consolidation_request(encode_finalize_engram_consolidation_request(request))

    assert decoded == request


def test_tenant_authority_codec_restores_exact_struct_revision() -> None:
    """The strict authority CAS decoder accepts only a lossless Struct integer."""
    request = SetTenantEngramAuthorityInput(
        tenant_id="tenant-a",
        publisher_project_id="project-a",
        expected_revision=4,
    )

    encoded = encode_set_tenant_engram_authority_input(request)

    assert encoded["expected_revision"] == 4
    assert decode_set_tenant_engram_authority_input({**encoded, "expected_revision": 4.0}) == request


def test_source_grant_codec_preserves_exact_source_identity() -> None:
    """A grant request retains its closed audience and immutable source pins on the wire."""
    request = GrantEngramSourceInput(
        tenant_id="tenant-a",
        audience_kind="project",
        audience_id="project-a",
        source_kind="cell_source",
        source_id="00000000-0000-4000-8000-000000000001",
        source_revision_id="00000000-0000-4000-8000-000000000002",
        expected_revision=0,
    )

    encoded = encode_grant_engram_source_input(request)

    assert decode_grant_engram_source_input(encoded) == request
