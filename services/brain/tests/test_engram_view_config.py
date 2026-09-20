"""JSON-only Engram View configuration, boundary, and composition contracts."""

from __future__ import annotations

from collections.abc import Callable
from hashlib import sha256
from pathlib import Path
from uuid import UUID

import pytest
from contextunity.core.engram_view import (
    ENGRAM_VIEW_MAX_SECTION_BYTES,
    EngramViewEvidenceCell,
    EngramViewEvidenceSection,
    EngramViewSection,
)
from contextunity.core.exceptions import ConfigurationError
from contextunity.core.parsing import json_dumps
from services.brain.tests.engram_sqlite_test_support import command as engram_command
from services.brain.tests.engram_sqlite_test_support import source_managed_cell

import contextunity.brain.core as brain_core
from contextunity.brain.core.config.main import EngramViewConfig, load_config
from contextunity.brain.engrams.edge_evidence_receipts import EngramVerifiedSubject
from contextunity.brain.service.brain_service import BrainService
from contextunity.brain.storage.sqlite import SqliteBrainStore


def _config(path: Path, body: str = "") -> None:
    path.write_text(f"debug: true\n{body}", encoding="utf-8")


def _json_payload() -> str:
    return json_dumps(
        EngramViewEvidenceSection(
            rows=(
                EngramViewEvidenceCell(
                    cell_id=UUID("00000000-0000-0000-0000-000000000001"), content_hash="a" * 64
                ),
            )
        ).model_dump(mode="json"),
        sort_keys=True,
        ensure_ascii=False,
    )


def test_engram_view_policy_defaults_to_json_only_gate_disabled(tmp_path: Path) -> None:
    config_path = tmp_path / "brain.yaml"
    _config(config_path)

    config = load_config(str(config_path))

    assert not config.engram_view.enabled
    assert config.engram_view.max_index_bytes == 65_536
    assert config.engram_view.max_sections == 16


@pytest.mark.parametrize(
    ("field", "environment", "value"),
    [
        pytest.param("max_index_bytes", "BRAIN_ENGRAM_VIEW_MAX_INDEX_BYTES", "1024", id="bytes"),
        pytest.param("max_sections", "BRAIN_ENGRAM_VIEW_MAX_SECTIONS", "2", id="sections"),
        pytest.param(
            "max_fidelity_delta", "BRAIN_ENGRAM_VIEW_MAX_FIDELITY_DELTA", "0", id="fidelity"
        ),
    ],
)
def test_nested_environment_values_are_typed_and_conflict_checked(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, field: str, environment: str, value: str
) -> None:
    config_path = tmp_path / "brain.yaml"
    _config(config_path)
    monkeypatch.setenv(environment, value)

    assert getattr(load_config(str(config_path)).engram_view, field) == int(value)
    _config(config_path, f"engram_view:\n  {field}: {int(value) + 1}\n")
    with pytest.raises(ConfigurationError, match="conflicts"):
        load_config(str(config_path))


def test_view_gate_environment_enables_json_projection(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    config_path = tmp_path / "brain.yaml"
    _config(config_path)
    monkeypatch.setenv("BRAIN_ENGRAM_VIEW_ENABLED", "true")

    assert load_config(str(config_path)).engram_view.enabled


def test_view_gate_rejects_yaml_environment_conflict(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    config_path = tmp_path / "brain.yaml"
    _config(config_path, "engram_view:\n  enabled: false\n")
    monkeypatch.setenv("BRAIN_ENGRAM_VIEW_ENABLED", "true")

    with pytest.raises(ConfigurationError, match="engram_view.enabled conflicts"):
        load_config(str(config_path))


@pytest.mark.parametrize(
    ("field", "value"),
    [
        pytest.param("max_index_bytes", 0, id="zero-bytes"),
        pytest.param("max_index_bytes", 65_537, id="oversize-bytes"),
        pytest.param("max_sections", 0, id="zero-sections"),
        pytest.param("max_sections", 17, id="oversize-sections"),
        pytest.param("max_fidelity_delta", 1, id="fidelity-expansion"),
    ],
)
def test_view_policy_rejects_out_of_range_bounds(tmp_path: Path, field: str, value: int) -> None:
    config_path = tmp_path / "brain.yaml"
    _config(config_path, f"engram_view:\n  {field}: {value}\n")

    with pytest.raises(ValueError, match=field):
        load_config(str(config_path))


@pytest.mark.parametrize("field,value", [("structured_codec_enabled", True), ("codec", "toon")])
def test_removed_codec_configuration_is_forbidden(field: str, value: object) -> None:
    with pytest.raises(ValueError, match="Extra inputs"):
        EngramViewConfig.model_validate({field: value})


def test_json_section_rejects_bad_hash_row_count_and_byte_boundary() -> None:
    payload = _json_payload()
    digest = sha256(payload.encode()).hexdigest()

    assert (
        EngramViewSection(payload=payload, content_hash=digest, token_count=1, source_rows=1)
        .decoded()
        .rows[0]
        .kind
        == "brain_cell"
    )
    with pytest.raises(ValueError, match="content hash"):
        EngramViewSection(payload=payload, content_hash="b" * 64, token_count=1, source_rows=1)
    with pytest.raises(ValueError, match="source row count"):
        EngramViewSection(payload=payload, content_hash=digest, token_count=1, source_rows=0)
    oversized = "x" * (ENGRAM_VIEW_MAX_SECTION_BYTES + 1)
    with pytest.raises(ValueError, match="byte limit"):
        EngramViewSection(
            payload=oversized,
            content_hash=sha256(oversized.encode()).hexdigest(),
            token_count=1,
            source_rows=0,
        )


@pytest.mark.asyncio
async def test_yaml_bounds_reach_brain_composition_without_caller_overrides(
    monkeypatch: pytest.MonkeyPatch,
    sqlite_store: SqliteBrainStore,
    tmp_path: Path,
    engram_subject_factory: Callable[[str, str, str], EngramVerifiedSubject],
) -> None:
    config_path = tmp_path / "brain.yaml"
    _config(
        config_path,
        "engrams:\n"
        "  enabled: true\n"
        "engram_view:\n"
        "  enabled: true\n"
        "  max_index_bytes: 65536\n"
        "  max_sections: 16\n"
        "  max_fidelity_delta: 0\n",
    )
    config = load_config(str(config_path))
    monkeypatch.setattr(brain_core, "get_core_config", lambda: config)
    service = BrainService(storage=sqlite_store)
    record = await service.engram_curator.curate_engram_candidate(
        subject=engram_subject_factory("tenant-a", "user-a", "project-a"),
        tenant_id="tenant-a",
        user_id="user-a",
        project_id="project-a",
        command=engram_command(cell_id=source_managed_cell(sqlite_store)),
    )

    outcome = await sqlite_store.get_engram_view_generation_outcome(
        tenant_id="tenant-a",
        engram_id=str(record.engram_id),
        expected_revision=record.revision,
        expected_source_hash=record.source_hash,
        expected_content_hash=record.content_hash,
    )

    assert outcome is not None
    assert (outcome.status, outcome.pin_state) == ("generated", "pin_set")
