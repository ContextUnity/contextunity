"""C0 Engram View policy resolution contracts."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

import pytest
from contextunity.core.exceptions import ConfigurationError
from services.brain.tests.engram_sqlite_test_support import command as engram_command
from services.brain.tests.engram_sqlite_test_support import source_managed_cell

import contextunity.brain.core as brain_core
from contextunity.brain.core.config.main import load_config
from contextunity.brain.engrams.edge_evidence_receipts import EngramVerifiedSubject
from contextunity.brain.service.brain_service import BrainService
from contextunity.brain.storage.sqlite import SqliteBrainStore


def _config(path: Path, body: str = "") -> None:
    path.write_text(f"debug: true\n{body}", encoding="utf-8")


def test_engram_view_policy_defaults_to_both_gates_disabled(tmp_path: Path) -> None:
    config_path = tmp_path / "brain.yaml"
    _config(config_path)

    config = load_config(str(config_path))

    assert not config.engram_view.enabled
    assert not config.engram_view.structured_codec_enabled


def test_engram_view_environment_enables_both_declared_gates(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    config_path = tmp_path / "brain.yaml"
    _config(config_path)
    monkeypatch.setenv("BRAIN_ENGRAM_VIEW_ENABLED", "true")
    monkeypatch.setenv("BRAIN_ENGRAM_VIEW_STRUCTURED_CODEC_ENABLED", "true")
    monkeypatch.setenv("BRAIN_ENGRAM_VIEW_CODEC", "toon")

    config = load_config(str(config_path))

    assert config.engram_view.enabled
    assert config.engram_view.structured_codec_enabled
    assert config.engram_view.codec == "toon"


def test_engram_view_structured_codec_requires_explicit_toon_authority(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    config_path = tmp_path / "brain.yaml"
    _config(config_path, "engram_view:\n  structured_codec_enabled: true\n")

    with pytest.raises(ValueError, match="codec"):
        load_config(str(config_path))
    _config(config_path, "engram_view:\n  structured_codec_enabled: true\n  codec: aaak\n")
    with pytest.raises(ValueError, match="codec"):
        load_config(str(config_path))
    _config(config_path, "engram_view:\n  structured_codec_enabled: true\n")
    monkeypatch.setenv("BRAIN_ENGRAM_VIEW_CODEC", "toon")
    assert load_config(str(config_path)).engram_view.codec == "toon"


@pytest.mark.parametrize(
    ("field", "environment", "value"),
    [
        pytest.param("max_index_bytes", "BRAIN_ENGRAM_VIEW_MAX_INDEX_BYTES", "1024", id="size"),
        pytest.param("max_sections", "BRAIN_ENGRAM_VIEW_MAX_SECTIONS", "2", id="section"),
        pytest.param(
            "minimum_savings_percent", "BRAIN_ENGRAM_VIEW_MINIMUM_SAVINGS_PERCENT", "25", id="codec"
        ),
    ],
)
def test_engram_view_nested_environment_values_are_typed_and_conflict_checked(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, field: str, environment: str, value: str
) -> None:
    config_path = tmp_path / "brain.yaml"
    _config(config_path)
    monkeypatch.setenv(environment, value)

    config = load_config(str(config_path))

    assert getattr(config.engram_view, field) == int(value)
    _config(config_path, f"engram_view:\n  {field}: {int(value) + 1}\n")
    with pytest.raises(ConfigurationError, match="conflicts"):
        load_config(str(config_path))


@pytest.mark.parametrize(
    ("yaml_field", "environment"),
    [
        pytest.param("enabled", "BRAIN_ENGRAM_VIEW_ENABLED", id="view-gate"),
        pytest.param(
            "structured_codec_enabled",
            "BRAIN_ENGRAM_VIEW_STRUCTURED_CODEC_ENABLED",
            id="codec-gate",
        ),
    ],
)
def test_engram_view_rejects_yaml_environment_gate_conflicts(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, yaml_field: str, environment: str
) -> None:
    config_path = tmp_path / "brain.yaml"
    _config(config_path, f"engram_view:\n  {yaml_field}: false\n")
    monkeypatch.setenv(environment, "true")
    if yaml_field == "structured_codec_enabled":
        monkeypatch.setenv("BRAIN_ENGRAM_VIEW_CODEC", "toon")

    with pytest.raises(ConfigurationError, match="conflicts"):
        load_config(str(config_path))


@pytest.mark.parametrize(
    ("field", "value"),
    [
        pytest.param("max_index_bytes", 1, id="minimum-index-bytes"),
        pytest.param("max_index_bytes", 65_536, id="maximum-index-bytes"),
        pytest.param("max_sections", 1, id="minimum-sections"),
        pytest.param("max_sections", 16, id="maximum-sections"),
        pytest.param("minimum_savings_percent", 1, id="minimum-savings"),
        pytest.param("minimum_savings_percent", 90, id="maximum-savings"),
        pytest.param("max_fidelity_delta", 0, id="fidelity-bound"),
    ],
)
def test_engram_view_policy_rejects_out_of_range_bounds(
    tmp_path: Path, field: str, value: int
) -> None:
    config_path = tmp_path / "brain.yaml"
    _config(config_path, f"engram_view:\n  {field}: {value - 1 if value == 1 else value + 1}\n")

    with pytest.raises(ValueError, match=field):
        load_config(str(config_path))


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
        "  structured_codec_enabled: false\n"
        "  max_index_bytes: 65536\n"
        "  max_sections: 16\n"
        "  minimum_savings_percent: 18\n"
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
