"""Shared fault taxonomy: classify, Q-penalty, and DLQ-0 envelope composition."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

import grpc
import pytest
from contextunity.core.dlq import LocalFileDlqWriter
from contextunity.core.exceptions import ContextUnityError, SecurityError
from contextunity.core.faults import (
    AGENT_FAULT,
    FAULT_CLASSES,
    INFRA_FAULT,
    POLICY_FAULT,
    REFERENCE_FAULT,
    UPSTREAM_FAULT,
    FaultClass,
    classify_exception,
    fault_event,
    is_fault_class,
    penalizes_agent_q,
)
from contextunity.core.grpc_errors import get_grpc_status_code
from contextunity.core.passbyref import ReferenceExpiredError
from contextunity.core.types import JsonDict, is_json_dict
from pydantic import BaseModel, ValidationError


class _StrictModel(BaseModel):
    n: int


class _HttpStatusError(Exception):
    """HTTP client error with ``status_code`` on the exception."""

    def __init__(self, status_code: int) -> None:
        super().__init__(f"HTTP {status_code}")
        self.status_code = status_code


class _HttpResponse:
    def __init__(self, status_code: int) -> None:
        self.status_code = status_code


class _HttpNestedStatusError(Exception):
    """HTTP client error with ``response.status_code`` only."""

    def __init__(self, status_code: int) -> None:
        super().__init__(f"HTTP {status_code}")
        self.response = _HttpResponse(status_code)


class _DeclaredPolicyFault(Exception):
    """Structural ``fault_class`` without importing a downstream service type."""

    fault_class: str = POLICY_FAULT


class _InvalidDeclaredFault(Exception):
    """Declared ``fault_class`` that is not one of the five public values."""

    fault_class: str = "not_a_class"


class _TimeoutWithStringStatus(TimeoutError):
    """Infra timeout whose duck-typed status is a non-int and must be ignored."""

    def __init__(self) -> None:
        super().__init__("connection timed out")
        self.status_code = "429"


class _UnclassifiedError(Exception):
    pass


def _pydantic_validation_error() -> ValidationError:
    with pytest.raises(ValidationError) as captured:
        _StrictModel.model_validate({"n": "not-an-int"})
    return captured.value


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        *((member, True) for member in FAULT_CLASSES),
        ("bogus", False),
        (None, False),
        (42, False),
    ],
)
def test_is_fault_class(value: object, expected: bool) -> None:
    assert FAULT_CLASSES == (
        AGENT_FAULT,
        INFRA_FAULT,
        UPSTREAM_FAULT,
        POLICY_FAULT,
        REFERENCE_FAULT,
    )
    assert set(FAULT_CLASSES) == {
        "agent_fault",
        "infra_fault",
        "upstream_fault",
        "policy_fault",
        "reference_fault",
    }
    assert is_fault_class(value) is expected


@pytest.mark.parametrize(
    ("fault_class", "expected"),
    [
        (AGENT_FAULT, True),
        (INFRA_FAULT, False),
        (UPSTREAM_FAULT, False),
        (POLICY_FAULT, False),
        (REFERENCE_FAULT, False),
        (None, False),
    ],
)
def test_only_agent_fault_penalizes(fault_class: FaultClass | None, expected: bool) -> None:
    assert penalizes_agent_q(fault_class) is expected


@pytest.mark.parametrize(
    ("factory", "expected"),
    [
        pytest.param(_pydantic_validation_error, AGENT_FAULT, id="pydantic-validation"),
        pytest.param(lambda: TimeoutError("connection timed out"), INFRA_FAULT, id="db-timeout"),
        pytest.param(lambda: _HttpStatusError(429), UPSTREAM_FAULT, id="http-429"),
        pytest.param(lambda: _HttpStatusError(500), UPSTREAM_FAULT, id="http-500"),
        pytest.param(lambda: _HttpStatusError(503), UPSTREAM_FAULT, id="http-503"),
        pytest.param(lambda: _HttpStatusError(401), POLICY_FAULT, id="http-401"),
        pytest.param(lambda: _HttpStatusError(403), POLICY_FAULT, id="http-403"),
        pytest.param(lambda: _HttpStatusError(400), AGENT_FAULT, id="http-400-unmapped"),
        pytest.param(lambda: _HttpNestedStatusError(429), UPSTREAM_FAULT, id="nested-429"),
        pytest.param(lambda: _HttpNestedStatusError(403), POLICY_FAULT, id="nested-403"),
        pytest.param(_DeclaredPolicyFault, POLICY_FAULT, id="declared-fault-class"),
        pytest.param(_InvalidDeclaredFault, AGENT_FAULT, id="invalid-declared-fault-class"),
        pytest.param(_TimeoutWithStringStatus, INFRA_FAULT, id="non-int-status-ignored"),
        pytest.param(lambda: PermissionError("denied"), POLICY_FAULT, id="permission-error"),
        pytest.param(
            lambda: SecurityError("Tenant access denied: _doc"),
            POLICY_FAULT,
            id="security-error",
        ),
        pytest.param(
            lambda: ReferenceExpiredError("ref expired", ref_kind="blackboard"),
            REFERENCE_FAULT,
            id="expired-ref",
        ),
        pytest.param(lambda: ConnectionError("db unreachable"), INFRA_FAULT, id="connection-error"),
        pytest.param(lambda: ConnectionRefusedError("refused"), INFRA_FAULT, id="connection-refused"),
        pytest.param(lambda: FileNotFoundError("missing"), INFRA_FAULT, id="file-not-found"),
        pytest.param(lambda: MemoryError("oom"), INFRA_FAULT, id="memory-error"),
        pytest.param(lambda: OSError("disk full"), INFRA_FAULT, id="os-error"),
        pytest.param(lambda: ValueError("bad input"), AGENT_FAULT, id="value-error"),
        pytest.param(lambda: TypeError("wrong type"), AGENT_FAULT, id="type-error"),
        pytest.param(lambda: _UnclassifiedError("???"), AGENT_FAULT, id="unknown-defaults-agent"),
    ],
)
def test_classify_exception_maps_observable_fault_class(
    factory: Callable[[], BaseException],
    expected: FaultClass,
) -> None:
    assert classify_exception(factory()) == expected


def test_shield_validation_error_is_invalid_argument() -> None:
    error = ContextUnityError(code="SHIELD_VALIDATION_ERROR")
    assert get_grpc_status_code(error) is grpc.StatusCode.INVALID_ARGUMENT


@pytest.mark.parametrize(
    ("code", "status"),
    [
        ("SHIELD_NOT_FOUND", grpc.StatusCode.NOT_FOUND),
        ("SHIELD_UNAUTHENTICATED", grpc.StatusCode.UNAUTHENTICATED),
        ("SHIELD_UNAVAILABLE", grpc.StatusCode.UNAVAILABLE),
        ("SHIELD_POLICY_ERROR", grpc.StatusCode.FAILED_PRECONDITION),
    ],
)
def test_shield_error_codes_map_to_grpc_status(code: str, status: grpc.StatusCode) -> None:
    assert get_grpc_status_code(ContextUnityError(code=code)) is status


_ENVELOPE_KEYS = {
    "event_type",
    "fault_class",
    "tenant_id",
    "graph_run_id",
    "node_id",
    "synapse_id",
    "ref_kind",
    "ref_id",
    "content_hash",
    "error_code",
    "retryable",
    "provenance",
    "ts",
    "service",
    "component",
    "phase",
    "metadata",
}


def test_shape_matches_envelope() -> None:
    event = fault_event(
        ValueError("bad tool output"),
        event_type="brain.synapse.record.failed",
        error_code="synapse.validation_failed",
        tenant_id="acme_backend",
        graph_run_id="run-123",
        node_id="planner_1",
        synapse_id="syn-9",
        ref_kind="blackboard",
        ref_id="bb-1",
        content_hash="sha256:abc",
        provenance=["router.compiler", "brain.synapse"],
        service="ContextBrain",
        component="synapses",
        phase=2,
        metadata={"model_id": "gpt-x", "tool_binding": "platform:search"},
    )
    assert is_json_dict(event)
    assert set(event) == _ENVELOPE_KEYS
    assert event["event_type"] == "brain.synapse.record.failed"
    assert event["fault_class"] == AGENT_FAULT
    assert event["tenant_id"] == "acme_backend"
    assert event["graph_run_id"] == "run-123"
    assert event["node_id"] == "planner_1"
    assert event["synapse_id"] == "syn-9"
    assert event["ref_kind"] == "blackboard"
    assert event["ref_id"] == "bb-1"
    assert event["content_hash"] == "sha256:abc"
    assert event["error_code"] == "synapse.validation_failed"
    assert event["retryable"] is False
    assert event["provenance"] == ["router.compiler", "brain.synapse"]
    assert event["service"] == "ContextBrain"
    assert event["component"] == "synapses"
    assert event["phase"] == 2
    assert event["metadata"] == {"model_id": "gpt-x", "tool_binding": "platform:search"}
    timestamp = event["ts"]
    assert isinstance(timestamp, str) and timestamp

    defaults = fault_event(ValueError("x"), event_type="x.failed", error_code="x.error")
    assert set(defaults) == _ENVELOPE_KEYS
    assert defaults["tenant_id"] is None
    assert defaults["graph_run_id"] is None
    assert defaults["node_id"] is None
    assert defaults["synapse_id"] is None
    assert defaults["ref_kind"] is None
    assert defaults["ref_id"] is None
    assert defaults["content_hash"] is None
    assert defaults["retryable"] is False
    assert defaults["provenance"] == []
    assert defaults["service"] is None
    assert defaults["component"] is None
    assert defaults["phase"] is None
    assert defaults["metadata"] == {}


def test_explicit_fault_class_overrides_classification() -> None:
    event = fault_event(
        ConnectionError("federated handler unreachable"),
        event_type="router.federated.tool_failed",
        error_code="federated.unavailable",
        fault_class=UPSTREAM_FAULT,
        retryable=True,
    )
    assert event["fault_class"] == UPSTREAM_FAULT
    assert event["retryable"] is True


@pytest.mark.asyncio
async def test_fault_event_is_replayable_via_local_file_dlq_writer(tmp_path: Path) -> None:
    writer = LocalFileDlqWriter(tmp_path / "dlq0.jsonl")
    event: JsonDict = fault_event(
        TimeoutError("db connection timed out"),
        event_type="brain.synapse.record.failed",
        error_code="infra.db_timeout",
        tenant_id="acme_backend",
        graph_run_id="run-123",
        retryable=True,
    )

    await writer.write(event)
    replayed = [item async for item in writer.replay()]

    assert replayed == [event]
    assert replayed[0]["fault_class"] == INFRA_FAULT
    assert replayed[0]["retryable"] is True
