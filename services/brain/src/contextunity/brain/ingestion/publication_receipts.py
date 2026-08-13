"""Atomic retry receipts for private-ingestion lifecycle publication."""

from __future__ import annotations

import json
import os
from dataclasses import dataclass
from pathlib import Path
from uuid import UUID

from contextunity.core.cell_source import CellSourceResult


@dataclass(frozen=True)
class PublicationReceipt:
    identity_hash: str
    manifest_hash: str
    operation_id: UUID
    revision_id: UUID
    source_id: UUID
    state: str
    outcome: str
    record_count: int

    @classmethod
    def load(cls, path: Path, *, identity_hash: str) -> PublicationReceipt | None:
        if not path.exists():
            return None
        if path.is_symlink():
            raise ValueError("publication receipt must not be a symlink")
        try:
            value = json.loads(path.read_text(encoding="utf-8"))
            receipt = cls(
                identity_hash=str(value["identity_hash"]),
                manifest_hash=str(value["manifest_hash"]),
                operation_id=UUID(str(value["operation_id"])),
                revision_id=UUID(str(value["revision_id"])),
                source_id=UUID(str(value["source_id"])),
                state=str(value["state"]),
                outcome=str(value["outcome"]),
                record_count=int(value["record_count"]),
            )
        except (
            OSError,
            UnicodeError,
            ValueError,
            TypeError,
            KeyError,
            json.JSONDecodeError,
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
        payload = {
            "identity_hash": self.identity_hash,
            "manifest_hash": self.manifest_hash,
            "operation_id": str(self.operation_id),
            "revision_id": str(self.revision_id),
            "source_id": str(self.source_id),
            "state": self.state,
            "outcome": self.outcome,
            "record_count": self.record_count,
        }
        temporary = path.with_name(f".{path.name}.{os.getpid()}.tmp")
        data = json.dumps(payload, sort_keys=True, separators=(",", ":")) + "\n"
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
