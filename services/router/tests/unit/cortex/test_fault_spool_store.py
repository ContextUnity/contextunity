"""Router-local FaultSpool storage contract and replay lifecycle."""

from __future__ import annotations

import os
import sqlite3
import stat
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Protocol, TypedDict, Unpack
from uuid import UUID, uuid4

import pytest
from contextunity.core.exceptions import SecurityError
from contextunity.core.sdk.clients.router.fault_spool_models import (
    FaultSpoolAcknowledgement,
    FaultSpoolPolicyDisposition,
)
from contextunity.core.udb import FaultOccurrence, RecoveryEvidence, UdbComparisonKey

from contextunity.router.core.config.fault_spool import FaultSpoolConfig
from contextunity.router.cortex.fault_spool_store import (
    FaultSpool,
    FaultSpoolCapacityError,
    FaultSpoolIdempotencyConflict,
    FaultSpoolLeaseError,
    FaultSpoolOccurrenceDelivery,
    FaultSpoolRecoveryDelivery,
)


class FaultSpoolOverrides(TypedDict, total=False):
    legacy_import_max_bytes: int
    max_attempts: int
    max_database_bytes: int
    max_record_bytes: int
    max_records: int
    terminal_retention_seconds: int


class OccurrenceFactory(Protocol):
    def __call__(self, occurrence_id: UUID | None = None) -> FaultOccurrence: ...


class SpoolFactory(Protocol):
    def __call__(self, **overrides: Unpack[FaultSpoolOverrides]) -> FaultSpool: ...


@pytest.fixture
def occurrence_factory() -> OccurrenceFactory:
    comparison_key = UdbComparisonKey(
        tenant_id="acme",
        operation_kind="brain_search",
        subject_ref="brain:search",
        capability_class="brain:search",
    )

    def build(occurrence_id: UUID | None = None) -> FaultOccurrence:
        identity = occurrence_id or uuid4()
        return FaultOccurrence(
            occurrence_id=identity,
            tenant_id="acme",
            producer_id="router:brain-search",
            idempotency_key=str(identity),
            fingerprint_version="contextunity.udb-fingerprint/v1",
            fingerprint="a" * 64,
            fault_class="upstream_fault",
            operation_kind="brain_search",
            fault_code="brain.search.unavailable",
            comparison_key=comparison_key,
        )

    return build


@pytest.fixture
def spool_factory(tmp_path: Path) -> SpoolFactory:
    def build(**overrides: Unpack[FaultSpoolOverrides]) -> FaultSpool:
        return FaultSpool(
            FaultSpoolConfig(
                root=tmp_path / "fault-spool",
                writer_lease_seconds=30,
                retry_backoff_seconds=0,
                **overrides,
            )
        )

    return build


def test_fault_spool_derives_a_delivery_timeout_from_the_owner_lease(tmp_path: Path) -> None:
    """The Router C0 default is resolved, not a nullable dead setting."""
    config = FaultSpoolConfig(root=tmp_path / "fault-spool", writer_lease_seconds=10)

    assert config.delivery_timeout_seconds == 5


def test_fault_spool_rejects_parent_traversal_in_c0_root() -> None:
    with pytest.raises(ValueError, match="parent traversal"):
        FaultSpoolConfig(root=Path(".contextunity/fault-spool/../escaped"))


def test_fault_spool_rejects_a_root_reached_through_a_symbolic_link(tmp_path: Path) -> None:
    target = tmp_path / "target"
    target.mkdir()
    link = tmp_path / "spool-link"
    link.symlink_to(target, target_is_directory=True)

    with pytest.raises(SecurityError, match="only real directories"):
        FaultSpool(FaultSpoolConfig(root=link / "fault-spool"))


@pytest.mark.parametrize(
    "unsafe_name",
    ["fault-spool.sqlite3", "fault-spool.sqlite3-wal", "fault-spool.sqlite3-shm"],
)
def test_fault_spool_rejects_symbolic_link_database_seams(tmp_path: Path, unsafe_name: str) -> None:
    root = tmp_path / "fault-spool"
    root.mkdir(mode=0o700)
    target = tmp_path / "target"
    target.write_text("not a database", encoding="utf-8")
    (root / unsafe_name).symlink_to(target)

    with pytest.raises(SecurityError, match="regular non-symlink"):
        FaultSpool(FaultSpoolConfig(root=root))


def test_fault_spool_rejects_nonregular_or_permissive_database_file(tmp_path: Path) -> None:
    root = tmp_path / "fault-spool"
    root.mkdir(mode=0o700)
    (root / "fault-spool.sqlite3").mkdir()

    with pytest.raises(SecurityError, match="regular non-symlink"):
        FaultSpool(FaultSpoolConfig(root=root))


def test_fault_spool_database_files_are_owner_only(
    tmp_path: Path, spool_factory: SpoolFactory, occurrence_factory: OccurrenceFactory
) -> None:
    spool = spool_factory()
    spool.append(FaultSpoolOccurrenceDelivery(occurrence=occurrence_factory()))
    database = tmp_path / "fault-spool" / "fault-spool.sqlite3"

    assert stat.S_IMODE(database.stat().st_mode) == 0o600
    assert stat.S_IMODE(database.parent.stat().st_mode) == 0o700


def test_append_deduplicates_one_closed_occurrence_and_never_stores_raw_content(
    tmp_path: Path, spool_factory: SpoolFactory, occurrence_factory: OccurrenceFactory
) -> None:
    spool = spool_factory()
    occurrence = occurrence_factory()
    delivery = FaultSpoolOccurrenceDelivery(occurrence=occurrence)

    first = spool.append(delivery)
    second = spool.append(delivery)

    assert second.record_id == first.record_id
    assert spool.status().pending_count == 1
    stored = spool.inspect(limit=10)
    assert stored == [first]
    assert stored[0].delivery == delivery
    assert "raw_exception" not in str(stored[0])
    assert (tmp_path / "fault-spool" / "fault-spool.sqlite3").exists()


def test_conflicting_delivery_for_one_idempotency_key_is_rejected(
    spool_factory: SpoolFactory, occurrence_factory: OccurrenceFactory
) -> None:
    spool = spool_factory()
    occurrence = occurrence_factory(UUID("00000000-0000-0000-0000-000000000001"))
    spool.append(FaultSpoolOccurrenceDelivery(occurrence=occurrence))

    conflicting = occurrence.model_copy(update={"fault_code": "brain.search.timeout"})
    with pytest.raises(FaultSpoolIdempotencyConflict, match="idempotency"):
        spool.append(FaultSpoolOccurrenceDelivery(occurrence=conflicting))


def test_recovery_delivery_binds_tenant_to_comparison_key_and_exposure_identity(
    spool_factory: SpoolFactory, occurrence_factory: OccurrenceFactory
) -> None:
    spool = spool_factory()
    occurrence = occurrence_factory()
    recovery = RecoveryEvidence(
        recovery_id=uuid4(),
        case_id=uuid4(),
        policy_version="contextunity.error-evidence/v1",
        comparison_key=occurrence.comparison_key,
        expected_case_revision=1,
        exposure_id="retry:1",
        kind="comparable_success",
        verified_at=datetime.now(UTC),
    )

    record = spool.append(
        FaultSpoolRecoveryDelivery(
            tenant_id=occurrence.tenant_id,
            producer_id=occurrence.producer_id,
            evidence=recovery,
        )
    )

    assert record.delivery.kind == "recovery"
    assert record.idempotency_key == recovery.exposure_id
    with pytest.raises(ValueError, match="tenant_id"):
        FaultSpoolRecoveryDelivery(
            tenant_id="other-tenant",
            producer_id=occurrence.producer_id,
            evidence=recovery,
        )


def test_claim_acknowledgement_and_expired_claim_recovery_are_transactional(
    spool_factory: SpoolFactory, occurrence_factory: OccurrenceFactory
) -> None:
    spool = spool_factory()
    now = datetime(2026, 7, 17, tzinfo=UTC)
    first = spool.append(FaultSpoolOccurrenceDelivery(occurrence=occurrence_factory()), now=now)

    assert spool.acquire_replay_lease("router-a", now=now)
    assert not spool.acquire_replay_lease("router-b", now=now)
    [claim] = spool.claim_batch("router-a", limit=10, now=now)
    assert claim.record.record_id == first.record_id
    assert claim.record.attempt_count == 1

    later = now + timedelta(seconds=31)
    assert spool.acquire_replay_lease("router-b", now=later)
    [reclaimed] = spool.claim_batch("router-b", limit=10, now=later)
    assert reclaimed.record.record_id == first.record_id
    assert reclaimed.record.attempt_count == 2

    acknowledged = spool.acknowledge(
        reclaimed,
        FaultSpoolAcknowledgement(
            case_id=uuid4(),
            case_revision=3,
            acknowledged_at=later,
        ),
        now=later,
    )
    assert acknowledged.state == "replayed"
    assert spool.status(now=later).replayed_count == 1


def test_new_fault_spool_instance_reclaims_an_abandoned_pre_acknowledgement_claim(
    tmp_path: Path, occurrence_factory: OccurrenceFactory
) -> None:
    config = FaultSpoolConfig(
        root=tmp_path / "fault-spool",
        retry_backoff_seconds=0,
        writer_lease_seconds=30,
    )
    now = datetime(2026, 7, 17, tzinfo=UTC)
    first = FaultSpool(config)
    record = first.append(FaultSpoolOccurrenceDelivery(occurrence=occurrence_factory()), now=now)
    assert first.acquire_replay_lease("router-a", now=now)
    [claim] = first.claim_batch("router-a", limit=1, now=now)

    restarted = FaultSpool(config)
    later = now + timedelta(seconds=31)
    assert restarted.acquire_replay_lease("router-b", now=later)
    [reclaimed] = restarted.claim_batch("router-b", limit=1, now=later)

    assert claim.record.record_id == record.record_id
    assert reclaimed.record.record_id == record.record_id
    assert reclaimed.record.attempt_count == 2


def test_retriable_failures_stay_pending_then_become_poison_at_ceiling(
    spool_factory: SpoolFactory, occurrence_factory: OccurrenceFactory
) -> None:
    spool = spool_factory(max_attempts=2)
    now = datetime(2026, 7, 17, tzinfo=UTC)
    spool.append(FaultSpoolOccurrenceDelivery(occurrence=occurrence_factory()), now=now)
    assert spool.acquire_replay_lease("router-a", now=now)

    [first] = spool.claim_batch("router-a", limit=1, now=now)
    pending = spool.fail_retriable(first, error_code="brain.unavailable", now=now)
    assert pending.state == "pending"
    assert pending.last_error_code == "brain.unavailable"

    [second] = spool.claim_batch("router-a", limit=1, now=now)
    poison = spool.fail_retriable(second, error_code="brain.unavailable", now=now)
    assert poison.state == "poison"
    assert poison.attempt_count == 2


def test_capacity_is_fail_closed_before_writing_record(
    spool_factory: SpoolFactory, occurrence_factory: OccurrenceFactory
) -> None:
    spool = spool_factory(max_records=1)
    spool.append(FaultSpoolOccurrenceDelivery(occurrence=occurrence_factory()))

    with pytest.raises(FaultSpoolCapacityError, match="capacity"):
        spool.append(FaultSpoolOccurrenceDelivery(occurrence=occurrence_factory()))

    assert spool.status().pending_count == 1


def test_database_byte_budget_is_never_exceeded_by_an_accepted_append(
    tmp_path: Path, spool_factory: SpoolFactory, occurrence_factory: OccurrenceFactory
) -> None:
    budget = 256 * 1024
    spool = spool_factory(
        max_database_bytes=budget,
        max_record_bytes=32 * 1024,
        max_records=10_000,
    )
    accepted = 0
    for _ in range(1_000):
        try:
            spool.append(FaultSpoolOccurrenceDelivery(occurrence=occurrence_factory()))
        except FaultSpoolCapacityError:
            break
        accepted += 1
        assert (tmp_path / "fault-spool" / "fault-spool.sqlite3").stat().st_size <= budget

    assert accepted > 0
    assert accepted < 1_000
    assert (tmp_path / "fault-spool" / "fault-spool.sqlite3").stat().st_size <= budget


def test_exact_duplicate_is_returned_even_when_record_capacity_is_full(
    tmp_path: Path, occurrence_factory: OccurrenceFactory
) -> None:
    occurrence = occurrence_factory()
    occurrence_spool = FaultSpool(
        FaultSpoolConfig(
            root=tmp_path / "occurrence" / "fault-spool",
            writer_lease_seconds=30,
            retry_backoff_seconds=0,
            max_records=1,
        )
    )
    first_occurrence = occurrence_spool.append(FaultSpoolOccurrenceDelivery(occurrence=occurrence))
    assert (
        occurrence_spool.append(FaultSpoolOccurrenceDelivery(occurrence=occurrence))
        == first_occurrence
    )

    recovery = RecoveryEvidence(
        recovery_id=uuid4(),
        case_id=uuid4(),
        policy_version="contextunity.error-evidence/v1",
        comparison_key=occurrence.comparison_key,
        expected_case_revision=1,
        exposure_id="recovery:capacity",
        kind="comparable_success",
        verified_at=datetime.now(UTC),
    )
    delivery = FaultSpoolRecoveryDelivery(
        tenant_id="acme",
        producer_id="router:brain-search",
        evidence=recovery,
    )
    recovery_spool = FaultSpool(
        FaultSpoolConfig(
            root=tmp_path / "recovery" / "fault-spool",
            writer_lease_seconds=30,
            retry_backoff_seconds=0,
            max_records=1,
        )
    )
    first_recovery = recovery_spool.append(delivery)
    assert recovery_spool.append(delivery) == first_recovery


def test_concurrent_bounded_inspection_does_not_mutate_or_block_pending_delivery(
    spool_factory: SpoolFactory, occurrence_factory: OccurrenceFactory
) -> None:
    spool = spool_factory()
    record = spool.append(FaultSpoolOccurrenceDelivery(occurrence=occurrence_factory()))

    def _read_projection() -> tuple[int, UUID]:
        return spool.status().pending_count, spool.inspect(limit=1)[0].record_id

    with ThreadPoolExecutor(max_workers=8) as executor:
        projections = [
            future.result() for future in (executor.submit(_read_projection) for _ in range(32))
        ]

    assert projections == [(1, record.record_id)] * 32


def test_authorized_terminal_purge_respects_c0_retention_without_touching_pending(
    tmp_path: Path, spool_factory: SpoolFactory, occurrence_factory: OccurrenceFactory
) -> None:
    spool = spool_factory(terminal_retention_seconds=60)
    now = datetime(2026, 7, 17, tzinfo=UTC)
    record = spool.append(FaultSpoolOccurrenceDelivery(occurrence=occurrence_factory()), now=now)
    assert spool.acquire_replay_lease("router-a", now=now)
    [claim] = spool.claim_batch("router-a", limit=1, now=now)
    spool.acknowledge(
        claim,
        FaultSpoolAcknowledgement(
            case_id=uuid4(),
            case_revision=1,
            acknowledged_at=now,
        ),
        now=now,
    )
    spool.append(FaultSpoolOccurrenceDelivery(occurrence=occurrence_factory()), now=now)

    purged = spool.purge_terminal(
        actor_id="operator:alice",
        now=now + timedelta(seconds=61),
    )

    assert purged.actor_id == "operator:alice"
    assert purged.purged_count == 1
    with sqlite3.connect(tmp_path / "fault-spool" / "fault-spool.sqlite3") as connection:
        action = connection.execute(
            "SELECT actor_id, purged_count, retention_seconds FROM fault_spool_retention_actions"
        ).fetchone()
    assert action == ("operator:alice", 1, 60)
    remaining = spool.inspect(limit=10)
    assert all(item.record_id != record.record_id for item in remaining)
    assert len(remaining) == 1
    assert remaining[0].state == "pending"


def test_legacy_router_udb_import_is_idempotent_and_quarantines_unsafe_rows(
    tmp_path: Path, spool_factory: SpoolFactory, occurrence_factory: OccurrenceFactory
) -> None:
    spool = spool_factory()
    occurrence = occurrence_factory()
    source = tmp_path / "router-udb.jsonl"
    valid = (
        '{"event_type":"udb.delivery_failed","tenant_id":"acme","metadata":{"occurrence":'
        + occurrence.model_dump_json()
        + "}}"
    )
    unsafe = (
        '{"event_type":"udb.delivery_failed","tenant_id":"acme","metadata":'
        '{"occurrence":{"raw_exception":"password=secret"}}}'
    )
    source.write_text(f"{valid}\n{unsafe}\n", encoding="utf-8")

    first = spool.import_legacy_router_udb_jsonl(source)
    second = spool.import_legacy_router_udb_jsonl(source)

    assert first.imported_count == 1
    assert first.quarantined_count == 1
    assert second.imported_count == 0
    assert second.duplicate_count == 1
    assert second.quarantined_count == 0
    records = spool.inspect(limit=10)
    assert len(records) == 1
    assert records[0].delivery == FaultSpoolOccurrenceDelivery(occurrence=occurrence)
    assert "password=secret" not in str(records)
    with sqlite3.connect(tmp_path / "fault-spool" / "fault-spool.sqlite3") as connection:
        quarantine = connection.execute(
            "SELECT line_digest, reason_code FROM fault_spool_legacy_quarantine"
        ).fetchone()
    assert quarantine is not None
    assert len(quarantine[0]) == 64
    assert quarantine[1] == "legacy.invalid_delivery"
    assert "password=secret" not in str(quarantine)


def test_legacy_import_rechecks_same_inode_size_after_safe_open(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    spool_factory: SpoolFactory,
) -> None:
    spool = spool_factory(legacy_import_max_bytes=64 * 1024)
    source = tmp_path / "router-udb.jsonl"
    source.write_bytes(b"{}\n")
    original_open = os.open

    def _grow_before_open(path: str | Path, flags: int) -> int:
        source.write_bytes(source.read_bytes() + (b"x" * (64 * 1024)))
        return original_open(path, flags)

    monkeypatch.setattr("contextunity.router.cortex.fault_spool_store.os.open", _grow_before_open)

    with pytest.raises(FaultSpoolCapacityError, match="import budget"):
        spool.import_legacy_router_udb_jsonl(source)


def test_legacy_quarantine_marker_budget_fails_closed(
    spool_factory: SpoolFactory, tmp_path: Path
) -> None:
    spool = spool_factory(max_records=1)
    source = tmp_path / "router-udb.jsonl"
    source.write_text("{}\n[]\n", encoding="utf-8")

    with pytest.raises(FaultSpoolCapacityError, match="legacy metadata capacity"):
        spool.import_legacy_router_udb_jsonl(source)

    assert spool.inspect(limit=10) == []


def test_legacy_import_rejects_source_reached_through_symbolic_link_parent(
    spool_factory: SpoolFactory, tmp_path: Path
) -> None:
    spool = spool_factory()
    actual_directory = tmp_path / "actual"
    actual_directory.mkdir()
    (actual_directory / "legacy.jsonl").write_text("{}\n", encoding="utf-8")
    linked_directory = tmp_path / "linked"
    linked_directory.symlink_to(actual_directory, target_is_directory=True)

    with pytest.raises(SecurityError, match="only real directories"):
        spool.import_legacy_router_udb_jsonl(linked_directory / "legacy.jsonl")


def test_legacy_import_rejects_group_or_world_writable_source(
    spool_factory: SpoolFactory, tmp_path: Path
) -> None:
    spool = spool_factory()
    source = tmp_path / "writable.jsonl"
    source.write_text("{}\n", encoding="utf-8")
    source.chmod(0o666)

    with pytest.raises(SecurityError, match="group or world writable"):
        spool.import_legacy_router_udb_jsonl(source)


def test_legacy_import_rejects_symbolic_link_source(
    spool_factory: SpoolFactory, tmp_path: Path
) -> None:
    spool = spool_factory()
    actual = tmp_path / "actual.jsonl"
    actual.write_text("{}\n", encoding="utf-8")
    link = tmp_path / "link.jsonl"
    link.symlink_to(actual)

    with pytest.raises(SecurityError, match="regular file"):
        spool.import_legacy_router_udb_jsonl(link)


def test_operator_disposition_cannot_race_an_active_replay_claim(
    spool_factory: SpoolFactory, occurrence_factory: OccurrenceFactory
) -> None:
    spool = spool_factory()
    now = datetime(2026, 7, 17, tzinfo=UTC)
    record = spool.append(FaultSpoolOccurrenceDelivery(occurrence=occurrence_factory()), now=now)
    assert spool.acquire_replay_lease("router-a", now=now)
    [claim] = spool.claim_batch("router-a", limit=1, now=now)
    disposition = FaultSpoolPolicyDisposition(
        disposition_id="operator:discard:1",
        actor_id="operator:alice",
        reason_code="operator.not_replayable",
        disposed_at=now,
    )

    with pytest.raises(FaultSpoolLeaseError, match="active"):
        spool.discard_by_policy(record.record_id, disposition, now=now)

    assert claim.record.record_id == record.record_id


pytestmark = pytest.mark.ordinary
