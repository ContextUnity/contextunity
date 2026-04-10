"""Tests for audit trail — structured security event logging."""

import json

from contextunity.shield.audit import (
    AuditEvent,
    AuditEventType,
    AuditTrail,
)


class TestAuditEvent:
    """AuditEvent dataclass."""

    def test_to_dict(self):
        event = AuditEvent(
            event_type=AuditEventType.SHIELD_CHECK,
            actor="user-1",
            tenant="tenant-a",
            details={"allowed": True},
        )
        d = event.to_dict()
        assert d["event_type"] == "shield.check"
        assert d["actor"] == "user-1"
        assert d["details"]["allowed"] is True
        assert d["timestamp"]  # auto-generated

    def test_to_json(self):
        event = AuditEvent(
            event_type=AuditEventType.TOKEN_MINT,
            details={"token_id": "tok-123"},
        )
        j = event.to_json()
        parsed = json.loads(j)
        assert parsed["event_type"] == "token.mint"


class TestAuditTrail:
    """AuditTrail logging."""

    def test_log_shield_check(self, tmp_path):
        log_file = tmp_path / "audit.jsonl"
        trail = AuditTrail(log_path=log_file)

        trail.log_shield_check(
            allowed=True,
            request_id="req-001",
            actor="user-1",
            tenant="t-1",
            latency_ms=0.5,
        )

        lines = log_file.read_text().strip().split("\n")
        assert len(lines) == 1
        event = json.loads(lines[0])
        assert event["event_type"] == "shield.check"
        assert event["details"]["allowed"] is True

    def test_log_shield_block(self, tmp_path):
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

    def test_log_token_operation(self, tmp_path):
        log_file = tmp_path / "audit.jsonl"
        trail = AuditTrail(log_path=log_file)

        trail.log_token_operation(
            "mint",
            token_id="tok-xyz",
            actor="admin",
        )

        event = json.loads(log_file.read_text().strip())
        assert event["event_type"] == "token.mint"
        assert "tok-xyz" in event["details"]["token_id"]

    def test_log_policy_decision(self, tmp_path):
        log_file = tmp_path / "audit.jsonl"
        trail = AuditTrail(log_path=log_file)

        trail.log_policy_decision(
            effect="deny",
            policy_name="admin-only",
            request_id="req-003",
        )

        event = json.loads(log_file.read_text().strip())
        assert event["event_type"] == "policy.deny"

    def test_disabled_trail(self, tmp_path):
        log_file = tmp_path / "audit.jsonl"
        trail = AuditTrail(log_path=log_file, enabled=False)

        trail.log_shield_check(allowed=True)

        assert not log_file.exists()

    def test_multiple_events(self, tmp_path):
        log_file = tmp_path / "audit.jsonl"
        trail = AuditTrail(log_path=log_file)

        trail.log_shield_check(allowed=True, request_id="r1")
        trail.log_shield_check(allowed=False, flags=["inj"], request_id="r2")
        trail.log_token_operation("revoke", token_id="t1")

        lines = log_file.read_text().strip().split("\n")
        assert len(lines) == 3
