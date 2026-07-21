"""Router-local SQLite/WAL delivery outbox for typed UDB fault evidence.

The spool is deliberately not a UDB case store or generic event queue.  It
persists only the closed occurrence/recovery contracts when a direct UDB SDK
call has no durable acknowledgement.  A service instance owns its local file;
other services neither mount nor replay it.
"""

from __future__ import annotations

import os
import sqlite3
import stat
from collections.abc import Collection, Iterator
from datetime import UTC, datetime, timedelta
from hashlib import sha256
from pathlib import Path
from typing import Annotated, Literal, TypeAlias
from uuid import UUID, uuid4

from contextunity.core.exceptions import ConfigurationError, SecurityError, StorageError
from contextunity.core.parsing import json_loads
from contextunity.core.sdk.clients.router.fault_spool_models import (
    FaultSpoolAcknowledgement,
    FaultSpoolOperatorRecord,
    FaultSpoolPolicyDisposition,
    FaultSpoolState,
    FaultSpoolStatus,
    FaultSpoolTerminalPurgeResult,
)
from contextunity.core.types import is_json_dict
from contextunity.core.udb import FaultOccurrence, RecoveryEvidence
from pydantic import BaseModel, ConfigDict, Field, TypeAdapter, model_validator

from contextunity.router.core.config.fault_spool import FaultSpoolConfig


class FaultSpoolOccurrenceDelivery(BaseModel):
    """Closed command that retries one immutable UDB fault occurrence."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    version: Literal["contextunity.fault-spool/v1"] = "contextunity.fault-spool/v1"
    kind: Literal["occurrence"] = "occurrence"
    occurrence: FaultOccurrence

    @property
    def tenant_id(self) -> str:
        """Return the tenant bound by the immutable occurrence contract."""
        return self.occurrence.tenant_id

    @property
    def producer_id(self) -> str:
        """Return the original UDB producer identity."""
        return self.occurrence.producer_id

    @property
    def idempotency_key(self) -> str:
        """Return the exact UDB occurrence idempotency key."""
        return self.occurrence.idempotency_key


class FaultSpoolRecoveryDelivery(BaseModel):
    """Closed command that retries positive evidence without inventing a fault."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    version: Literal["contextunity.fault-spool/v1"] = "contextunity.fault-spool/v1"
    kind: Literal["recovery"] = "recovery"
    tenant_id: str = Field(min_length=1, max_length=128)
    producer_id: str = Field(
        min_length=1,
        max_length=128,
        pattern=r"^[a-z][a-z0-9:_-]*(?:[.][a-z0-9:_-]+)*$",
    )
    evidence: RecoveryEvidence

    @model_validator(mode="after")
    def _bind_evidence_tenant(self) -> "FaultSpoolRecoveryDelivery":
        """Prevent payload tenancy from widening the recovery replay scope."""
        if self.evidence.comparison_key.tenant_id != self.tenant_id:
            raise ValueError("recovery tenant_id must equal evidence comparison_key tenant_id")
        return self

    @property
    def idempotency_key(self) -> str:
        """Use the policy-defined comparable exposure identity for replay."""
        return self.evidence.exposure_id


FaultSpoolDelivery: TypeAlias = Annotated[
    FaultSpoolOccurrenceDelivery | FaultSpoolRecoveryDelivery,
    Field(discriminator="kind"),
]
_DELIVERY_ADAPTER: TypeAdapter[FaultSpoolOccurrenceDelivery | FaultSpoolRecoveryDelivery] = (
    TypeAdapter(FaultSpoolOccurrenceDelivery | FaultSpoolRecoveryDelivery)
)


class FaultSpoolRecord(BaseModel):
    """One immutable delivery plus mutable bounded replay state."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    record_id: UUID
    tenant_id: str = Field(min_length=1, max_length=128)
    producer_id: str = Field(min_length=1, max_length=128)
    idempotency_key: str = Field(min_length=1, max_length=256)
    delivery: FaultSpoolDelivery
    state: FaultSpoolState
    attempt_count: int = Field(ge=0)
    last_attempt_at: datetime | None = None
    next_attempt_at: datetime
    last_error_code: str | None = Field(default=None, max_length=128)
    acknowledgement: FaultSpoolAcknowledgement | None = None
    policy_disposition: FaultSpoolPolicyDisposition | None = None
    created_at: datetime
    updated_at: datetime


class FaultSpoolClaim(BaseModel):
    """Internal retry claim; the token binds a result to its pre-I/O attempt."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    record: FaultSpoolRecord
    attempt_token: UUID


class FaultSpoolLegacyImportResult(BaseModel):
    """Bounded, content-free result of importing one approved Router UDB JSONL file."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    imported_count: int = Field(ge=0)
    duplicate_count: int = Field(ge=0)
    quarantined_count: int = Field(ge=0)


class FaultSpoolCapacityError(StorageError):
    """Raised before an append would exceed the configured bounded local capacity."""

    code = "FAULT_SPOOL_CAPACITY"


class FaultSpoolIdempotencyConflict(StorageError):
    """Raised when one UDB idempotency identity carries different immutable data."""

    code = "FAULT_SPOOL_IDEMPOTENCY_CONFLICT"


class FaultSpoolLeaseError(StorageError):
    """Raised when a caller attempts a replay transition without its active lease."""

    code = "FAULT_SPOOL_LEASE"


class FaultSpool:
    """Transactional, service-local SQLite/WAL outbox for typed UDB delivery.

    ``append`` is intentionally lease-free so a failure producer can preserve a
    record while the local replay runner owns transitions. All operations open a
    short transaction; SDK network I/O happens after ``claim_batch`` returns.
    """

    _DATABASE_NAME = "fault-spool.sqlite3"
    _REPLAY_LEASE = "replay"

    def __init__(self, config: FaultSpoolConfig) -> None:
        self._config = config
        self._root = self._prepare_root(config.root)
        self._database_path = self._root / self._DATABASE_NAME
        self._ensure_database_files_are_safe()
        self._initialize()

    def append(
        self, delivery: FaultSpoolDelivery, *, now: datetime | None = None
    ) -> FaultSpoolRecord:
        """Atomically insert a safe closed delivery or return its exact duplicate."""
        current = _utc_now(now)
        serialized = delivery.model_dump_json()
        serialized_size = len(serialized.encode("utf-8"))
        if serialized_size > self._config.max_record_bytes:
            raise FaultSpoolCapacityError("fault spool record exceeds configured record budget")
        with self._connect() as connection:
            self._begin_immediate(connection)
            try:
                existing = connection.execute(
                    """
                    SELECT * FROM fault_spool_records
                    WHERE tenant_id = ? AND producer_id = ? AND idempotency_key = ?
                    """,
                    (delivery.tenant_id, delivery.producer_id, delivery.idempotency_key),
                ).fetchone()
                if existing is not None:
                    existing_record = self._record_from_row(existing)
                    if existing_record.delivery != delivery:
                        raise FaultSpoolIdempotencyConflict(
                            "fault spool idempotency key has different immutable delivery"
                        )
                    connection.commit()
                    return existing_record
                self._assert_capacity(connection, serialized_size)
                record_id = uuid4()
                timestamp = _timestamp(current)
                connection.execute(
                    """
                    INSERT INTO fault_spool_records (
                        record_id, tenant_id, producer_id, idempotency_key, delivery_kind,
                        delivery_json, state, attempt_count, last_attempt_at,
                        next_attempt_at, last_error_code, acknowledgement_json,
                        policy_disposition_json, claim_token, claim_holder,
                        claim_expires_at, created_at, updated_at
                    ) VALUES (?, ?, ?, ?, ?, ?, 'pending', 0, NULL, ?, NULL, NULL, NULL,
                              NULL, NULL, NULL, ?, ?)
                    """,
                    (
                        str(record_id),
                        delivery.tenant_id,
                        delivery.producer_id,
                        delivery.idempotency_key,
                        delivery.kind,
                        serialized,
                        timestamp,
                        timestamp,
                        timestamp,
                    ),
                )
                self._assert_database_capacity()
                row = self._select_record(connection, record_id)
                connection.commit()
                return self._record_from_row(row)
            except sqlite3.OperationalError as exc:
                connection.rollback()
                if "full" in str(exc).lower():
                    raise FaultSpoolCapacityError("fault spool capacity is exhausted") from exc
                raise
            except BaseException:
                connection.rollback()
                raise

    def acquire_replay_lease(self, holder_id: str, *, now: datetime | None = None) -> bool:
        """Acquire or renew the only active local replay/disposition lease."""
        _validate_holder_id(holder_id)
        current = _utc_now(now)
        expires_at = current + timedelta(seconds=self._config.writer_lease_seconds)
        with self._connect() as connection:
            self._begin_immediate(connection)
            try:
                row = connection.execute(
                    "SELECT holder_id, expires_at FROM fault_spool_leases WHERE lease_name = ?",
                    (self._REPLAY_LEASE,),
                ).fetchone()
                if (
                    row is not None
                    and str(row["holder_id"]) != holder_id
                    and _float_from_row(row["expires_at"]) > _timestamp(current)
                ):
                    connection.commit()
                    return False
                connection.execute(
                    """
                    INSERT INTO fault_spool_leases (lease_name, holder_id, expires_at)
                    VALUES (?, ?, ?)
                    ON CONFLICT(lease_name) DO UPDATE SET
                        holder_id = excluded.holder_id,
                        expires_at = excluded.expires_at
                    """,
                    (self._REPLAY_LEASE, holder_id, _timestamp(expires_at)),
                )
                connection.commit()
                return True
            except BaseException:
                connection.rollback()
                raise

    def claim_batch(
        self,
        holder_id: str,
        *,
        limit: int,
        exclude_record_ids: Collection[UUID] = (),
        now: datetime | None = None,
    ) -> list[FaultSpoolClaim]:
        """Record attempts before I/O and claim at most ``limit`` eligible rows."""
        _validate_holder_id(holder_id)
        if limit < 1 or limit > 1_000:
            raise ValueError("fault spool claim limit must be between 1 and 1000")
        excluded_ids = tuple(str(record_id) for record_id in exclude_record_ids)
        if len(excluded_ids) > 1_000:
            raise ValueError("fault spool excluded record count must be between 0 and 1000")
        current = _utc_now(now)
        current_timestamp = _timestamp(current)
        claim_expires_at = _timestamp(
            current + timedelta(seconds=self._config.writer_lease_seconds)
        )
        exclusion = (
            ""
            if not excluded_ids
            else f"AND record_id NOT IN ({', '.join('?' for _ in excluded_ids)})"
        )
        with self._connect() as connection:
            self._begin_immediate(connection)
            try:
                self._assert_active_lease(connection, holder_id, current_timestamp)
                rows = connection.execute(
                    """
                    SELECT record_id FROM fault_spool_records
                    WHERE state = 'pending'
                      AND next_attempt_at <= ?
                      AND (claim_expires_at IS NULL OR claim_expires_at <= ?)
                      {exclusion}
                    ORDER BY created_at, record_id
                    LIMIT ?
                    """.format(exclusion=exclusion),
                    (current_timestamp, current_timestamp, *excluded_ids, limit),
                ).fetchall()
                claims: list[FaultSpoolClaim] = []
                for row in rows:
                    record_id = UUID(str(row["record_id"]))
                    token = uuid4()
                    connection.execute(
                        """
                        UPDATE fault_spool_records
                        SET attempt_count = attempt_count + 1,
                            last_attempt_at = ?, claim_token = ?, claim_holder = ?,
                            claim_expires_at = ?, updated_at = ?
                        WHERE record_id = ?
                        """,
                        (
                            current_timestamp,
                            str(token),
                            holder_id,
                            claim_expires_at,
                            current_timestamp,
                            str(record_id),
                        ),
                    )
                    claims.append(
                        FaultSpoolClaim(
                            record=self._record_from_row(
                                self._select_record(connection, record_id)
                            ),
                            attempt_token=token,
                        )
                    )
                connection.commit()
                return claims
            except BaseException:
                connection.rollback()
                raise

    def acknowledge(
        self,
        claim: FaultSpoolClaim,
        acknowledgement: FaultSpoolAcknowledgement,
        *,
        now: datetime | None = None,
    ) -> FaultSpoolRecord:
        """Mark a claimed row replayed only after the UDB caller has a receipt."""
        current = _utc_now(now)
        with self._connect() as connection:
            self._begin_immediate(connection)
            try:
                self._assert_claim(connection, claim, current)
                connection.execute(
                    """
                    UPDATE fault_spool_records
                    SET state = 'replayed', acknowledgement_json = ?, claim_token = NULL,
                        claim_holder = NULL, claim_expires_at = NULL, updated_at = ?
                    WHERE record_id = ?
                    """,
                    (
                        acknowledgement.model_dump_json(),
                        _timestamp(current),
                        str(claim.record.record_id),
                    ),
                )
                record = self._record_from_row(
                    self._select_record(connection, claim.record.record_id)
                )
                connection.commit()
                return record
            except BaseException:
                connection.rollback()
                raise

    def fail_retriable(
        self,
        claim: FaultSpoolClaim,
        *,
        error_code: str,
        now: datetime | None = None,
    ) -> FaultSpoolRecord:
        """Retain retryable delivery or poison it at the bounded attempt ceiling."""
        _validate_error_code(error_code)
        current = _utc_now(now)
        with self._connect() as connection:
            self._begin_immediate(connection)
            try:
                record = self._assert_claim(connection, claim, current)
                exhausted = record.attempt_count >= self._config.max_attempts
                next_attempt = current + timedelta(seconds=self._config.retry_backoff_seconds)
                connection.execute(
                    """
                    UPDATE fault_spool_records
                    SET state = ?, last_error_code = ?, next_attempt_at = ?,
                        claim_token = NULL, claim_holder = NULL, claim_expires_at = NULL,
                        updated_at = ?
                    WHERE record_id = ?
                    """,
                    (
                        "poison" if exhausted else "pending",
                        error_code,
                        _timestamp(next_attempt),
                        _timestamp(current),
                        str(claim.record.record_id),
                    ),
                )
                updated = self._record_from_row(
                    self._select_record(connection, claim.record.record_id)
                )
                connection.commit()
                return updated
            except BaseException:
                connection.rollback()
                raise

    def poison(
        self, claim: FaultSpoolClaim, *, reason_code: str, now: datetime | None = None
    ) -> FaultSpoolRecord:
        """Quarantine a malformed or unsupported claimed delivery without deletion."""
        _validate_error_code(reason_code)
        current = _utc_now(now)
        with self._connect() as connection:
            self._begin_immediate(connection)
            try:
                self._assert_claim(connection, claim, current)
                connection.execute(
                    """
                    UPDATE fault_spool_records
                    SET state = 'poison', last_error_code = ?, claim_token = NULL,
                        claim_holder = NULL, claim_expires_at = NULL, updated_at = ?
                    WHERE record_id = ?
                    """,
                    (reason_code, _timestamp(current), str(claim.record.record_id)),
                )
                record = self._record_from_row(
                    self._select_record(connection, claim.record.record_id)
                )
                connection.commit()
                return record
            except BaseException:
                connection.rollback()
                raise

    def discard_by_policy(
        self,
        record_id: UUID,
        disposition: FaultSpoolPolicyDisposition,
        *,
        now: datetime | None = None,
    ) -> FaultSpoolRecord:
        """Store an explicit authorized disposition for a pending or poison record."""
        current = _utc_now(now)
        with self._connect() as connection:
            self._begin_immediate(connection)
            try:
                row = self._select_record(connection, record_id)
                record = self._record_from_row(row)
                if record.state not in {"pending", "poison"}:
                    raise FaultSpoolLeaseError("terminal fault spool records cannot be discarded")
                claim_expires_at = row["claim_expires_at"]
                if (
                    record.state == "pending"
                    and claim_expires_at is not None
                    and _float_from_row(claim_expires_at) > _timestamp(current)
                ):
                    raise FaultSpoolLeaseError(
                        "active fault spool replay claims cannot be discarded"
                    )
                connection.execute(
                    """
                    UPDATE fault_spool_records
                    SET state = 'discarded_by_policy', policy_disposition_json = ?,
                        claim_token = NULL, claim_holder = NULL, claim_expires_at = NULL,
                        updated_at = ?
                    WHERE record_id = ?
                    """,
                    (disposition.model_dump_json(), _timestamp(current), str(record_id)),
                )
                discarded = self._record_from_row(self._select_record(connection, record_id))
                connection.commit()
                return discarded
            except BaseException:
                connection.rollback()
                raise

    def purge_terminal(
        self,
        *,
        actor_id: str,
        now: datetime | None = None,
    ) -> FaultSpoolTerminalPurgeResult:
        """Evidence then purge one C0-bounded batch of aged terminal rows only."""
        _validate_actor_id(actor_id)
        current = _utc_now(now)
        cutoff = _timestamp(current - timedelta(seconds=self._config.terminal_retention_seconds))
        purge_id = uuid4()
        with self._connect() as connection:
            self._begin_immediate(connection)
            try:
                cursor = connection.execute(
                    """
                    DELETE FROM fault_spool_records
                    WHERE record_id IN (
                        SELECT record_id FROM fault_spool_records
                        WHERE state IN ('replayed', 'discarded_by_policy')
                          AND updated_at <= ?
                        ORDER BY updated_at, record_id
                        LIMIT ?
                    )
                    """,
                    (cutoff, self._config.terminal_purge_batch_size),
                )
                connection.execute(
                    """
                    INSERT INTO fault_spool_retention_actions
                    (purge_id, actor_id, purged_count, retention_seconds, purged_at)
                    VALUES (?, ?, ?, ?, ?)
                    """,
                    (
                        str(purge_id),
                        actor_id,
                        max(0, cursor.rowcount),
                        self._config.terminal_retention_seconds,
                        _timestamp(current),
                    ),
                )
                connection.execute(
                    """
                    DELETE FROM fault_spool_retention_actions
                    WHERE purge_id IN (
                        SELECT purge_id FROM fault_spool_retention_actions
                        ORDER BY purged_at DESC, purge_id DESC
                        LIMIT -1 OFFSET ?
                    )
                    """,
                    (self._config.retention_action_max_records,),
                )
                self._assert_database_capacity()
                connection.commit()
                return FaultSpoolTerminalPurgeResult(
                    purge_id=purge_id,
                    actor_id=actor_id,
                    purged_count=max(0, cursor.rowcount),
                    retention_seconds=self._config.terminal_retention_seconds,
                    purged_at=current,
                )
            except BaseException:
                connection.rollback()
                raise

    def import_legacy_router_udb_jsonl(self, source: Path) -> FaultSpoolLegacyImportResult:
        """Import only exact legacy Router UDB fallback shapes, never generic DLQ events.

        The original JSONL remains the forensic source. SQLite keeps only a
        line digest and a bounded reason for rejected rows, so malformed legacy
        content cannot enter the spool or an operator projection.
        """
        source_info = _assert_safe_legacy_source(source)
        if source_info.st_size > self._config.legacy_import_max_bytes:
            raise FaultSpoolCapacityError(
                "legacy fault spool source exceeds configured import budget"
            )
        imported = 0
        duplicates = 0
        quarantined = 0
        flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0)
        try:
            descriptor = os.open(source.absolute(), flags)
        except OSError as exc:
            raise SecurityError("legacy fault spool source cannot be opened safely") from exc
        try:
            opened_info = os.fstat(descriptor)
            if (
                not stat.S_ISREG(opened_info.st_mode)
                or opened_info.st_dev != source_info.st_dev
                or opened_info.st_ino != source_info.st_ino
            ):
                raise SecurityError("legacy fault spool source changed before safe open")
            if opened_info.st_size > self._config.legacy_import_max_bytes:
                raise FaultSpoolCapacityError(
                    "legacy fault spool source exceeds configured import budget"
                )
            for line_number, raw_line in _iter_bounded_legacy_lines(
                descriptor,
                byte_limit=opened_info.st_size,
            ):
                if line_number > self._config.legacy_import_max_lines:
                    raise FaultSpoolCapacityError(
                        "legacy fault spool source exceeds configured line budget"
                    )
                if not raw_line.strip():
                    continue
                digest = _legacy_line_digest(raw_line)
                marker = self._legacy_marker_outcome(digest)
                if marker is not None:
                    if marker == "imported":
                        duplicates += 1
                    continue
                if len(raw_line) > self._config.max_record_bytes:
                    self._quarantine_legacy_line(digest, line_number, "legacy.line_too_large")
                    quarantined += 1
                    continue
                try:
                    line = raw_line.decode("utf-8")
                except UnicodeDecodeError:
                    self._quarantine_legacy_line(digest, line_number, "legacy.invalid_encoding")
                    quarantined += 1
                    continue
                delivery, reason = _legacy_router_delivery(line)
                if delivery is None:
                    self._quarantine_legacy_line(digest, line_number, reason)
                    quarantined += 1
                    continue
                self.append(delivery)
                self._mark_legacy_line(digest, "imported")
                imported += 1
        finally:
            os.close(descriptor)
        return FaultSpoolLegacyImportResult(
            imported_count=imported,
            duplicate_count=duplicates,
            quarantined_count=quarantined,
        )

    def inspect(self, *, limit: int = 100) -> list[FaultSpoolRecord]:
        """Return bounded typed rows for an already-authorized local operator surface."""
        if limit < 1 or limit > 100:
            raise ValueError("fault spool inspection limit must be between 1 and 100")
        with self._connect() as connection:
            rows = connection.execute(
                "SELECT * FROM fault_spool_records ORDER BY created_at, record_id LIMIT ?", (limit,)
            ).fetchall()
            return [self._record_from_row(row) for row in rows]

    def status(self, *, now: datetime | None = None) -> FaultSpoolStatus:
        """Return a tenant-free, bounded read-only capacity and lifecycle projection."""
        current = _utc_now(now)
        with self._connect() as connection:
            rows = connection.execute(
                "SELECT state, COUNT(*) AS count FROM fault_spool_records GROUP BY state"
            ).fetchall()
            counts = {str(row["state"]): int(row["count"]) for row in rows}
            pending_row = connection.execute(
                "SELECT MIN(created_at) AS oldest FROM fault_spool_records WHERE state = 'pending'"
            ).fetchone()
            error_row = connection.execute(
                """
                SELECT last_error_code FROM fault_spool_records
                WHERE last_error_code IS NOT NULL
                ORDER BY updated_at DESC, record_id DESC LIMIT 1
                """
            ).fetchone()
        pending = counts.get("pending", 0)
        oldest = pending_row["oldest"] if pending_row is not None else None
        oldest_age = None if oldest is None else max(0, int(_timestamp(current) - float(oldest)))
        records = sum(counts.values())
        database_bytes = self._database_bytes()
        if records >= self._config.max_records or database_bytes >= self._config.max_database_bytes:
            capacity_state: Literal["drained", "available", "near_limit", "full"] = "full"
        elif records == 0:
            capacity_state = "drained"
        elif (
            records * 10 >= self._config.max_records * 8
            or database_bytes * 10 >= self._config.max_database_bytes * 8
        ):
            capacity_state = "near_limit"
        else:
            capacity_state = "available"
        return FaultSpoolStatus(
            pending_count=pending,
            replayed_count=counts.get("replayed", 0),
            poison_count=counts.get("poison", 0),
            discarded_by_policy_count=counts.get("discarded_by_policy", 0),
            oldest_pending_age_seconds=oldest_age,
            capacity_state=capacity_state,
            last_error_code=(None if error_row is None else str(error_row["last_error_code"])),
        )

    def _legacy_marker_outcome(self, digest: str) -> Literal["imported", "quarantined"] | None:
        with self._connect() as connection:
            row = connection.execute(
                "SELECT outcome FROM fault_spool_legacy_markers WHERE line_digest = ?", (digest,)
            ).fetchone()
        if row is None:
            return None
        outcome = row["outcome"]
        if outcome == "imported":
            return "imported"
        if outcome == "quarantined":
            return "quarantined"
        raise StorageError("fault spool legacy marker is malformed")

    def _mark_legacy_line(self, digest: str, outcome: Literal["imported", "quarantined"]) -> None:
        with self._connect() as connection:
            self._begin_immediate(connection)
            try:
                if (
                    connection.execute(
                        "SELECT 1 FROM fault_spool_legacy_markers WHERE line_digest = ?",
                        (digest,),
                    ).fetchone()
                    is None
                ):
                    self._assert_legacy_metadata_capacity(connection)
                connection.execute(
                    "INSERT OR IGNORE INTO fault_spool_legacy_markers (line_digest, outcome) VALUES (?, ?)",
                    (digest, outcome),
                )
                self._assert_database_capacity()
                connection.commit()
            except BaseException:
                connection.rollback()
                raise

    def _quarantine_legacy_line(self, digest: str, line_number: int, reason_code: str) -> None:
        with self._connect() as connection:
            self._begin_immediate(connection)
            try:
                if (
                    connection.execute(
                        "SELECT 1 FROM fault_spool_legacy_markers WHERE line_digest = ?",
                        (digest,),
                    ).fetchone()
                    is None
                ):
                    self._assert_legacy_metadata_capacity(connection)
                connection.execute(
                    "INSERT OR IGNORE INTO fault_spool_legacy_markers (line_digest, outcome) VALUES (?, 'quarantined')",
                    (digest,),
                )
                connection.execute(
                    """
                    INSERT OR IGNORE INTO fault_spool_legacy_quarantine
                    (line_digest, line_number, reason_code)
                    VALUES (?, ?, ?)
                    """,
                    (digest, line_number, reason_code),
                )
                self._assert_database_capacity()
                connection.commit()
            except BaseException:
                connection.rollback()
                raise

    def _initialize(self) -> None:
        with self._connect() as connection:
            connection.executescript(
                """
                CREATE TABLE IF NOT EXISTS fault_spool_records (
                    record_id TEXT PRIMARY KEY,
                    tenant_id TEXT NOT NULL,
                    producer_id TEXT NOT NULL,
                    idempotency_key TEXT NOT NULL,
                    delivery_kind TEXT NOT NULL CHECK (delivery_kind IN ('occurrence', 'recovery')),
                    delivery_json TEXT NOT NULL,
                    state TEXT NOT NULL CHECK (state IN ('pending', 'replayed', 'poison', 'discarded_by_policy')),
                    attempt_count INTEGER NOT NULL CHECK (attempt_count >= 0),
                    last_attempt_at REAL NULL,
                    next_attempt_at REAL NOT NULL,
                    last_error_code TEXT NULL,
                    acknowledgement_json TEXT NULL,
                    policy_disposition_json TEXT NULL,
                    claim_token TEXT NULL,
                    claim_holder TEXT NULL,
                    claim_expires_at REAL NULL,
                    created_at REAL NOT NULL,
                    updated_at REAL NOT NULL,
                    UNIQUE (tenant_id, producer_id, idempotency_key)
                );
                CREATE INDEX IF NOT EXISTS idx_fault_spool_pending
                    ON fault_spool_records (state, next_attempt_at, claim_expires_at, created_at, record_id);
                CREATE TABLE IF NOT EXISTS fault_spool_leases (
                    lease_name TEXT PRIMARY KEY,
                    holder_id TEXT NOT NULL,
                    expires_at REAL NOT NULL
                );
                CREATE TABLE IF NOT EXISTS fault_spool_legacy_markers (
                    line_digest TEXT PRIMARY KEY,
                    outcome TEXT NOT NULL CHECK (outcome IN ('imported', 'quarantined'))
                );
                CREATE TABLE IF NOT EXISTS fault_spool_legacy_quarantine (
                    line_digest TEXT PRIMARY KEY,
                    line_number INTEGER NOT NULL CHECK (line_number >= 1),
                    reason_code TEXT NOT NULL,
                    FOREIGN KEY (line_digest) REFERENCES fault_spool_legacy_markers(line_digest)
                );
                CREATE TABLE IF NOT EXISTS fault_spool_retention_actions (
                    purge_id TEXT PRIMARY KEY,
                    actor_id TEXT NOT NULL,
                    purged_count INTEGER NOT NULL CHECK (purged_count >= 0),
                    retention_seconds INTEGER NOT NULL CHECK (retention_seconds >= 60),
                    purged_at REAL NOT NULL
                );
                """
            )
            connection.commit()
        self._set_restrictive_permissions()

    def _connect(self) -> sqlite3.Connection:
        self._ensure_database_files_are_safe()
        connection = sqlite3.connect(
            self._database_path,
            timeout=self._config.busy_timeout_ms / 1000,
            isolation_level=None,
        )
        try:
            connection.row_factory = sqlite3.Row
            connection.execute("PRAGMA journal_mode = WAL")
            connection.execute("PRAGMA foreign_keys = ON")
            connection.execute(f"PRAGMA busy_timeout = {self._config.busy_timeout_ms}")
            page_size = int(connection.execute("PRAGMA page_size").fetchone()[0])
            max_pages = max(1, self._config.max_database_bytes // (2 * page_size))
            connection.execute(f"PRAGMA max_page_count = {max_pages}")
            connection.execute("PRAGMA wal_autocheckpoint = 1")
            connection.execute("PRAGMA journal_size_limit = 0")
            self._set_restrictive_permissions()
            self._ensure_database_files_are_safe()
            return connection
        except BaseException:
            connection.close()
            raise

    @staticmethod
    def _begin_immediate(connection: sqlite3.Connection) -> None:
        connection.execute("BEGIN IMMEDIATE")

    def _prepare_root(self, root: Path) -> Path:
        lexical_root = root.absolute()
        try:
            lexical_root.mkdir(mode=0o700, parents=True, exist_ok=True)
            self._assert_real_directory_path(lexical_root)
            info = os.lstat(lexical_root)
        except OSError as exc:
            raise ConfigurationError("fault spool root cannot be created") from exc
        if not stat.S_ISDIR(info.st_mode):
            raise SecurityError("fault spool root must be a real directory")
        if stat.S_IMODE(info.st_mode) & 0o077:
            raise SecurityError("fault spool root must not be group or world accessible")
        if info.st_uid != os.getuid():
            raise SecurityError("fault spool root must be owned by the service account")
        return lexical_root

    @staticmethod
    def _assert_real_directory_path(path: Path) -> None:
        """Reject an operator root that reaches the filesystem through a symlink."""
        current = Path(path.anchor)
        for component in path.parts[1:]:
            current /= component
            info = os.lstat(current)
            if stat.S_ISLNK(info.st_mode) or not stat.S_ISDIR(info.st_mode):
                raise SecurityError("fault spool root path must contain only real directories")

    def _database_paths(self) -> tuple[Path, Path, Path]:
        return (
            self._database_path,
            self._database_path.with_name(f"{self._database_path.name}-wal"),
            self._database_path.with_name(f"{self._database_path.name}-shm"),
        )

    def _ensure_database_files_are_safe(self) -> None:
        for path in self._database_paths():
            try:
                info = os.lstat(path)
            except FileNotFoundError:
                continue
            except OSError as exc:
                raise SecurityError("fault spool database file cannot be inspected safely") from exc
            if stat.S_ISLNK(info.st_mode) or not stat.S_ISREG(info.st_mode):
                raise SecurityError("fault spool database files must be regular non-symlink files")
            if stat.S_IMODE(info.st_mode) & 0o077:
                raise SecurityError("fault spool database files must be owner-only")
            if info.st_uid != os.getuid() or info.st_nlink != 1:
                raise SecurityError(
                    "fault spool database files must have one service-account owner"
                )

    def _set_restrictive_permissions(self) -> None:
        for path in self._database_paths():
            try:
                info = os.lstat(path)
            except FileNotFoundError:
                continue
            if (
                stat.S_ISLNK(info.st_mode)
                or not stat.S_ISREG(info.st_mode)
                or info.st_uid != os.getuid()
                or info.st_nlink != 1
            ):
                raise SecurityError("fault spool database files cannot be secured safely")
            os.chmod(path, 0o600, follow_symlinks=False)
        self._ensure_database_files_are_safe()

    def _database_bytes(self) -> int:
        self._ensure_database_files_are_safe()
        total = 0
        for path in self._database_paths():
            try:
                total += os.lstat(path).st_size
            except FileNotFoundError:
                continue
        return total

    def _assert_database_capacity(self) -> None:
        if self._database_bytes() > self._config.max_database_bytes:
            raise FaultSpoolCapacityError("fault spool database exceeds configured capacity")

    def _assert_legacy_metadata_capacity(self, connection: sqlite3.Connection) -> None:
        marker_count = int(
            connection.execute("SELECT COUNT(*) FROM fault_spool_legacy_markers").fetchone()[0]
        )
        if (
            marker_count >= self._config.max_records
            or self._database_bytes() + 512 > self._config.max_database_bytes
        ):
            raise FaultSpoolCapacityError("fault spool legacy metadata capacity is exhausted")

    def _assert_capacity(self, connection: sqlite3.Connection, record_bytes: int) -> None:
        count = int(connection.execute("SELECT COUNT(*) FROM fault_spool_records").fetchone()[0])
        if (
            count >= self._config.max_records
            or self._database_bytes() + record_bytes > self._config.max_database_bytes
        ):
            raise FaultSpoolCapacityError("fault spool capacity is exhausted")

    def _assert_active_lease(
        self, connection: sqlite3.Connection, holder_id: str, now: float
    ) -> None:
        row = connection.execute(
            "SELECT holder_id, expires_at FROM fault_spool_leases WHERE lease_name = ?",
            (self._REPLAY_LEASE,),
        ).fetchone()
        if (
            row is None
            or str(row["holder_id"]) != holder_id
            or _float_from_row(row["expires_at"]) <= now
        ):
            raise FaultSpoolLeaseError("fault spool replay lease is not active")

    def _assert_claim(
        self,
        connection: sqlite3.Connection,
        claim: FaultSpoolClaim,
        now: datetime,
    ) -> FaultSpoolRecord:
        row = self._select_record(connection, claim.record.record_id)
        record = self._record_from_row(row)
        if (
            record.state != "pending"
            or row["claim_token"] != str(claim.attempt_token)
            or row["claim_expires_at"] is None
            or _float_from_row(row["claim_expires_at"]) <= _timestamp(now)
        ):
            raise FaultSpoolLeaseError("fault spool claim is not active")
        return record

    @staticmethod
    def _select_record(connection: sqlite3.Connection, record_id: UUID) -> sqlite3.Row:
        row = connection.execute(
            "SELECT * FROM fault_spool_records WHERE record_id = ?", (str(record_id),)
        ).fetchone()
        if row is None:
            raise StorageError("fault spool record does not exist")
        return row

    @staticmethod
    def _record_from_row(row: sqlite3.Row) -> FaultSpoolRecord:
        delivery_payload = json_loads(str(row["delivery_json"]))
        if not is_json_dict(delivery_payload):
            raise StorageError("fault spool delivery payload is malformed")
        return FaultSpoolRecord(
            record_id=UUID(str(row["record_id"])),
            tenant_id=str(row["tenant_id"]),
            producer_id=str(row["producer_id"]),
            idempotency_key=str(row["idempotency_key"]),
            delivery=_DELIVERY_ADAPTER.validate_python(delivery_payload),
            state=_state_from_row(row["state"]),
            attempt_count=_int_from_row(row["attempt_count"]),
            last_attempt_at=_optional_timestamp(row["last_attempt_at"]),
            next_attempt_at=_from_timestamp(_float_from_row(row["next_attempt_at"])),
            last_error_code=(
                None if row["last_error_code"] is None else str(row["last_error_code"])
            ),
            acknowledgement=_optional_acknowledgement(row["acknowledgement_json"]),
            policy_disposition=_optional_disposition(row["policy_disposition_json"]),
            created_at=_from_timestamp(_float_from_row(row["created_at"])),
            updated_at=_from_timestamp(_float_from_row(row["updated_at"])),
        )


def _optional_acknowledgement(value: object) -> FaultSpoolAcknowledgement | None:
    if value is None:
        return None
    parsed = json_loads(str(value))
    if not is_json_dict(parsed):
        raise StorageError("fault spool acknowledgement is malformed")
    return FaultSpoolAcknowledgement.model_validate(parsed)


def _optional_disposition(value: object) -> FaultSpoolPolicyDisposition | None:
    if value is None:
        return None
    parsed = json_loads(str(value))
    if not is_json_dict(parsed):
        raise StorageError("fault spool policy disposition is malformed")
    return FaultSpoolPolicyDisposition.model_validate(parsed)


def _state_from_row(value: object) -> FaultSpoolState:
    if value == "pending":
        return "pending"
    if value == "replayed":
        return "replayed"
    if value == "poison":
        return "poison"
    if value == "discarded_by_policy":
        return "discarded_by_policy"
    raise StorageError("fault spool state is malformed")


def _int_from_row(value: object) -> int:
    if isinstance(value, int):
        return value
    raise StorageError("fault spool integer column is malformed")


def _float_from_row(value: object) -> float:
    if isinstance(value, (float, int)):
        return float(value)
    raise StorageError("fault spool timestamp column is malformed")


def _validate_holder_id(holder_id: str) -> None:
    if (
        not holder_id
        or len(holder_id) > 128
        or not holder_id.replace("-", "")
        .replace("_", "")
        .replace(".", "")
        .replace(":", "")
        .isalnum()
    ):
        raise ValueError("fault spool holder id is invalid")


def _validate_actor_id(actor_id: str) -> None:
    if (
        not actor_id
        or len(actor_id) > 128
        or not actor_id.replace("-", "")
        .replace("_", "")
        .replace(".", "")
        .replace(":", "")
        .replace("/", "")
        .isalnum()
    ):
        raise ValueError("fault spool actor id is invalid")


def _validate_error_code(error_code: str) -> None:
    import re

    if not re.fullmatch(r"[a-z][a-z0-9_-]*(?:[.][a-z0-9_-]+)*", error_code):
        raise ValueError("fault spool error code is invalid")


def _utc_now(value: datetime | None) -> datetime:
    current = value or datetime.now(UTC)
    if current.tzinfo is None:
        raise ValueError("fault spool timestamps must be timezone-aware")
    return current.astimezone(UTC)


def _timestamp(value: datetime) -> float:
    return _utc_now(value).timestamp()


def _from_timestamp(value: float) -> datetime:
    return datetime.fromtimestamp(value, UTC)


def _optional_timestamp(value: object) -> datetime | None:
    return None if value is None else _from_timestamp(_float_from_row(value))


def fault_spool_operator_record(record: FaultSpoolRecord) -> FaultSpoolOperatorRecord:
    """Project a stored row for an authorized operator without its delivery payload."""
    return FaultSpoolOperatorRecord(
        record_id=record.record_id,
        delivery_kind=record.delivery.kind,
        state=record.state,
        attempt_count=record.attempt_count,
        next_attempt_at=record.next_attempt_at,
        last_error_code=record.last_error_code,
        acknowledgement=record.acknowledgement,
        policy_disposition=record.policy_disposition,
    )


def _assert_safe_legacy_source(source: Path) -> os.stat_result:
    lexical_source = source.absolute()
    _assert_real_parent_path(lexical_source, "legacy fault spool source")
    try:
        source_info = os.lstat(lexical_source)
    except OSError as exc:
        raise ConfigurationError("legacy fault spool source is unavailable") from exc
    if stat.S_ISLNK(source_info.st_mode) or not stat.S_ISREG(source_info.st_mode):
        raise SecurityError("legacy fault spool source must be a regular file")
    if stat.S_IMODE(source_info.st_mode) & 0o022:
        raise SecurityError("legacy fault spool source must not be group or world writable")
    return source_info


def _assert_real_parent_path(path: Path, label: str) -> None:
    current = Path(path.anchor)
    for component in path.parts[1:-1]:
        current /= component
        try:
            info = os.lstat(current)
        except OSError as exc:
            raise ConfigurationError(f"{label} parent is unavailable") from exc
        if stat.S_ISLNK(info.st_mode) or not stat.S_ISDIR(info.st_mode):
            raise SecurityError(f"{label} path must contain only real directories")


def _iter_bounded_legacy_lines(
    descriptor: int,
    *,
    byte_limit: int,
) -> Iterator[tuple[int, bytes]]:
    """Read exactly the safe-open snapshot, without stream buffering past its size."""
    buffered = b""
    remaining = byte_limit
    line_number = 0
    while remaining:
        chunk = os.read(descriptor, min(8 * 1024, remaining))
        if not chunk:
            break
        remaining -= len(chunk)
        buffered += chunk
        while (newline := buffered.find(b"\n")) >= 0:
            line_number += 1
            yield line_number, buffered[: newline + 1]
            buffered = buffered[newline + 1 :]
    if buffered:
        line_number += 1
        yield line_number, buffered


def _legacy_line_digest(line: str | bytes) -> str:
    raw = line.encode("utf-8") if isinstance(line, str) else line
    return sha256(raw).hexdigest()


def _legacy_router_delivery(line: str) -> tuple[FaultSpoolDelivery | None, str]:
    try:
        parsed = json_loads(line)
    except ValueError:
        return None, "legacy.invalid_json"
    if not is_json_dict(parsed):
        return None, "legacy.invalid_shape"
    event_type = parsed.get("event_type")
    tenant_id = parsed.get("tenant_id")
    metadata = parsed.get("metadata")
    if not isinstance(tenant_id, str) or not is_json_dict(metadata):
        return None, "legacy.invalid_shape"
    if event_type == "udb.delivery_failed":
        occurrence_payload = metadata.get("occurrence")
        try:
            occurrence = FaultOccurrence.model_validate(occurrence_payload)
        except ValueError:
            return None, "legacy.invalid_delivery"
        if occurrence.tenant_id != tenant_id:
            return None, "legacy.tenant_mismatch"
        return FaultSpoolOccurrenceDelivery(occurrence=occurrence), "legacy.valid"
    if event_type == "udb.recovery_delivery_failed":
        recovery_payload = metadata.get("recovery")
        try:
            evidence = RecoveryEvidence.model_validate(recovery_payload)
            delivery = FaultSpoolRecoveryDelivery(
                tenant_id=tenant_id,
                producer_id="router:brain-search",
                evidence=evidence,
            )
        except ValueError:
            return None, "legacy.invalid_delivery"
        return delivery, "legacy.valid"
    return None, "legacy.unsupported_event"


__all__ = [
    "FaultSpool",
    "FaultSpoolCapacityError",
    "FaultSpoolClaim",
    "FaultSpoolDelivery",
    "FaultSpoolIdempotencyConflict",
    "FaultSpoolLegacyImportResult",
    "FaultSpoolLeaseError",
    "FaultSpoolOccurrenceDelivery",
    "FaultSpoolRecoveryDelivery",
    "FaultSpoolRecord",
    "fault_spool_operator_record",
]
