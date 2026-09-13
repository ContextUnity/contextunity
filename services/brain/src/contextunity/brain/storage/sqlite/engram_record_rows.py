"""SQLite decoding of one persisted canonical Engram revision."""

from __future__ import annotations

import sqlite3
from uuid import UUID

from contextunity.core.engrams import EngramRecord
from contextunity.core.parsing import json_loads
from contextunity.core.types import is_json_dict, is_object_list

from contextunity.brain.core.exceptions import BrainValidationError


class EngramRecordRowsMixin:
    """Decode strict readback rows without letting persistence bypass the aggregate."""

    def _record_from_row(self, db: sqlite3.Connection, row: sqlite3.Row) -> EngramRecord:
        engram_id = self._required_text(row, "engram_id")
        revision = self._required_revision(row, "revision")
        links = tuple(
            UUID(self._required_text(item, "cell_id"))
            for item in db.execute(
                "SELECT cell_id FROM engram_links WHERE engram_id = ? AND revision = ? ORDER BY cell_id",
                (engram_id, revision),
            ).fetchall()
        )
        evidence = tuple(
            self._decode_json(self._required_text(item, "reference_json"), field="evidence")
            for item in db.execute(
                "SELECT reference_json FROM engram_evidence WHERE engram_id = ? AND revision = ? ORDER BY ordinal",
                (engram_id, revision),
            ).fetchall()
        )
        return self._record_from_parts(row, linked_cell_ids=links, evidence_refs=evidence)

    def _record_from_batch_row(self, row: sqlite3.Row) -> EngramRecord:
        """Hydrate a parent row with child collections aggregated by the batch query."""
        linked = self._decode_json(
            self._required_text(row, "batch_linked_cell_ids_json"), field="links"
        )
        evidence = self._decode_json(
            self._required_text(row, "batch_evidence_refs_json"), field="evidence"
        )
        if not is_object_list(linked):
            raise BrainValidationError("persisted Engram links are invalid")
        if not is_object_list(evidence):
            raise BrainValidationError("persisted Engram evidence is invalid")
        linked_cell_ids: list[str] = []
        for item in linked:
            if not isinstance(item, str):
                raise BrainValidationError("persisted Engram links are invalid")
            linked_cell_ids.append(item)
        return self._record_from_parts(
            row, linked_cell_ids=tuple(linked_cell_ids), evidence_refs=tuple(evidence)
        )

    def _record_from_parts(
        self,
        row: sqlite3.Row,
        *,
        linked_cell_ids: tuple[object, ...],
        evidence_refs: tuple[object, ...],
    ) -> EngramRecord:
        """Decode one revision after its relation rows have been read in bulk."""
        engram_id = self._required_text(row, "engram_id")
        revision = self._required_revision(row, "revision")
        try:
            return EngramRecord.model_validate(
                {
                    "engram_id": engram_id,
                    "revision": revision,
                    "kind": self._required_text(row, "kind"),
                    "markdown": self._required_text(row, "markdown"),
                    "content_hash": self._required_text(row, "content_hash"),
                    "source_hash": self._required_text(row, "source_hash"),
                    "materialization_state": self._required_text(row, "lifecycle"),
                    "governance_state": self._required_text(row, "eligibility"),
                    "eligibility": {
                        "eligible": self._required_text(row, "lifecycle") == "active"
                        and self._required_text(row, "eligibility") == "provisional",
                        "reason": self._required_text(row, "eligibility"),
                        "policy_version": self._required_text(row, "cap_policy_version"),
                    },
                    "submitted_confidence": self._required_float(row, "submitted_confidence"),
                    "effective_confidence": self._required_float(row, "confidence"),
                    "cap_policy_version": self._required_text(row, "cap_policy_version"),
                    "scope_path": row["scope_path"],
                    "visibility": self._required_text(row, "visibility"),
                    "source_visibility": self._required_text(row, "source_visibility"),
                    "redaction_status": self._required_text(row, "redaction_status"),
                    "source_type": self._required_text(row, "source_type"),
                    "reviewer_state": self._required_text(row, "reviewer_state"),
                    "cache_key": self._required_text(row, "cache_key"),
                    "cache_scope": {
                        "mode": self._required_text(row, "cache_scope_mode"),
                        "path": row["cache_scope_path"],
                        "max_depth": None,
                    },
                    "cache_stability": self._required_text(row, "cache_stability"),
                    "linked_cell_ids": linked_cell_ids,
                    "evidence_refs": evidence_refs,
                    "provenance": self._decode_provenance(self._required_text(row, "provenance")),
                }
            )
        except (TypeError, ValueError) as exc:
            raise BrainValidationError("persisted Engram record is invalid") from exc

    @staticmethod
    def _required_text(row: sqlite3.Row, field: str) -> str:
        value = row[field]
        if not isinstance(value, str):
            raise BrainValidationError(f"persisted Engram {field} is invalid")
        return value

    @staticmethod
    def _required_revision(row: sqlite3.Row, field: str) -> int:
        value = row[field]
        if not isinstance(value, int) or isinstance(value, bool) or value < 1:
            raise BrainValidationError(f"persisted Engram {field} is invalid")
        return value

    @staticmethod
    def _required_float(row: sqlite3.Row, field: str) -> float:
        value = row[field]
        if not isinstance(value, float | int) or isinstance(value, bool):
            raise BrainValidationError(f"persisted Engram {field} is invalid")
        return float(value)

    @staticmethod
    def _decode_json(value: str, *, field: str) -> object:
        try:
            return json_loads(value)
        except ValueError as exc:
            raise BrainValidationError(f"persisted Engram {field} is invalid") from exc

    def _decode_provenance(self, value: str) -> object:
        decoded = self._decode_json(value, field="provenance")
        if not (is_object_list(decoded) and len(decoded) == 1 and is_json_dict(decoded[0])):
            raise BrainValidationError("persisted Engram provenance is invalid")
        return decoded[0]


__all__ = ("EngramRecordRowsMixin",)
