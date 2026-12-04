"""Public Forge CLI command contracts against the SDK remote boundary."""

from __future__ import annotations

import json
from dataclasses import dataclass, field

import pytest
from contextunity.cli.client import CLIClient
from typer.testing import CliRunner


@dataclass
class _ConversationRecord:
    value: dict[str, object]

    def model_dump(self, *, mode: str) -> dict[str, object]:
        assert mode == "json"
        return self.value


@dataclass
class _ForgeBrain:
    calls: list[tuple[str, tuple[object, ...], dict[str, object]]] = field(default_factory=list)
    fail_status: bool = False

    async def list_tenants(self) -> list[str]:
        self.calls.append(("list_tenants", (), {}))
        if self.fail_status:
            raise RuntimeError("remote forge unavailable")
        return ["tenant-a"]

    async def get_analytics_summary(self, **kwargs: object) -> dict[str, object]:
        self.calls.append(("get_analytics_summary", (), kwargs))
        return {"total_traces": 3}

    async def admin_search_traces(self, **kwargs: object) -> dict[str, object]:
        self.calls.append(("admin_search_traces", (), kwargs))
        return {"traces": [{"id": "trace-1"}]}

    async def get_session_traces(self, session: str, **kwargs: object) -> list[dict[str, object]]:
        self.calls.append(("get_session_traces", (session,), kwargs))
        return [{"id": "trace-session"}]

    async def admin_get_memory_layer_stats(self, **kwargs: object) -> dict[str, object]:
        self.calls.append(("admin_get_memory_layer_stats", (), kwargs))
        return {"short_term": 2}

    async def query_conversation_history(self, **kwargs: object) -> list[_ConversationRecord]:
        self.calls.append(("query_conversation_history", (), kwargs))
        return [_ConversationRecord({"id": "conversation-1"})]

    async def close(self) -> None:
        self.calls.append(("close", (), {}))


@pytest.fixture
def forge_brain(monkeypatch: pytest.MonkeyPatch) -> _ForgeBrain:
    brain = _ForgeBrain()

    def client_brain(_client: CLIClient) -> _ForgeBrain:
        return brain

    monkeypatch.setattr(CLIClient, "brain", client_brain)
    return brain


def _invoke(arguments: list[str]):
    from contextunity.cli.main import app

    return CliRunner().invoke(app, arguments, input="token")


def test_forge_status_json_shapes_tenant_hours_request(forge_brain: _ForgeBrain) -> None:
    result = _invoke(
        [
            "forge",
            "status",
            "--tenant",
            "tenant-a",
            "--hours",
            "12",
            "--url",
            "brain.test:50151",
            "--token-file",
            "-",
            "--json",
        ]
    )

    assert result.exit_code == 0, result.output
    assert json.loads(result.output) == {"tenants": ["tenant-a"], "analytics": {"total_traces": 3}}
    assert forge_brain.calls == [
        ("list_tenants", (), {}),
        ("get_analytics_summary", (), {"tenant_id": "tenant-a", "hours": 12}),
        ("close", (), {}),
    ]


def test_forge_traces_json_shapes_search_and_session_requests(forge_brain: _ForgeBrain) -> None:
    searched = _invoke(
        ["forge", "traces", "--tenant", "tenant-a", "--hours", "6", "--limit", "7", "--token-file", "-", "--json"]
    )
    session = _invoke(
        ["forge", "traces", "--tenant", "tenant-a", "--session", "session-a", "--token-file", "-", "--json"]
    )

    assert searched.exit_code == 0, searched.output
    assert json.loads(searched.output) == {"traces": [{"id": "trace-1"}]}
    assert session.exit_code == 0, session.output
    assert json.loads(session.output) == {"traces": [{"id": "trace-session"}], "session_id": "session-a"}
    assert forge_brain.calls == [
        ("admin_search_traces", (), {"tenant_id": "tenant-a", "hours": 6, "limit": 7}),
        ("close", (), {}),
        ("get_session_traces", ("session-a",), {"tenant_id": "tenant-a"}),
        ("close", (), {}),
    ]


def test_forge_memory_json_shapes_tenant_request(forge_brain: _ForgeBrain) -> None:
    result = _invoke(["forge", "memory", "--tenant", "tenant-a", "--token-file", "-", "--json"])

    assert result.exit_code == 0, result.output
    assert json.loads(result.output) == {"layer_stats": {"short_term": 2}}
    assert forge_brain.calls == [("admin_get_memory_layer_stats", (), {"tenant_id": "tenant-a"}), ("close", (), {})]


def test_forge_conversations_json_shapes_tenant_user_limit_request(forge_brain: _ForgeBrain) -> None:
    result = _invoke(
        [
            "forge",
            "conversations",
            "--tenant",
            "tenant-a",
            "--user",
            "user-a",
            "--limit",
            "8",
            "--token-file",
            "-",
            "--json",
        ]
    )

    assert result.exit_code == 0, result.output
    assert json.loads(result.output) == [{"id": "conversation-1"}]
    assert forge_brain.calls == [
        (
            "query_conversation_history",
            (),
            {"tenant_id": "tenant-a", "projection": "recent", "user_id": "user-a", "limit": 8},
        ),
        ("close", (), {}),
    ]


def test_forge_status_terminal_projects_remote_result(forge_brain: _ForgeBrain) -> None:
    result = _invoke(["forge", "status", "--url", "brain.test:50151", "--token-file", "-"])

    assert result.exit_code == 0, result.output
    assert "Forge Status" in result.output
    assert "brain.test:50151" in result.output
    assert "tenant-a" not in result.output
    assert "3" in result.output


def test_forge_status_propagates_remote_error_without_terminal_output(forge_brain: _ForgeBrain) -> None:
    forge_brain.fail_status = True

    result = _invoke(["forge", "status", "--token-file", "-"])

    assert result.exit_code != 0
    assert result.exception is not None
    assert "remote forge unavailable" in str(result.exception)
    assert result.output == ""
    assert forge_brain.calls == [("list_tenants", (), {}), ("close", (), {})]
