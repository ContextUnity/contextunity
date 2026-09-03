"""Tests for audit trail — structured security event logging."""

from __future__ import annotations

import json
import logging
from pathlib import Path

from contextunity.core.sdk.types import USER_PROMPT_REDACTED_PREVIEW
from contextunity.shield.audit import AuditTrail
from pytest import LogCaptureFixture


class TestAuditTrail:
    """AuditTrail logging."""

    def test_log_shield_check_never_persists_or_logs_input_preview(
        self, tmp_path: Path, caplog: LogCaptureFixture
    ) -> None:
        log_file = tmp_path / "audit.jsonl"
        sentinel = "audit-input-preview-must-never-persist-8b42e37a"
        caplog.set_level(logging.INFO, logger="contextunity.shield.audit")
        trail = AuditTrail(log_path=log_file)

        trail.log_shield_check(
            allowed=False,
            flags=["injection"],
            request_id="req-safe-001",
            actor="user-safe",
            tenant="tenant-safe",
            input_preview=sentinel,
        )

        json_line = log_file.read_text()
        file_event = json.loads(json_line)
        assert sentinel not in json_line
        assert file_event["event_type"] == "shield.block"
        assert file_event["actor"] == "user-safe"
        assert file_event["tenant"] == "tenant-safe"
        assert file_event["details"] == {
            "allowed": False,
            "flags": ["injection"],
            "input_preview": USER_PROMPT_REDACTED_PREVIEW,
            "summary": "blocked: injection",
        }

        assert len(caplog.records) == 1
        record = caplog.records[0]
        audit_event = record.__dict__["audit_event"]
        assert isinstance(audit_event, dict)
        assert sentinel not in record.getMessage()
        assert sentinel not in caplog.text
        assert sentinel not in json.dumps(audit_event)
        assert audit_event["event_type"] == "shield.block"
        assert audit_event["actor"] == "user-safe"
        assert audit_event["tenant"] == "tenant-safe"
        assert audit_event["details"] == file_event["details"]

    def test_log_shield_check_records_allowed_event(self, tmp_path: Path) -> None:
        log_file = tmp_path / "audit.jsonl"
        trail = AuditTrail(log_path=log_file)

        trail.log_shield_check(
            allowed=True,
            request_id="req-001",
            actor="user-1",
            tenant="t-1",
            latency_ms=0.5,
        )

        event = json.loads(log_file.read_text())
        assert event["event_type"] == "shield.check"
        assert event["actor"] == "user-1"
        assert event["tenant"] == "t-1"
        assert event["request_id"] == "req-001"
        assert event["duration_ms"] == 0.5
        assert event["severity"] == "info"
        assert event["details"] == {
            "allowed": True,
            "flags": [],
            "input_preview": "",
            "summary": "allowed",
        }
        assert event["timestamp"]

    def test_log_shield_check_records_block_event(self, tmp_path: Path) -> None:
        log_file = tmp_path / "audit.jsonl"
        trail = AuditTrail(log_path=log_file)

        trail.log_shield_check(
            allowed=False,
            flags=["injection", "jailbreak"],
            request_id="req-002",
        )

        event = json.loads(log_file.read_text().strip())
        assert event["event_type"] == "shield.block"
        assert event["severity"] == "warning"
        assert event["request_id"] == "req-002"
        assert event["details"] == {
            "allowed": False,
            "flags": ["injection", "jailbreak"],
            "input_preview": "",
            "summary": "blocked: injection, jailbreak",
        }

    def test_log_token_operation_records_token_fields(self, tmp_path: Path) -> None:
        log_file = tmp_path / "audit.jsonl"
        trail = AuditTrail(log_path=log_file)

        trail.log_token_operation(
            "mint",
            token_id="tok-xyz",
            actor="admin",
        )

        event = json.loads(log_file.read_text().strip())
        assert event["event_type"] == "token.mint"
        assert event["actor"] == "admin"
        assert event["severity"] == "info"
        assert event["details"] == {
            "operation": "mint",
            "token_id": "tok-xyz",
            "summary": "mint token tok-xyz...",
        }

    def test_log_policy_decision_records_denied_policy(self, tmp_path: Path) -> None:
        log_file = tmp_path / "audit.jsonl"
        trail = AuditTrail(log_path=log_file)

        trail.log_policy_decision(
            effect="deny",
            policy_name="admin-only",
            request_id="req-003",
        )

        event = json.loads(log_file.read_text().strip())
        assert event["event_type"] == "policy.deny"
        assert event["severity"] == "warning"
        assert event["request_id"] == "req-003"
        assert event["details"] == {
            "effect": "deny",
            "policy": "admin-only",
            "permissions": [],
            "summary": "deny by policy 'admin-only'",
        }

    def test_disabled_trail(self, tmp_path: Path, caplog: LogCaptureFixture) -> None:
        log_file = tmp_path / "audit.jsonl"
        caplog.set_level(logging.INFO, logger="contextunity.shield.audit")
        trail = AuditTrail(log_path=log_file, enabled=False)

        trail.log_shield_check(allowed=True)

        assert not log_file.exists()
        assert not caplog.records

    def test_multiple_events_preserve_write_order(self, tmp_path: Path) -> None:
        log_file = tmp_path / "audit.jsonl"
        trail = AuditTrail(log_path=log_file)

        trail.log_shield_check(allowed=True, request_id="r1")
        trail.log_shield_check(allowed=False, flags=["inj"], request_id="r2")
        trail.log_token_operation("revoke", token_id="t1")

        events = [json.loads(line) for line in log_file.read_text().splitlines()]
        assert [event["event_type"] for event in events] == [
            "shield.check",
            "shield.block",
            "token.revoke",
        ]
