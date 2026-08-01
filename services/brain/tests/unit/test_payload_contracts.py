"""Payload contract tests — bounded constraints and default verification.

Framework-level tests (required fields, extra=forbid) removed — those test
Pydantic internals, not our domain logic. We keep only tests that catch
actual regressions: bound violations and default value drift.
"""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from contextunity.brain.payloads import (
    AdminGetMemoryLayerStatsPayload,
    AppendConversationRecordPayload,
    MatchDuckDBPayload,
    PruneExpiredBlackboardPayload,
    QueryConversationHistoryPayload,
    UpsertCellPayload,
)

from ._payload_terminal_contract_cases import TerminalContractCases
from ._payload_terminal_rejection_cases import TerminalRejectionCases
from ._payload_terminal_usage_cases import TerminalUsageCases

# ═══════════════════════════════════════════════════════════════════
# Bounded field constraints
# ═══════════════════════════════════════════════════════════════════


class TestBoundedConstraints:
    """Fields with ge/le constraints must be enforced."""

    def test_upsert_cell_rejects_unknown_persisted_visibility(self) -> None:
        with pytest.raises(ValidationError, match="visibility"):
            UpsertCellPayload.model_validate(
                {"cell_kind": "fact", "content": "x", "visibility": "workspace"}
            )

    def test_upsert_cell_rejects_unknown_cell_kind(self) -> None:
        with pytest.raises(ValidationError, match="cell_kind"):
            UpsertCellPayload.model_validate({"cell_kind": "arbitrary", "content": "x"})

    def test_upsert_cell_rejects_noncanonical_scope_path(self) -> None:
        with pytest.raises(ValidationError, match="scope path"):
            UpsertCellPayload.model_validate(
                {
                    "cell_kind": "fact",
                    "content": "x",
                    "scope_path": "project.invalid-scope",
                }
            )


# ═══════════════════════════════════════════════════════════════════
# Default value verification
# ═══════════════════════════════════════════════════════════════════


class TestDefaults:
    """Catch default value drift that silently changes query behavior."""

    def test_prune_expired_blackboard_requires_tenant_scope(self):
        payload = PruneExpiredBlackboardPayload.model_validate({"tenant_id": "tenant-a"})
        assert payload.tenant_id == "tenant-a"
        with pytest.raises(ValidationError, match="tenant_id"):
            PruneExpiredBlackboardPayload.model_validate({"tenant_id": ""})

    def test_memory_stats_layer_rejects_unknown_names(self) -> None:
        assert AdminGetMemoryLayerStatsPayload(layer="cells").layer == "cells"
        with pytest.raises(ValidationError, match="layer"):
            AdminGetMemoryLayerStatsPayload(layer="knowledge_nodes")


class TestConversationHistoryPayloads:
    """Canonical history contracts are closed, bounded, and provenance-complete."""

    def test_append_requires_canonical_hashes_and_idempotency(self) -> None:
        payload = AppendConversationRecordPayload.model_validate(
            {
                "record_id": "11111111-1111-4111-8111-111111111111",
                "tenant_id": "tenant-a",
                "user_id": "user-a",
                "session_id": "session-a",
                "role": "user",
                "kind": "message",
                "content": "hello",
                "content_hash": "sha256:2cf24dba5fb0a30e26e83b2ac5b9e29e1b161e5c1fa7425e73043362938b9824",
                "source_hash": "sha256:" + "b" * 64,
                "graph_run_id": "22222222-2222-4222-8222-222222222222",
                "metadata_version": 1,
                "idempotency_key": "router:session-a:turn-1",
            }
        )

        assert payload.metadata_version == 1
        assert payload.content_hash == (
            "sha256:2cf24dba5fb0a30e26e83b2ac5b9e29e1b161e5c1fa7425e73043362938b9824"
        )

    def test_append_rejects_unknown_or_raw_fields(self) -> None:
        with pytest.raises(ValidationError, match="raw_response"):
            AppendConversationRecordPayload.model_validate(
                {
                    "record_id": "11111111-1111-4111-8111-111111111111",
                    "tenant_id": "tenant-a",
                    "user_id": "user-a",
                    "role": "user",
                    "kind": "message",
                    "content": "hello",
                    "content_hash": "sha256:2cf24dba5fb0a30e26e83b2ac5b9e29e1b161e5c1fa7425e73043362938b9824",
                    "source_hash": "sha256:" + "b" * 64,
                    "metadata_version": 1,
                    "idempotency_key": "router:turn-1",
                    "raw_response": "forbidden",
                }
            )

    @pytest.mark.parametrize(
        ("projection", "fields"),
        [
            ("recent", {"user_id": "user-a"}),
            ("older_than", {"older_than_days": 30}),
            ("session", {"session_id": "session-a"}),
            (
                "trace_related",
                {"graph_run_id": "22222222-2222-4222-8222-222222222222"},
            ),
        ],
    )
    def test_query_variants_require_their_exact_selector(
        self, projection: str, fields: dict[str, object]
    ) -> None:
        payload = QueryConversationHistoryPayload.model_validate(
            {"tenant_id": "tenant-a", "projection": projection, **fields}
        )
        assert payload.projection == projection

    def test_query_rejects_mixed_selectors(self) -> None:
        with pytest.raises(ValidationError, match="selector"):
            QueryConversationHistoryPayload.model_validate(
                {
                    "tenant_id": "tenant-a",
                    "projection": "recent",
                    "user_id": "user-a",
                    "session_id": "session-a",
                }
            )


_SIGV4_QUERY = (
    "X-Amz-Algorithm=AWS4-HMAC-SHA256"
    "&X-Amz-Credential=test%2F20260721%2Fus-east-1%2Fs3%2Faws4_request"
    "&X-Amz-Date=20260721T120000Z&X-Amz-Expires=300"
    "&X-Amz-SignedHeaders=host"
    f"&X-Amz-Signature={'a' * 64}"
)


def _object_url(path: str, *, host: str = "bucket.s3.amazonaws.com") -> str:
    return f"https://{host}/{path}?{_SIGV4_QUERY}"


class TestMatchDuckDBPayload:
    """Contract between Commerce matcher client and Brain MatchDuckDB RPC."""

    def test_accepts_current_commerce_payload(self):
        payload = MatchDuckDBPayload.model_validate(
            {
                "tenant_id": "tenant-a",
                "unmatched_url": _object_url("unmatched.parquet"),
                "canonical_url": _object_url("canonical.parquet"),
                "leftovers_put_url": _object_url("leftovers.json"),
            }
        )
        assert payload.tenant_id == "tenant-a"
        assert payload.unmatched_url.startswith("https://bucket.s3.amazonaws.com/")

    def test_accepts_legacy_url_aliases_without_extra_fields(self):
        payload = MatchDuckDBPayload.model_validate(
            {
                "tenant_id": "tenant-a",
                "url_unmatched": _object_url("unmatched.parquet"),
                "url_canonical": _object_url("canonical.parquet"),
                "url_leftovers_put": _object_url("leftovers.json"),
            }
        )
        assert payload.canonical_url.startswith("https://bucket.s3.amazonaws.com/")

    @pytest.mark.parametrize(
        "url",
        [
            "http://localhost:8000/metadata",
            _object_url("private.parquet", host="127.0.0.1"),
            "https://attacker.example/unmatched.parquet?X-Amz-Signature=fake",
            "https://bucket.s3.amazonaws.com/unmatched.parquet",
            _object_url("object", host="abc.execute-api.us-east-1.amazonaws.com"),
            _object_url("object").replace("a" * 64, "bad"),
            _object_url("object").replace("X-Amz-SignedHeaders=host", "X-Amz-SignedHeaders=x-test"),
        ],
    )
    def test_rejects_non_object_or_malformed_presigned_urls(self, url: str):
        with pytest.raises(ValueError, match="HTTPS SigV4"):
            MatchDuckDBPayload.model_validate(
                {
                    "tenant_id": "tenant-a",
                    "unmatched_url": url,
                    "canonical_url": _object_url("canonical.parquet"),
                    "leftovers_put_url": _object_url("leftovers.json"),
                }
            )


class TestTerminalTracePayload(
    TerminalContractCases,
    TerminalRejectionCases,
    TerminalUsageCases,
):
    """Terminal traces reject raw content and mixed legacy fields at ingress."""
