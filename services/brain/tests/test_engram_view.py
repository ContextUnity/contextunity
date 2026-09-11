"""Disposable Engram View generation and SQLite durability contracts."""

from __future__ import annotations

from hashlib import sha256
from pathlib import Path
from uuid import UUID, uuid4

import pytest
from contextunity.core.cell_edges import CellRelation
from contextunity.core.engram_view import (
    EngramViewIndex,
    EngramViewLine,
    EngramViewPromptCacheMetadata,
)
from contextunity.core.engrams import (
    CellEdgeRevisionRef,
    EngramCommand,
    EngramEvidenceUuidRef,
    EngramKind,
    EngramRecord,
)
from contextunity.core.parsing import json_dumps, json_loads
from contextunity.core.search_cells import SearchScope
from contextunity.core.toon import (
    EncodedSection,
    StructuredBrainCellRow,
    StructuredCellEdgeRow,
    StructuredSection,
)
from contextunity.core.types import is_object_dict
from services.brain.tests.engram_sqlite_test_support import command as engram_command
from services.brain.tests.engram_sqlite_test_support import engram_counts, source_managed_cell
from tests.integration.brain.engram_test_support import create_edge, source_cell

import contextunity.brain.engrams.curator as curator_module
from contextunity.brain.core.exceptions import BrainValidationError
from contextunity.brain.engrams.curator import EngramCurator, EngramPolicySettings
from contextunity.brain.engrams.edge_evidence_receipts import EngramVerifiedSubject
from contextunity.brain.engrams.view import EngramViewPolicySettings, build_engram_view
from contextunity.brain.storage.sqlite import SqliteBrainStore


def _settings(
    *,
    enabled: bool = True,
    structured_codec_enabled: bool = False,
    max_index_bytes: int = 65_536,
    max_sections: int = 16,
    minimum_savings_percent: int = 18,
    max_fidelity_delta: int = 0,
) -> EngramViewPolicySettings:
    return EngramViewPolicySettings(
        enabled=enabled,
        structured_codec_enabled=structured_codec_enabled,
        max_index_bytes=max_index_bytes,
        max_sections=max_sections,
        minimum_savings_percent=minimum_savings_percent,
        max_fidelity_delta=max_fidelity_delta,
    )


async def _record(
    store: SqliteBrainStore, *, subject: EngramVerifiedSubject, markdown: str = "signal\n" * 16
) -> EngramRecord:
    record = await store.curate_engram(
        subject=subject,
        tenant_id="tenant-a",
        user_id="user-a",
        project_id="project-a",
        command=engram_command(cell_id=source_managed_cell(store)),
    )
    return record.model_copy(update={"markdown": markdown})


def _stored_view(
    record: EngramRecord, *, sections: tuple[EncodedSection, ...] = ()
) -> EngramViewIndex:
    view = EngramViewIndex(
        engram_id=record.engram_id,
        revision=record.revision,
        source_hash=record.source_hash,
        parent_content_hash=record.content_hash,
        content_hash="d" * 64,
        prompt_cache_metadata=EngramViewPromptCacheMetadata.from_parent(record),
        lines=(EngramViewLine(line_id="summary", text="View"),),
        sections=sections,
        references=(),
        token_estimate=2,
        token_reduction_percent=80,
        codec_decision="json_disabled",
        status="generated",
        pin_state="pin_set",
    )
    return view.model_copy(update={"content_hash": view.canonical_digest()})


def _tampered_view(view: EngramViewIndex, field: str) -> EngramViewIndex:
    replacements: dict[str, object] = {
        "prompt_cache_key": "f" * 64,
        "parent_engram_id": uuid4(),
        "parent_revision": view.revision + 1,
        "parent_source_hash": "f" * 64,
        "parent_cache_key": "f" * 64,
        "parent_scope_hash": "f" * 64,
        "parent_cache_stability": "invalid",
    }
    metadata = view.prompt_cache_metadata.model_copy(update={field: replacements[field]})
    tampered = view.model_copy(update={"prompt_cache_metadata": metadata})
    return tampered.model_copy(update={"content_hash": tampered.canonical_digest()})


def _section(payload: str) -> EncodedSection:
    structured = StructuredSection(
        rows=(
            StructuredBrainCellRow(
                cell_id=UUID(int=0),
                content_hash=sha256(payload.encode()).hexdigest(),
                title=payload,
            ),
        )
    )
    encoded = json_dumps(structured.model_dump(mode="json"), sort_keys=True, ensure_ascii=False)
    return EncodedSection(
        codec="json_disabled",
        payload=encoded,
        content_hash=sha256(encoded.encode()).hexdigest(),
        token_count=len(encoded.split()),
        source_rows=1,
    )


@pytest.mark.asyncio
async def test_generation_emits_parent_pinned_json_view_without_a_global_savings_gate(
    tmp_path: Path, engram_subject: EngramVerifiedSubject
) -> None:
    record = await _record(
        SqliteBrainStore(str(tmp_path / "brain.sqlite3")), subject=engram_subject
    )

    view = build_engram_view(record, _settings())

    assert view is not None
    assert view.parent_content_hash == record.content_hash
    assert view.prompt_cache_metadata.matches_parent(record)
    assert record.markdown not in json_dumps(view.prompt_cache_metadata.model_dump(mode="json"))
    assert view.codec_decision == "json_disabled"
    assert view.token_reduction_percent == 0
    assert record.markdown == "signal\n" * 16


@pytest.mark.asyncio
async def test_generation_uses_toon_when_the_structured_codec_meets_its_savings_gate(
    tmp_path: Path, engram_subject: EngramVerifiedSubject
) -> None:
    record = await _record(
        SqliteBrainStore(str(tmp_path / "brain.sqlite3")), subject=engram_subject
    )

    view = build_engram_view(record, _settings(structured_codec_enabled=True))

    assert view is not None
    assert view.codec_decision == "toon"


@pytest.mark.asyncio
async def test_generation_addresses_logical_reflow_independent_items(
    tmp_path: Path, engram_subject: EngramVerifiedSubject
) -> None:
    """Logical item IDs survive source line reflow rather than tracking offsets."""
    record = await _record(
        SqliteBrainStore(str(tmp_path / "brain.sqlite3")), subject=engram_subject
    )
    compact = record.model_copy(update={"markdown": "Alpha beta gamma Delta epsilon\n\nZeta eta"})
    reflowed = record.model_copy(update={"markdown": "Alpha beta gamma\nDelta epsilon\n\nZeta eta"})

    compact_view = build_engram_view(compact, _settings())
    reflowed_view = build_engram_view(reflowed, _settings())

    assert compact_view is not None
    assert reflowed_view is not None
    assert compact_view.lines == reflowed_view.lines
    assert all(line.line_id.startswith("item-") for line in compact_view.lines)


@pytest.mark.asyncio
async def test_generation_falls_back_to_json_when_toon_cannot_meet_the_savings_gate(
    tmp_path: Path, engram_subject: EngramVerifiedSubject
) -> None:
    store = SqliteBrainStore(str(tmp_path / "brain.sqlite3"))
    record = await store.curate_engram(
        subject=engram_subject,
        tenant_id="tenant-a",
        user_id="user-a",
        project_id="project-a",
        command=engram_command(cell_id=source_managed_cell(store)),
    )
    canonical_before = record.model_copy(deep=True)

    view = build_engram_view(
        record,
        _settings(structured_codec_enabled=True, minimum_savings_percent=90),
    )

    assert view is not None
    assert view.codec_decision == "json_insufficient_savings"
    assert view.engram_id == record.engram_id
    assert view.revision == record.revision
    assert view.source_hash == record.source_hash
    assert view.parent_content_hash == record.content_hash
    assert record == canonical_before
    assert len(view.sections) == 1
    fallback = view.sections[0]
    expected_section = StructuredSection(
        rows=tuple(
            StructuredBrainCellRow(
                cell_id=receipt.cell_id,
                content_hash=receipt.content_hash.removeprefix("sha256:"),
            )
            for receipt in record.provenance.dependencies
        )
    )
    expected_payload = json_dumps(
        expected_section.model_dump(mode="json"),
        sort_keys=True,
        ensure_ascii=False,
    )
    assert fallback.codec == "json_insufficient_savings"
    assert view.status == "fallback_used"
    assert fallback.payload == expected_payload
    assert StructuredSection.model_validate(json_loads(fallback.payload)) == expected_section
    assert fallback.source_rows == len(expected_section.rows)
    assert fallback.content_hash == sha256(expected_payload.encode("utf-8")).hexdigest()


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "redacted",
    [
        pytest.param(True, id="redacted"),
        pytest.param(False, id="ineligible"),
    ],
)
async def test_generation_rejects_redacted_or_ineligible_canonical_records(
    tmp_path: Path, redacted: bool, engram_subject: EngramVerifiedSubject
) -> None:
    record = await _record(
        SqliteBrainStore(str(tmp_path / "brain.sqlite3")), subject=engram_subject
    )
    if redacted:
        record = record.model_copy(update={"redaction_status": "redacted"})
    else:
        record = record.model_copy(
            update={"eligibility": record.eligibility.model_copy(update={"eligible": False})}
        )

    assert build_engram_view(record, _settings()) is None


@pytest.mark.asyncio
async def test_generation_rejects_an_unmaterializable_closed_evidence_variant(
    tmp_path: Path, engram_subject: EngramVerifiedSubject
) -> None:
    """A declared ref cannot expose content without a matching canonical receipt."""
    record = await _record(
        SqliteBrainStore(str(tmp_path / "brain.sqlite3")), subject=engram_subject
    )
    unsupported = record.model_copy(
        update={"evidence_refs": (EngramEvidenceUuidRef(kind="brain_synapse", id=uuid4()),)}
    )

    assert build_engram_view(unsupported, _settings()) is None


@pytest.mark.asyncio
async def test_generation_materializes_exact_authorized_current_cell_edge_reference(
    tmp_path: Path, engram_subject: EngramVerifiedSubject
) -> None:
    """A CellEdge View row preserves its complete immutable identity receipt."""
    record = await _record(
        SqliteBrainStore(str(tmp_path / "brain.sqlite3")), subject=engram_subject
    )
    reference = CellEdgeRevisionRef(edge_id=uuid4(), revision_id=uuid4(), content_hash="d" * 64)
    edge = StructuredCellEdgeRow(
        edge_id=reference.edge_id,
        revision_id=reference.revision_id,
        content_hash=reference.content_hash,
        relation=CellRelation.SUPPORTS,
    )
    record = record.model_copy(update={"evidence_refs": (reference,)})

    view = build_engram_view(record, _settings(), edge_rows=(edge,))

    assert view is not None
    section = view.bound_section(reference)
    assert section is not None
    assert section.rows == (edge,)


@pytest.mark.asyncio
async def test_curator_generation_materializes_only_the_persisted_replay_validated_celledge_receipt(
    tmp_path: Path, engram_subject: EngramVerifiedSubject
) -> None:
    """Curator never substitutes a live CellEdge lookup for the persisted receipt."""
    store = SqliteBrainStore(str(tmp_path / "brain.sqlite3"))
    source = await source_cell(store, tenant_id="tenant-a", user_id=None, visibility="tenant")
    target = await source_cell(store, tenant_id="tenant-a", user_id=None, visibility="tenant")
    edge = await create_edge(
        store,
        tenant_id="tenant-a",
        source_cell_id=source.cell_id,
        target_cell_id=target.cell_id,
    )
    curator = EngramCurator(
        storage=store,
        settings=EngramPolicySettings(
            enabled=True, policy_version="contextunity.engram-curation/v1"
        ),
        view_settings=_settings(),
    )

    record = await curator.curate_engram_candidate(
        subject=engram_subject,
        tenant_id="tenant-a",
        user_id="user-a",
        project_id="project-a",
        command=EngramCommand(
            operation_id=uuid4(),
            markdown="# Exact CellEdge receipt",
            kind=EngramKind.TOPOLOGY,
            linked_cell_ids=(source.cell_id,),
            evidence_refs=(edge.evidence_ref(),),
            submitted_confidence=0.5,
        ),
    )

    view = await store.get_engram_view(
        tenant_id="tenant-a",
        parent=record,
        engram_id=str(record.engram_id),
        expected_revision=record.revision,
        expected_source_hash=record.source_hash,
        expected_content_hash=record.content_hash,
    )

    assert view is not None
    assert view.bound_section(edge.evidence_ref()) == StructuredSection(
        rows=(
            StructuredCellEdgeRow(
                edge_id=edge.edge_id,
                revision_id=edge.revision_id,
                content_hash=edge.content_hash,
                relation=CellRelation.SUPPORTS,
            ),
        )
    )


@pytest.mark.asyncio
async def test_exact_current_source_reads_reject_tenant_visible_foreign_scope_members(
    tmp_path: Path,
) -> None:
    """Exact scope prevents a tenant-visible foreign project Cell or CellEdge source read."""
    store = SqliteBrainStore(str(tmp_path / "brain.sqlite3"))
    scope = SearchScope(mode="exact", path="project_a.engrams")
    source = await source_cell(
        store,
        tenant_id="tenant-a",
        user_id=None,
        visibility="tenant",
        scope_path="project_a.engrams",
    )
    foreign = await source_cell(
        store,
        tenant_id="tenant-a",
        user_id=None,
        visibility="tenant",
        scope_path="project_b.engrams",
    )
    edge = await create_edge(
        store,
        tenant_id="tenant-a",
        source_cell_id=source.cell_id,
        target_cell_id=foreign.cell_id,
    )

    in_scope = await store.get_cell(
        tenant_id="tenant-a",
        cell_id=str(source.cell_id),
        user_id="user-a",
        project_id="project-a",
        scope=scope,
    )
    foreign_cell = await store.get_cell(
        tenant_id="tenant-a",
        cell_id=str(foreign.cell_id),
        user_id="user-a",
        project_id="project-a",
        scope=scope,
    )
    foreign_edge = await store.get_cell_edge_revision(
        tenant_id="tenant-a",
        user_id="user-a",
        project_id="project-a",
        scope=scope,
        reference=edge.evidence_ref(),
    )

    assert in_scope is not None
    assert foreign_cell is None
    assert foreign_edge is None


@pytest.mark.asyncio
async def test_curator_generation_omits_a_celledge_view_when_its_persisted_receipt_mismatches(
    tmp_path: Path, engram_subject: EngramVerifiedSubject
) -> None:
    """A malformed receipt cannot trigger a mutable CellEdge fallback query."""
    store = SqliteBrainStore(str(tmp_path / "brain.sqlite3"))
    source = await source_cell(store, tenant_id="tenant-a", user_id=None, visibility="tenant")
    target = await source_cell(store, tenant_id="tenant-a", user_id=None, visibility="tenant")
    edge = await create_edge(
        store,
        tenant_id="tenant-a",
        source_cell_id=source.cell_id,
        target_cell_id=target.cell_id,
    )
    command = EngramCommand(
        operation_id=uuid4(),
        markdown="# Receipt mismatch",
        kind=EngramKind.TOPOLOGY,
        linked_cell_ids=(source.cell_id,),
        evidence_refs=(edge.evidence_ref(),),
        submitted_confidence=0.5,
    )
    record = await store.curate_engram(
        subject=engram_subject,
        tenant_id="tenant-a",
        user_id="user-a",
        project_id="project-a",
        command=command,
    )
    with store.get_sqlite_connection() as db:
        row = db.execute(
            "SELECT receipt_json FROM engram_edge_subject_receipts WHERE tenant_id = ?",
            ("tenant-a",),
        ).fetchone()
        assert row is not None
        raw = json_loads(str(row["receipt_json"]))
        assert is_object_dict(raw)
        corrupted = dict(raw)
        corrupted["edge_content_hash"] = "f" * 64
        db.execute(
            "UPDATE engram_edge_subject_receipts SET receipt_json = ? WHERE tenant_id = ?",
            (json_dumps(corrupted, sort_keys=True), "tenant-a"),
        )
    curator = EngramCurator(
        storage=store,
        settings=EngramPolicySettings(
            enabled=True, policy_version="contextunity.engram-curation/v1"
        ),
        view_settings=_settings(),
    )

    with pytest.raises(BrainValidationError, match="CellEdge subject receipt"):
        await curator.curate_engram_candidate(
            subject=engram_subject,
            tenant_id="tenant-a",
            user_id="user-a",
            project_id="project-a",
            command=command,
        )

    rows = store.fetch_engram_view_rows(
        tenant_id="tenant-a",
        engram_id=str(record.engram_id),
        expected_revision=record.revision,
        expected_source_hash=record.source_hash,
        expected_content_hash=record.content_hash,
    )
    assert store.hydrate_engram_view_rows(parent=record, rows=rows) is None


@pytest.mark.asyncio
async def test_generation_enforces_fidelity_byte_section_and_savings_bounds(
    tmp_path: Path, engram_subject: EngramVerifiedSubject
) -> None:
    record = await _record(
        SqliteBrainStore(str(tmp_path / "brain.sqlite3")), subject=engram_subject
    )

    bounded = build_engram_view(record, _settings(max_sections=1))

    assert bounded is not None
    assert len(bounded.sections) <= 1
    assert build_engram_view(record, _settings(max_index_bytes=1)) is None
    assert build_engram_view(record, _settings(minimum_savings_percent=90)) is not None
    assert build_engram_view(record, _settings(max_fidelity_delta=0)) is not None


@pytest.mark.asyncio
async def test_sqlite_view_readback_requires_every_durable_parent_pin(
    tmp_path: Path, engram_subject: EngramVerifiedSubject
) -> None:
    store = SqliteBrainStore(str(tmp_path / "brain.sqlite3"))
    record = await _record(store, subject=engram_subject)
    view = _stored_view(record)
    await store.put_engram_view(tenant_id="tenant-a", parent=record, view=view)

    assert (
        await store.get_engram_view(
            tenant_id="tenant-a",
            parent=record,
            engram_id=str(record.engram_id),
            expected_revision=record.revision,
            expected_source_hash=record.source_hash,
            expected_content_hash=record.content_hash,
        )
        == view
    )
    restored = await store.get_engram_view(
        tenant_id="tenant-a",
        parent=record,
        engram_id=str(record.engram_id),
        expected_revision=record.revision,
        expected_source_hash=record.source_hash,
        expected_content_hash=record.content_hash,
    )
    assert restored is not None
    assert restored.prompt_cache_metadata == view.prompt_cache_metadata
    assert (
        await store.get_engram_view(
            tenant_id="tenant-a",
            parent=record,
            engram_id=str(record.engram_id),
            expected_revision=record.revision + 1,
            expected_source_hash=record.source_hash,
            expected_content_hash=record.content_hash,
        )
        is None
    )
    assert (
        await store.get_engram_view(
            tenant_id="tenant-a",
            parent=record,
            engram_id=str(record.engram_id),
            expected_revision=record.revision,
            expected_source_hash="f" * 64,
            expected_content_hash=record.content_hash,
        )
        is None
    )


@pytest.mark.asyncio
async def test_prompt_cache_key_excludes_parent_cache_key(
    tmp_path: Path, engram_subject: EngramVerifiedSubject
) -> None:
    """The prompt key is scoped only by declared identity, source, and scope inputs."""
    record = await _record(
        SqliteBrainStore(str(tmp_path / "brain.sqlite3")), subject=engram_subject
    )
    alternate = record.model_copy(update={"cache_key": "f" * 64})

    expected = EngramViewPromptCacheMetadata.from_parent(record)
    altered = EngramViewPromptCacheMetadata.from_parent(alternate)

    assert altered.prompt_cache_key == expected.prompt_cache_key
    assert altered.parent_cache_key != expected.parent_cache_key


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "field",
    (
        "prompt_cache_key",
        "parent_engram_id",
        "parent_revision",
        "parent_source_hash",
        "parent_cache_key",
        "parent_scope_hash",
        "parent_cache_stability",
    ),
)
async def test_sqlite_rejects_every_tampered_prompt_cache_field_after_rehash(
    tmp_path: Path, engram_subject: EngramVerifiedSubject, field: str
) -> None:
    """Neither write nor read accepts rehashed metadata detached from its canonical parent."""
    store = SqliteBrainStore(str(tmp_path / "brain.sqlite3"))
    record = await _record(store, subject=engram_subject)
    view = _stored_view(record)
    tampered = _tampered_view(view, field)
    await store.put_engram_view(tenant_id="tenant-a", parent=record, view=view)

    with pytest.raises(ValueError, match="prompt cache metadata"):
        await store.put_engram_view(tenant_id="tenant-a", parent=record, view=tampered)

    with store.get_sqlite_connection() as db:
        db.execute(
            "UPDATE engram_view_indexes SET prompt_cache_metadata_json = ?, content_hash = ? WHERE tenant_id = ?",
            (
                json_dumps(tampered.prompt_cache_metadata.model_dump(mode="json")),
                tampered.content_hash,
                "tenant-a",
            ),
        )
    rows = store.fetch_engram_view_rows(
        tenant_id="tenant-a",
        engram_id=str(record.engram_id),
        expected_revision=record.revision,
        expected_source_hash=record.source_hash,
        expected_content_hash=record.content_hash,
    )
    assert store.hydrate_engram_view_rows(parent=record, rows=rows) is None


@pytest.mark.asyncio
async def test_sqlite_view_replacement_removes_superseded_sections(
    tmp_path: Path, engram_subject: EngramVerifiedSubject
) -> None:
    store = SqliteBrainStore(str(tmp_path / "brain.sqlite3"))
    record = await _record(store, subject=engram_subject)
    initial = _stored_view(record, sections=(_section("first"), _section("second")))
    replacement = _stored_view(record, sections=(_section("replacement"),))
    await store.put_engram_view(tenant_id="tenant-a", parent=record, view=initial)
    await store.put_engram_view(tenant_id="tenant-a", parent=record, view=replacement)

    restored = await store.get_engram_view(
        tenant_id="tenant-a",
        parent=record,
        engram_id=str(record.engram_id),
        expected_revision=record.revision,
        expected_source_hash=record.source_hash,
        expected_content_hash=record.content_hash,
    )

    assert restored == replacement


@pytest.mark.asyncio
async def test_sqlite_view_treats_malformed_stored_projection_as_unavailable(
    tmp_path: Path,
    engram_subject: EngramVerifiedSubject,
) -> None:
    store = SqliteBrainStore(str(tmp_path / "brain.sqlite3"))
    record = await _record(store, subject=engram_subject)
    view = _stored_view(record)
    await store.put_engram_view(tenant_id="tenant-a", parent=record, view=view)
    with store.get_sqlite_connection() as db:
        db.execute(
            "UPDATE engram_view_indexes SET lines_json = ? WHERE tenant_id = ?",
            ("{}", "tenant-a"),
        )

    assert (
        await store.get_engram_view(
            tenant_id="tenant-a",
            parent=record,
            engram_id=str(record.engram_id),
            expected_revision=record.revision,
            expected_source_hash=record.source_hash,
            expected_content_hash=record.content_hash,
        )
        is None
    )


@pytest.mark.asyncio
async def test_sqlite_view_treats_joined_unsupported_section_codec_as_unavailable(
    tmp_path: Path,
    engram_subject: EngramVerifiedSubject,
) -> None:
    store = SqliteBrainStore(str(tmp_path / "brain.sqlite3"))
    record = await _record(store, subject=engram_subject)
    view = _stored_view(record)
    await store.put_engram_view(tenant_id="tenant-a", parent=record, view=view)
    with store.get_sqlite_connection() as db:
        db.execute(
            """INSERT INTO engram_view_sections (
                tenant_id, engram_id, revision, ordinal, codec, payload, content_hash, token_count, source_rows
            ) VALUES (?, ?, ?, 0, 'unsupported', '{}', ?, 0, 0)""",
            ("tenant-a", str(view.engram_id), view.revision, "0" * 64),
        )

    assert (
        await store.get_engram_view(
            tenant_id="tenant-a",
            parent=record,
            engram_id=str(record.engram_id),
            expected_revision=record.revision,
            expected_source_hash=record.source_hash,
            expected_content_hash=record.content_hash,
        )
        is None
    )


@pytest.mark.asyncio
async def test_sqlite_view_recomputes_its_digest_before_reading(
    tmp_path: Path, engram_subject: EngramVerifiedSubject
) -> None:
    """Any persisted served-field mutation invalidates the whole projection."""
    store = SqliteBrainStore(str(tmp_path / "brain.sqlite3"))
    record = await _record(store, subject=engram_subject)
    view = _stored_view(record)
    await store.put_engram_view(tenant_id="tenant-a", parent=record, view=view)
    with store.get_sqlite_connection() as db:
        db.execute(
            "UPDATE engram_view_indexes SET token_estimate = ? WHERE tenant_id = ?",
            (view.token_estimate + 1, "tenant-a"),
        )

    rows = store.fetch_engram_view_rows(
        tenant_id="tenant-a",
        engram_id=str(record.engram_id),
        expected_revision=record.revision,
        expected_source_hash=record.source_hash,
        expected_content_hash=record.content_hash,
    )
    assert store.hydrate_engram_view_rows(parent=record, rows=rows) is None


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("statement", "params"),
    [
        pytest.param(
            "UPDATE engram_view_indexes SET content_hash = ?", ("0" * 64,), id="content-digest"
        ),
        pytest.param(
            "UPDATE engram_view_indexes SET lines_json = ?",
            ('[{"line_id":"summary","text":"Other"}]',),
            id="lines",
        ),
        pytest.param(
            "UPDATE engram_view_indexes SET references_json = ?", ("[]",), id="references"
        ),
        pytest.param(
            "UPDATE engram_view_indexes SET token_estimate = ?", (3,), id="token-estimate"
        ),
        pytest.param(
            "UPDATE engram_view_indexes SET token_reduction_percent = ?", (79,), id="reduction"
        ),
        pytest.param("UPDATE engram_view_indexes SET codec_decision = ?", ("toon",), id="codec"),
        pytest.param("UPDATE engram_view_indexes SET status = ?", ("fallback_used",), id="status"),
        pytest.param(
            "UPDATE engram_view_indexes SET pin_state = ?", ("pin_refreshed",), id="pin-state"
        ),
        pytest.param("UPDATE engram_view_sections SET token_count = ?", (2,), id="section"),
    ],
)
async def test_sqlite_view_rejects_every_valid_shaped_persisted_mutation(
    tmp_path: Path,
    statement: str,
    params: tuple[str | int, ...],
    engram_subject: EngramVerifiedSubject,
) -> None:
    """Reader corruption checks cover index metadata, receipts, and sections."""
    store = SqliteBrainStore(str(tmp_path / "brain.sqlite3"))
    record = await _record(store, subject=engram_subject)
    view = _stored_view(record, sections=(_section("first"),)).model_copy(
        update={"references": record.evidence_refs}
    )
    view = view.model_copy(update={"content_hash": view.canonical_digest()})
    await store.put_engram_view(tenant_id="tenant-a", parent=record, view=view)
    with store.get_sqlite_connection() as db:
        db.execute(f"{statement} WHERE tenant_id = ?", (*params, "tenant-a"))

    assert (
        await store.get_engram_view(
            tenant_id="tenant-a",
            parent=record,
            engram_id=str(record.engram_id),
            expected_revision=record.revision,
            expected_source_hash=record.source_hash,
            expected_content_hash=record.content_hash,
        )
        is None
    )


def _raise_projection_fault(
    record: EngramRecord, settings: EngramViewPolicySettings, **_: object
) -> EngramViewIndex:
    raise RuntimeError("projection fault")


@pytest.mark.asyncio
async def test_projection_fault_preserves_committed_canonical_engram(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, engram_subject: EngramVerifiedSubject
) -> None:
    store = SqliteBrainStore(str(tmp_path / "brain.sqlite3"))
    curator = EngramCurator(
        storage=store,
        settings=EngramPolicySettings(
            enabled=True, policy_version="contextunity.engram-curation/v1"
        ),
        view_settings=_settings(),
    )
    before = engram_counts(store, tenant_id="tenant-a")
    monkeypatch.setattr(curator_module, "generate_engram_view", _raise_projection_fault)

    with pytest.raises(RuntimeError, match="projection fault"):
        await curator.curate_engram_candidate(
            subject=engram_subject,
            tenant_id="tenant-a",
            user_id="user-a",
            project_id="project-a",
            command=engram_command(cell_id=source_managed_cell(store)),
        )

    after = engram_counts(store, tenant_id="tenant-a")
    assert after == tuple(count + 1 for count in before)


@pytest.mark.asyncio
async def test_idempotent_post_commit_regeneration_records_refreshed_pins(
    tmp_path: Path, engram_subject: EngramVerifiedSubject
) -> None:
    """A second durable projection records regeneration without rolling back its parent."""
    store = SqliteBrainStore(str(tmp_path / "brain.sqlite3"))
    curator = EngramCurator(
        storage=store,
        settings=EngramPolicySettings(
            enabled=True, policy_version="contextunity.engram-curation/v1"
        ),
        view_settings=_settings(),
    )
    command = engram_command(cell_id=source_managed_cell(store))
    first = await curator.curate_engram_candidate(
        subject=engram_subject,
        tenant_id="tenant-a",
        user_id="user-a",
        project_id="project-a",
        command=command,
    )
    second = await curator.curate_engram_candidate(
        subject=engram_subject,
        tenant_id="tenant-a",
        user_id="user-a",
        project_id="project-a",
        command=command,
    )

    view = await store.get_engram_view(
        tenant_id="tenant-a",
        parent=second,
        engram_id=str(second.engram_id),
        expected_revision=second.revision,
        expected_source_hash=second.source_hash,
        expected_content_hash=second.content_hash,
    )
    assert first == second
    assert view is not None
    assert view.status == "regenerated"
    assert view.pin_state == "pin_refreshed"
