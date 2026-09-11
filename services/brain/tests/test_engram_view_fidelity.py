"""Deterministic fidelity and reduction admission contracts for Engram Views."""

from __future__ import annotations

from pathlib import Path

import pytest
from contextunity.core.engram_view import EngramViewLine
from contextunity.core.engrams import EngramRecord
from services.brain.tests.engram_sqlite_test_support import command, source_managed_cell

import contextunity.brain.engrams.view as view_module
from contextunity.brain.engrams.curator import EngramCurator, EngramPolicySettings
from contextunity.brain.engrams.edge_evidence_receipts import EngramVerifiedSubject
from contextunity.brain.engrams.view import EngramViewPolicySettings, generate_engram_view
from contextunity.brain.engrams.view_fidelity import (
    EngramViewReductionEligibility,
    fidelity_canary,
    fidelity_delta,
)
from contextunity.brain.storage.sqlite import SqliteBrainStore


def _settings() -> EngramViewPolicySettings:
    return EngramViewPolicySettings(
        enabled=True,
        structured_codec_enabled=False,
        max_index_bytes=65_536,
        max_sections=16,
        minimum_savings_percent=18,
        max_fidelity_delta=0,
    )


def _markdown(words: int) -> str:
    return " ".join(f"answer-{index}" for index in range(words))


async def _record(
    store: SqliteBrainStore,
    *,
    subject: EngramVerifiedSubject,
    markdown: str,
) -> EngramRecord:
    record = await store.curate_engram(
        subject=subject,
        tenant_id="tenant-a",
        user_id="user-a",
        project_id="project-a",
        command=command(cell_id=source_managed_cell(store)),
    )
    return record.model_copy(update={"markdown": markdown})


@pytest.mark.asyncio
async def test_independent_fidelity_canary_rejects_renderer_shaped_answer_mutations(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    engram_subject: EngramVerifiedSubject,
) -> None:
    store = SqliteBrainStore(str(tmp_path / "brain.sqlite3"))
    record = await _record(store, subject=engram_subject, markdown=_markdown(512))
    view = generate_engram_view(record, _settings()).view

    assert view is not None
    mismatched = view.model_copy(
        update={"lines": (EngramViewLine(line_id=view.lines[0].line_id, text="wrong answer"),)}
    )
    assert fidelity_delta(record, mismatched.lines) == 1
    assert fidelity_canary(record, mismatched, max_fidelity_delta=0) is False
    assert fidelity_canary(record, mismatched, max_fidelity_delta=1) is True

    def renderer_shaped_mutation(
        items: tuple[str, ...], token_budget: int | None
    ) -> tuple[str, ...]:
        return tuple(f"{item.split()[0]} wrong-answer" for item in items)

    monkeypatch.setattr(view_module, "_line_texts", renderer_shaped_mutation)
    curator = EngramCurator(
        storage=store,
        settings=EngramPolicySettings(enabled=True, policy_version="test/v1"),
        view_settings=_settings(),
    )
    curate_command = command(cell_id=source_managed_cell(store), markdown="canary persistence")
    persisted = await curator.curate_engram_candidate(
        subject=engram_subject,
        tenant_id="tenant-a",
        user_id="user-a",
        project_id="project-a",
        command=curate_command,
    )
    outcome = await store.get_engram_view_generation_outcome(
        tenant_id="tenant-a",
        engram_id=str(persisted.engram_id),
        expected_revision=persisted.revision,
        expected_source_hash=persisted.source_hash,
        expected_content_hash=persisted.content_hash,
    )

    assert outcome is not None
    assert (outcome.status, outcome.pin_state) == ("fidelity_failed", "pin_degraded")


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("markdown", "admitted"),
    (
        pytest.param(
            "\n\n".join(f"q{index} a{index}" for index in range(256)), False, id="below-target"
        ),
        pytest.param(_markdown(512), True, id="within-target"),
        pytest.param(
            "\n\n".join([*(f"q{index}" for index in range(256)), _markdown(1_000)]),
            False,
            id="above-target",
        ),
    ),
)
async def test_reduction_target_gates_actual_eligible_generated_content(
    tmp_path: Path,
    engram_subject: EngramVerifiedSubject,
    markdown: str,
    admitted: bool,
) -> None:
    store = SqliteBrainStore(str(tmp_path / "brain.sqlite3"))
    record = await _record(store, subject=engram_subject, markdown=markdown)
    assert EngramViewReductionEligibility.from_markdown(markdown).is_eligible is True

    generation = generate_engram_view(record, _settings())

    assert (generation.view is not None) is admitted
    assert generation.status == ("generated" if admitted else "fidelity_failed")
    if generation.view is not None:
        assert 40 <= generation.view.token_reduction_percent <= 60


@pytest.mark.asyncio
async def test_reduction_target_bypasses_small_content_without_rejecting_the_view(
    tmp_path: Path,
    engram_subject: EngramVerifiedSubject,
) -> None:
    store = SqliteBrainStore(str(tmp_path / "brain.sqlite3"))
    record = await _record(store, subject=engram_subject, markdown=_markdown(16))

    generation = generate_engram_view(record, _settings())

    assert EngramViewReductionEligibility.from_markdown(record.markdown).is_eligible is False
    assert generation.view is not None
    assert generation.status == "generated"
