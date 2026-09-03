"""Logging: safe preview, secret redaction, and fail-closed formatted emission."""

from __future__ import annotations

import logging
from collections.abc import Generator, Mapping
from contextlib import contextmanager
from pathlib import Path
from uuid import uuid4

import pytest
from contextunity.core import (
    ContextUnit,
    LogLevel,
    SharedConfig,
    get_contextunit_logger,
    redact_secrets,
    safe_preview,
    setup_logging,
)
from contextunity.core.config import reset_core_config
from contextunity.core.narrowing import as_str
from contextunity.core.parsing import json_dumps, json_loads
from contextunity.core.types import JsonDict, is_json_dict, is_object_dict

pytestmark = pytest.mark.unit

_SK_TOKEN = "sk-" + ("a" * 32)
_HEX_KEY = "ab" * 16
_BEARER_TOKEN = "abc123def456"
_BEARER_SCHEME = "Bearer"
_CUSTOM_SECRET = "hunter2"
_PASSWORD_LEAK = 'password: "secret123"'
_BEARER_LEAK = f"Authorization: {_BEARER_SCHEME} {_BEARER_TOKEN}"
_API_KEY_LEAK = f"api_key: {_SK_TOKEN}"
_HEX_LEAK = f"token: {_HEX_KEY}"
_CUSTOM_PASSWORD_LEAK = f"password: {_CUSTOM_SECRET}"
_BENIGN = "This is a normal message without secrets"


@contextmanager
def _restore_root_logger() -> Generator[None]:
    root = logging.getLogger()
    original_level = root.level
    original_handlers = root.handlers[:]
    try:
        yield
    finally:
        root.setLevel(original_level)
        root.handlers = original_handlers


def _compose_core_config(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    for name in (
        "LOG_LEVEL",
        "REDIS_ENABLED",
        "REDIS_URL",
        "SERVICE_NAME",
        "SERVICE_VERSION",
        "CU_CONFIG_DIR",
        "CONTEXTUNITY_CONFIG_DIR",
        "CU_CORE_CONFIG_FILE",
    ):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.chdir(tmp_path)
    (tmp_path / ".env").write_text("", encoding="utf-8")
    (tmp_path / "core.yml").write_text("log_level: ERROR\n", encoding="utf-8")


def _json_object(value: object) -> JsonDict:
    if not is_json_dict(value):
        raise AssertionError("expected JSON object")
    return value


def _extra_mapping(bound: Mapping[str, object]) -> Mapping[str, object]:
    extra_obj = bound.get("extra")
    if not is_object_dict(extra_obj):
        raise AssertionError("adapter extra must be a mapping")
    return extra_obj


@pytest.mark.parametrize(
    ("value", "limit", "expected"),
    [
        (None, 200, ""),
        ("hello", 200, "hello"),
        ("hello\n\tworld  test", 200, "hello world test"),
        ("a" * 300, 100, ("a" * 99) + "\u2026"),
        ({"key": "value"}, 200, json_dumps({"key": "value"}, ensure_ascii=False, default=str)),
        ([1, 2, "test"], 200, json_dumps([1, 2, "test"], ensure_ascii=False, default=str)),
    ],
    ids=["none", "string", "whitespace", "truncation", "dict", "list"],
)
def test_safe_preview_collapses_whitespace_and_truncates(
    value: object,
    limit: int,
    expected: str,
) -> None:
    assert safe_preview(value, limit=limit) == expected


@pytest.mark.parametrize(
    ("text", "replacement", "exact", "forbidden"),
    [
        (_PASSWORD_LEAK, "[REDACTED]", False, "secret123"),
        (_API_KEY_LEAK, "[REDACTED]", False, _SK_TOKEN),
        (_BEARER_LEAK, "[REDACTED]", False, _BEARER_TOKEN),
        (_HEX_LEAK, "[REDACTED]", False, _HEX_KEY),
        (_CUSTOM_PASSWORD_LEAK, "[HIDDEN]", False, _CUSTOM_SECRET),
        (_BENIGN, "[REDACTED]", True, ""),
    ],
    ids=["password", "api-key", "bearer", "hex", "custom-replacement", "unchanged"],
)
def test_redact_secrets_strips_credential_material(
    text: str,
    replacement: str,
    exact: bool,
    forbidden: str,
) -> None:
    result = redact_secrets(text, replacement=replacement)
    if exact:
        assert result == text
        return
    assert forbidden in text
    assert replacement in result
    assert forbidden not in result


def test_setup_logging_applies_shared_config_log_level() -> None:
    with _restore_root_logger():
        setup_logging(config=SharedConfig(log_level=LogLevel.DEBUG), json_format=False)
        assert logging.getLogger().level == logging.DEBUG


def test_setup_logging_applies_env_log_level(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    _compose_core_config(monkeypatch, tmp_path)
    monkeypatch.setenv("LOG_LEVEL", "WARNING")
    reset_core_config()
    try:
        with _restore_root_logger():
            setup_logging(json_format=False)
            assert logging.getLogger().level == logging.WARNING
    finally:
        reset_core_config()


@pytest.mark.parametrize("json_format", [True, False], ids=["json", "plain"])
def test_emitted_logs_redact_secrets_and_bind_trace_context(
    json_format: bool,
    capsys: pytest.CaptureFixture[str],
) -> None:
    trace_id = uuid4()
    unit_id = uuid4()
    with _restore_root_logger():
        setup_logging(config=SharedConfig(log_level=LogLevel.INFO), json_format=json_format)
        logger = get_contextunit_logger("cu.logging.probe", trace_id=trace_id, unit_id=unit_id)
        logger.info(_PASSWORD_LEAK, extra={"note": _PASSWORD_LEAK})
        stderr_output = capsys.readouterr().err.strip()
    assert "secret123" not in stderr_output
    assert "[REDACTED]" in stderr_output
    assert str(trace_id) in stderr_output

    if json_format:
        payload = _json_object(json_loads(stderr_output))
        assert as_str(payload["level"]) == "INFO"
        assert as_str(payload["logger"]) == "cu.logging.probe"
        assert as_str(payload["trace_id"]) == str(trace_id)
        assert as_str(payload["unit_id"]) == str(unit_id)
        assert "secret123" not in as_str(payload["message"])
        assert "[REDACTED]" in as_str(payload["message"])
        assert "secret123" not in as_str(payload["note"])
        assert "[REDACTED]" in as_str(payload["note"])
    else:
        assert not stderr_output.lstrip().startswith("{")
        assert str(unit_id) not in stderr_output


def test_logger_adapter_binds_contextunit_ids() -> None:
    unit = ContextUnit(payload={"test": "data"})
    adapter = get_contextunit_logger("cu.logging.probe")
    kwargs: dict[str, object] = {"unit": unit}
    _, bound = adapter.process("Processing unit", kwargs)
    extra = _extra_mapping(bound)
    assert extra["trace_id"] == unit.trace_id
    assert extra["unit_id"] == unit.unit_id
