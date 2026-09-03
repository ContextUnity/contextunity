"""Brain config environment contract regressions."""

from __future__ import annotations

from pathlib import Path
from uuid import UUID

import pytest
from contextunity.core.cell_source import (
    CellSourceCommand,
    CellSourceResult,
    CellSourceSubject,
    DeleteCellSourceCommand,
    KnowledgeSourceRef,
)
from contextunity.core.config.env import read_credential
from contextunity.core.parsing import json_dumps
from pydantic import ValidationError

from contextunity.brain.core.config import get_core_config, reset_core_config, set_core_config
from contextunity.brain.core.config.main import BrainConfig, SourceLifecycleConfig
from contextunity.brain.core.exceptions import BrainValidationError, SourceLifecycleStateError
from contextunity.brain.source_lifecycle import (
    OperatorGateSourcePurgePolicy,
    SourceLifecycleUseCase,
)
from contextunity.brain.storage.sqlite import SqliteBrainStore


def test_brain_postgres_dsn_is_canonical(monkeypatch: pytest.MonkeyPatch) -> None:
    """POSTGRES_DSN is canonical for brain database connection."""
    reset_core_config()
    monkeypatch.delenv("CREDENTIALS_DIRECTORY", raising=False)
    monkeypatch.setenv("POSTGRES_DSN", "postgres-specific")

    cfg = get_core_config()

    assert cfg.postgres.dsn == "postgres-specific"
    reset_core_config()


def test_brain_postgres_credential_directory_precedes_environment(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    """Alembic and runtime resolve the same systemd credential authority."""
    credential_dir = tmp_path / "credentials"
    credential_dir.mkdir()
    (credential_dir / "postgres_dsn").write_text("postgresql://credential-dsn\n", encoding="utf-8")
    monkeypatch.setenv("CREDENTIALS_DIRECTORY", str(credential_dir))
    monkeypatch.setenv("POSTGRES_DSN", "postgresql://environment-dsn")

    assert read_credential("postgres_dsn") == "postgresql://credential-dsn"


def test_brain_synapses_rollout_flag_defaults_off_and_env_enables(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    reset_core_config()
    assert get_core_config().synapses.enabled is False

    reset_core_config()
    monkeypatch.setenv("CU_BRAIN_SYNAPSES_ENABLED", "true")

    assert get_core_config().synapses.enabled is True
    reset_core_config()


def test_brain_onnx_memory_settings_resolve_from_env(monkeypatch: pytest.MonkeyPatch) -> None:
    reset_core_config()
    monkeypatch.setenv("CU_BRAIN_ONNX_INTRA_OP_THREADS", "4")
    monkeypatch.setenv("CU_BRAIN_ONNX_CPU_MEM_ARENA", "true")
    monkeypatch.setenv("CU_BRAIN_ONNX_MEM_PATTERN", "true")

    cfg = get_core_config()

    assert cfg.embeddings.onnx_intra_op_threads == 4
    assert cfg.embeddings.onnx_cpu_mem_arena is True
    assert cfg.embeddings.onnx_mem_pattern is True
    reset_core_config()


def test_search_cells_policy_defaults_on_and_resolves_env(monkeypatch: pytest.MonkeyPatch) -> None:
    reset_core_config()
    assert get_core_config().search_cells.enabled is True
    assert get_core_config().search_cells.max_descendant_depth == 8

    reset_core_config()
    monkeypatch.setenv("CU_BRAIN_SEARCH_CELLS_ENABLED", "false")
    monkeypatch.setenv("CU_BRAIN_SEARCH_CELLS_MAX_DESCENDANT_DEPTH", "4")
    cfg = get_core_config()
    assert cfg.search_cells.enabled is False
    assert cfg.search_cells.max_descendant_depth == 4
    reset_core_config()


def test_source_lifecycle_c0_defaults_and_environment_mapping(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    reset_core_config()
    defaults = get_core_config().source_lifecycle
    assert defaults.max_records == 10_000
    assert defaults.max_record_bytes == 1_000_000
    assert defaults.max_revision_bytes == 10_000_000
    assert defaults.purge_enabled is False
    assert defaults.max_dependency_rows == 50_000

    reset_core_config()
    monkeypatch.setenv("CU_BRAIN_SOURCE_LIFECYCLE_MAX_RECORDS", "2")
    monkeypatch.setenv("CU_BRAIN_SOURCE_LIFECYCLE_MAX_RECORD_BYTES", "32")
    monkeypatch.setenv("CU_BRAIN_SOURCE_LIFECYCLE_MAX_REVISION_BYTES", "48")
    monkeypatch.setenv("CU_BRAIN_SOURCE_PURGE_ENABLED", "true")
    monkeypatch.setenv("CU_BRAIN_SOURCE_PURGE_MAX_DEPENDENCY_ROWS", "10")
    configured = get_core_config().source_lifecycle
    assert configured == SourceLifecycleConfig(
        max_records=2,
        max_record_bytes=32,
        max_revision_bytes=48,
        purge_enabled=True,
        max_dependency_rows=10,
    )
    reset_core_config()


@pytest.mark.asyncio
async def test_source_lifecycle_c0_bound_rejects_before_storage_write() -> None:
    command = CellSourceCommand.model_validate_json(
        json_dumps(
            {
                "schema": "contextunity.cell-source-command/v1",
                "operation_id": "00000000-0000-0000-0000-000000000001",
                "subject": {"tenant_id": "tenant-a"},
                "expected_revision_id": None,
                "source": {
                    "source_family": "ingestion",
                    "ingestion_kind": "knowledge",
                    "source_key": "knowledge-a",
                },
                "visibility": "tenant",
                "normalization_profile": {"profile_id": "knowledge", "profile_version": "1.0.0"},
                "records": [
                    {
                        "record_key": "one",
                        "search_text": "first",
                        "presentation": {"kind": "knowledge"},
                    },
                    {
                        "record_key": "two",
                        "search_text": "second",
                        "presentation": {"kind": "knowledge"},
                    },
                ],
            }
        )
    )

    class Storage(SqliteBrainStore):
        async def get_cell_source_replay(
            self,
            *,
            tenant_id: str,
            user_id: str | None,
            operation_id: str,
            command_hash: str,
            producer_source_type: str,
        ) -> CellSourceResult | None:
            del tenant_id, user_id, operation_id, command_hash, producer_source_type
            return None

        async def apply_cell_source_command(
            self,
            *,
            command: CellSourceCommand,
            producer_source_type: str,
            graph_enrichment_retry_limit: int | None = None,
        ) -> CellSourceResult:
            del command, producer_source_type, graph_enrichment_retry_limit
            raise AssertionError("C0 rejection must occur before storage")

    set_core_config(BrainConfig(source_lifecycle=SourceLifecycleConfig(max_records=1)))
    try:
        with pytest.raises(BrainValidationError, match="configured record limit"):
            await SourceLifecycleUseCase(Storage(":memory:")).ingest(
                command=command,
                producer_source_type="manual",
            )
    finally:
        reset_core_config()


@pytest.mark.asyncio
async def test_source_lifecycle_c0_bounds_include_persisted_presentation() -> None:
    command = CellSourceCommand.model_validate_json(
        json_dumps(
            {
                "schema": "contextunity.cell-source-command/v1",
                "operation_id": "00000000-0000-0000-0000-000000000002",
                "subject": {"tenant_id": "tenant-a"},
                "expected_revision_id": None,
                "source": {
                    "source_family": "ingestion",
                    "ingestion_kind": "knowledge",
                    "source_key": "knowledge-presentation",
                },
                "visibility": "tenant",
                "normalization_profile": {"profile_id": "knowledge", "profile_version": "1.0.0"},
                "records": [
                    {
                        "record_key": "one",
                        "search_text": "x",
                        "presentation": {"kind": "knowledge", "filename": "p" * 128},
                    }
                ],
            }
        )
    )

    class Storage(SqliteBrainStore):
        async def get_cell_source_replay(
            self,
            *,
            tenant_id: str,
            user_id: str | None,
            operation_id: str,
            command_hash: str,
            producer_source_type: str,
        ) -> CellSourceResult | None:
            del tenant_id, user_id, operation_id, command_hash, producer_source_type
            return None

        async def apply_cell_source_command(
            self,
            *,
            command: CellSourceCommand,
            producer_source_type: str,
            graph_enrichment_retry_limit: int | None = None,
        ) -> CellSourceResult:
            del command, producer_source_type, graph_enrichment_retry_limit
            raise AssertionError("C0 rejection must occur before storage")

    set_core_config(BrainConfig(source_lifecycle=SourceLifecycleConfig(max_record_bytes=64)))
    try:
        with pytest.raises(BrainValidationError, match="configured UTF-8 byte budget"):
            await SourceLifecycleUseCase(Storage(":memory:")).ingest(
                command=command,
                producer_source_type="manual",
            )
    finally:
        reset_core_config()


@pytest.mark.asyncio
async def test_source_lifecycle_exact_replay_survives_c0_limit_narrowing() -> None:
    command = CellSourceCommand.model_validate_json(
        json_dumps(
            {
                "schema": "contextunity.cell-source-command/v1",
                "operation_id": "00000000-0000-0000-0000-000000000003",
                "subject": {"tenant_id": "tenant-a"},
                "expected_revision_id": None,
                "source": {
                    "source_family": "ingestion",
                    "ingestion_kind": "knowledge",
                    "source_key": "replay-after-limit-change",
                },
                "visibility": "tenant",
                "normalization_profile": {"profile_id": "knowledge", "profile_version": "1.0.0"},
                "records": [
                    {
                        "record_key": "one",
                        "search_text": "first",
                        "presentation": {"kind": "knowledge"},
                    },
                    {
                        "record_key": "two",
                        "search_text": "second",
                        "presentation": {"kind": "knowledge"},
                    },
                ],
            }
        )
    )
    receipt = CellSourceResult(
        outcome="created",
        source_id=UUID("11111111-1111-4111-8111-111111111111"),
        revision_id=UUID("22222222-2222-4222-8222-222222222222"),
        previous_revision_id=None,
        state="active",
        record_count=2,
        replayed=True,
    )

    class Storage(SqliteBrainStore):
        async def get_cell_source_replay(
            self,
            *,
            tenant_id: str,
            user_id: str | None,
            operation_id: str,
            command_hash: str,
            producer_source_type: str,
        ) -> CellSourceResult | None:
            del tenant_id, user_id, operation_id, command_hash, producer_source_type
            return receipt

        async def apply_cell_source_command(
            self,
            *,
            command: CellSourceCommand,
            producer_source_type: str,
            graph_enrichment_retry_limit: int | None = None,
        ) -> CellSourceResult:
            del command, producer_source_type, graph_enrichment_retry_limit
            raise AssertionError("exact replay must return before C0 bound checks and writes")

    set_core_config(BrainConfig(source_lifecycle=SourceLifecycleConfig(max_records=1)))
    try:
        assert (
            await SourceLifecycleUseCase(Storage(":memory:")).ingest(
                command=command,
                producer_source_type="manual",
            )
            == receipt
        )
    finally:
        reset_core_config()


@pytest.mark.asyncio
async def test_source_purge_requires_c0_gate_and_explicit_allow_decision() -> None:
    command = DeleteCellSourceCommand(
        operation_id=UUID("00000000-0000-0000-0000-000000000004"),
        subject=CellSourceSubject(tenant_id="tenant-a"),
        source=KnowledgeSourceRef(source_key="purge-source"),
        scope_path=None,
        expected_revision_id=UUID("11111111-1111-4111-8111-111111111111"),
        purge=True,
    )
    receipt = CellSourceResult(
        outcome="purged",
        source_id=UUID("22222222-2222-4222-8222-222222222222"),
        revision_id=UUID("33333333-3333-4333-8333-333333333333"),
        previous_revision_id=command.expected_revision_id,
        state="purged",
        record_count=0,
    )

    class Storage(SqliteBrainStore):
        def __init__(self, db_path: str) -> None:
            super().__init__(db_path)
            self.purge_calls: list[dict[str, object]] = []

        async def get_cell_source_replay(
            self,
            *,
            tenant_id: str,
            user_id: str | None,
            operation_id: str,
            command_hash: str,
            producer_source_type: str,
        ) -> CellSourceResult | None:
            del tenant_id, user_id, operation_id, command_hash, producer_source_type
            return None

        async def purge_cell_source(
            self,
            *,
            command: DeleteCellSourceCommand,
            producer_source_type: str,
            max_dependency_rows: int,
        ) -> CellSourceResult:
            self.purge_calls.append(
                {
                    "command": command,
                    "producer_source_type": producer_source_type,
                    "max_dependency_rows": max_dependency_rows,
                }
            )
            return receipt

    storage = Storage(":memory:")
    set_core_config(BrainConfig(source_lifecycle=SourceLifecycleConfig(purge_enabled=False)))
    try:
        with pytest.raises(SourceLifecycleStateError, match="disabled"):
            await SourceLifecycleUseCase(
                storage,
                purge_policy=OperatorGateSourcePurgePolicy(enabled=True),
            ).delete(
                command=command,
                producer_source_type="manual",
            )
    finally:
        reset_core_config()

    set_core_config(
        BrainConfig(
            source_lifecycle=SourceLifecycleConfig(purge_enabled=True, max_dependency_rows=9)
        )
    )
    try:
        with pytest.raises(SourceLifecycleStateError, match="did not allow"):
            await SourceLifecycleUseCase(storage).delete(
                command=command,
                producer_source_type="manual",
            )
        assert (
            await SourceLifecycleUseCase(
                storage,
                purge_policy=OperatorGateSourcePurgePolicy(enabled=True),
            ).delete(
                command=command,
                producer_source_type="manual",
            )
            == receipt
        )
    finally:
        reset_core_config()

    assert storage.purge_calls == [
        {
            "command": command,
            "producer_source_type": "manual",
            "max_dependency_rows": 9,
        }
    ]


def test_brain_config_rejects_unknown_security_field() -> None:
    with pytest.raises(ValidationError, match="tls_require_client_authx"):
        BrainConfig.model_validate({"tls_require_client_authx": False})
