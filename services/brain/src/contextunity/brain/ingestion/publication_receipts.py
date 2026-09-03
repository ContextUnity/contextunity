"""Atomic retry receipts for private-ingestion lifecycle publication."""

from __future__ import annotations

import os
from pathlib import Path
from uuid import UUID

from contextunity.core.cell_source import (
    CELL_SOURCE_MAX_RECORDS,
    CellSourceOutcome,
    CellSourceResult,
    CellSourceState,
)
from contextunity.core.parsing import json_dumps, json_loads
from contextunity.core.types import is_json_dict
from pydantic import BaseModel, ConfigDict, Field, ValidationError

_SHA256_HEX = r"^[0-9a-f]{64}$"


class PublicationReceipt(BaseModel):
    """Durable CAS receipt written beside private-ingestion shadow artifacts."""

    model_config = ConfigDict(
        strict=True,
        extra="forbid",
        frozen=True,
        hide_input_in_errors=True,
    )

    identity_hash: str = Field(pattern=_SHA256_HEX)
    manifest_hash: str = Field(pattern=_SHA256_HEX)
    operation_id: UUID
    revision_id: UUID
    source_id: UUID
    state: CellSourceState
    outcome: CellSourceOutcome
    record_count: int = Field(ge=0, le=CELL_SOURCE_MAX_RECORDS)

    @classmethod
    def load(cls, path: Path, *, identity_hash: str) -> PublicationReceipt | None:
        if not path.exists():
            return None
        if path.is_symlink():
            raise ValueError("publication receipt must not be a symlink")
        try:
            decoded = json_loads(path.read_text(encoding="utf-8"))
            if not is_json_dict(decoded):
                raise ValueError("invalid private-ingestion publication receipt")
            receipt = cls.model_validate_json(json_dumps(decoded))
        except (
            OSError,
            UnicodeError,
            ValueError,
            TypeError,
            ValidationError,
        ) as error:
            raise ValueError("invalid private-ingestion publication receipt") from error
        if receipt.identity_hash != identity_hash:
            raise ValueError("publication receipt identity mismatch")
        return receipt

    @classmethod
    def from_result(
        cls,
        *,
        identity_hash: str,
        manifest_hash: str,
        operation_id: UUID,
        result: CellSourceResult,
    ) -> PublicationReceipt:
        return cls(
            identity_hash=identity_hash,
            manifest_hash=manifest_hash,
            operation_id=operation_id,
            revision_id=result.revision_id,
            source_id=result.source_id,
            state=result.state,
            outcome=result.outcome,
            record_count=result.record_count,
        )

    def write(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        if path.exists() and path.is_symlink():
            raise ValueError("publication receipt must not be a symlink")
        payload = self.model_dump(mode="json")
        if not is_json_dict(payload):
            raise ValueError("invalid private-ingestion publication receipt")
        temporary = path.with_name(f".{path.name}.{os.getpid()}.tmp")
        data = json_dumps(payload, sort_keys=True) + "\n"
        try:
            with temporary.open("x", encoding="utf-8") as stream:
                stream.write(data)
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(temporary, path)
            directory_fd = os.open(path.parent, os.O_RDONLY | os.O_DIRECTORY)
            try:
                os.fsync(directory_fd)
            finally:
                os.close(directory_fd)
        finally:
            temporary.unlink(missing_ok=True)


__all__ = ["PublicationReceipt"]
