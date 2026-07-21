"""Router C0 configuration for its instance-local FaultSpool."""

from __future__ import annotations

from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field, model_validator


def _default_delivery_timeout(validated_data: dict[str, object]) -> int:
    """Derive the C0 delivery deadline from the already validated writer lease."""
    lease = validated_data.get("writer_lease_seconds")
    return lease // 2 if isinstance(lease, int) and not isinstance(lease, bool) else 15


class FaultSpoolConfig(BaseModel):
    """C0-owned limits and SQLite controls for one Router-local spool."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    root: Path
    max_database_bytes: int = Field(default=16 * 1024 * 1024, ge=64 * 1024, le=1024 * 1024 * 1024)
    max_record_bytes: int = Field(default=32 * 1024, ge=512, le=512 * 1024)
    max_records: int = Field(default=10_000, ge=1, le=1_000_000)
    busy_timeout_ms: int = Field(default=1_000, ge=1, le=60_000)
    writer_lease_seconds: int = Field(default=30, ge=2, le=3_600)
    delivery_timeout_seconds: int = Field(
        default_factory=_default_delivery_timeout,
        ge=1,
        le=3_599,
    )
    replay_batch_size: int = Field(default=100, ge=1, le=1_000)
    replay_poll_seconds: int = Field(default=5, ge=1, le=3_600)
    legacy_import_max_bytes: int = Field(
        default=16 * 1024 * 1024,
        ge=64 * 1024,
        le=1024 * 1024 * 1024,
    )
    legacy_import_max_lines: int = Field(default=100_000, ge=1, le=1_000_000)
    terminal_retention_seconds: int = Field(
        default=7 * 24 * 60 * 60,
        ge=60,
        le=365 * 24 * 60 * 60,
    )
    terminal_purge_batch_size: int = Field(default=1_000, ge=1, le=10_000)
    retention_action_max_records: int = Field(default=10_000, ge=1, le=100_000)
    retry_backoff_seconds: int = Field(default=5, ge=0, le=3_600)
    max_attempts: int = Field(default=5, ge=1, le=100)

    @model_validator(mode="after")
    def _validate_operator_root(self) -> "FaultSpoolConfig":
        """Allow C0 absolute roots or the only supported local development root."""
        raw = str(self.root)
        if "\x00" in raw:
            raise ValueError("fault spool root must not contain NUL")
        normalized = raw.replace("\\", "/")
        parts = tuple(part for part in normalized.split("/") if part not in {"", "."})
        if ".." in parts:
            raise ValueError("fault spool root must not contain parent traversal")
        if not self.root.is_absolute() and parts[:2] != (".contextunity", "fault-spool"):
            raise ValueError("relative fault spool root must stay under .contextunity/fault-spool")
        timeout = self.delivery_timeout_seconds
        if timeout >= self.writer_lease_seconds:
            raise ValueError("fault spool delivery timeout must be shorter than the writer lease")
        return self


__all__ = ["FaultSpoolConfig"]
