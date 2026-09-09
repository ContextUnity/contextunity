"""PostgreSQL readback decoding for canonical Engram revisions."""

from __future__ import annotations

from contextunity.core.engrams import EngramRecord
from contextunity.core.types import is_json_dict, is_object_list

from contextunity.brain.core.exceptions import BrainValidationError

from .helpers import PgConnection, fetch_all_normalized


class EngramRecordRowsMixin:
    """Decode strict records from one tenant-filtered persisted revision row."""

    @staticmethod
    def _text(row: dict[str, object], field: str) -> str:
        value = row.get(field)
        if not isinstance(value, str):
            raise BrainValidationError(f"persisted Engram {field} is invalid")
        return value

    @staticmethod
    def _positive_int(row: dict[str, object], field: str) -> int:
        value = row.get(field)
        if not isinstance(value, int) or isinstance(value, bool) or value < 1:
            raise BrainValidationError(f"persisted Engram {field} is invalid")
        return value

    @staticmethod
    def _float(row: dict[str, object], field: str) -> float:
        value = row.get(field)
        if not isinstance(value, float | int) or isinstance(value, bool):
            raise BrainValidationError(f"persisted Engram {field} is invalid")
        return float(value)

    @staticmethod
    def _provenance(value: object) -> object:
        if not (is_object_list(value) and len(value) == 1 and is_json_dict(value[0])):
            raise BrainValidationError("persisted Engram provenance is invalid")
        return value[0]

    async def _record(self, conn: PgConnection, row: dict[str, object]) -> EngramRecord:
        engram_id = self._text(row, "engram_id")
        revision = self._positive_int(row, "revision")
        links = await fetch_all_normalized(
            conn,
            "SELECT cell_id FROM engram_links WHERE engram_id = %(engram_id)s AND revision = %(revision)s ORDER BY cell_id",
            {"engram_id": engram_id, "revision": revision},
        )
        evidence = await fetch_all_normalized(
            conn,
            "SELECT reference_json FROM engram_evidence WHERE engram_id = %(engram_id)s AND revision = %(revision)s ORDER BY ordinal",
            {"engram_id": engram_id, "revision": revision},
        )
        try:
            return EngramRecord.model_validate(
                {
                    "engram_id": engram_id,
                    "revision": revision,
                    "kind": self._text(row, "kind"),
                    "markdown": self._text(row, "markdown"),
                    "content_hash": self._text(row, "content_hash"),
                    "source_hash": self._text(row, "source_hash"),
                    "materialization_state": self._text(row, "lifecycle"),
                    "governance_state": self._text(row, "eligibility"),
                    "eligibility": {
                        "eligible": self._text(row, "lifecycle") == "active"
                        and self._text(row, "eligibility") == "provisional",
                        "reason": self._text(row, "eligibility"),
                        "policy_version": self._text(row, "cap_policy_version"),
                    },
                    "submitted_confidence": self._float(row, "submitted_confidence"),
                    "effective_confidence": self._float(row, "confidence"),
                    "cap_policy_version": self._text(row, "cap_policy_version"),
                    "scope_path": row.get("scope_path"),
                    "visibility": self._text(row, "visibility"),
                    "source_visibility": self._text(row, "source_visibility"),
                    "redaction_status": self._text(row, "redaction_status"),
                    "source_type": self._text(row, "source_type"),
                    "reviewer_state": self._text(row, "reviewer_state"),
                    "cache_key": self._text(row, "cache_key"),
                    "cache_scope": {
                        "mode": self._text(row, "cache_scope_mode"),
                        "path": row.get("cache_scope_path"),
                        "max_depth": None,
                    },
                    "cache_stability": self._text(row, "cache_stability"),
                    "linked_cell_ids": tuple(self._text(item, "cell_id") for item in links),
                    "evidence_refs": tuple(item.get("reference_json") for item in evidence),
                    "provenance": self._provenance(row.get("provenance")),
                }
            )
        except (TypeError, ValueError) as exc:
            raise BrainValidationError("persisted Engram record is invalid") from exc


__all__ = ("EngramRecordRowsMixin",)
