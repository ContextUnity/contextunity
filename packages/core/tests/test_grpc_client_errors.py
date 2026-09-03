"""Public client-side gRPC error mapping through ``wrap_client_error``."""

from __future__ import annotations

import grpc
import pytest
from contextunity.core.exceptions import PlatformServiceError
from contextunity.core.grpc_client_errors import (
    grpc_upstream_error_code,
    humanize_grpc_client_error,
    wrap_client_error,
)

pytestmark = pytest.mark.unit


class _ClientRpcError(grpc.RpcError):
    """``grpc.RpcError`` implementing the code/details surface the mapper reads."""

    def __init__(self, *, code: grpc.StatusCode, details: str) -> None:
        super().__init__(details)
        self.status = code
        self.detail_text = details

    def code(self) -> grpc.StatusCode:
        return self.status

    def details(self) -> str:
        return self.detail_text


class _KeyedMetadata:
    def __init__(self, key: object, value: object) -> None:
        self.key = key
        self.value = value


class _TrailingError(Exception):
    def __init__(self, metadata: object) -> None:
        self.metadata = metadata

    def trailing_metadata(self) -> object:
        return self.metadata


class _PlainError(Exception):
    def __str__(self) -> str:
        return "transport closed"


def test_wrap_client_error_maps_rpc_error_to_platform_service_error() -> None:
    """RpcError becomes PlatformServiceError with humanized text and upstream fields."""
    rpc = _ClientRpcError(code=grpc.StatusCode.NOT_FOUND, details="cell missing")
    with pytest.raises(PlatformServiceError) as caught:
        with wrap_client_error("Brain", "GetCell"):
            raise rpc
    err = caught.value
    assert err.code == "PLATFORM_SERVICE_ERROR"
    assert err.message == "Brain GetCell failed (NOT_FOUND): cell missing"
    assert err.details["upstream_error_code"] is None
    assert err.details["upstream_service"] == "Brain"
    assert err.details["upstream_rpc"] == "GetCell"
    assert err.__cause__ is rpc


def test_wrap_client_error_passes_through_non_rpc_errors() -> None:
    """Non-RpcError failures are not remapped to PlatformServiceError."""
    with pytest.raises(ValueError, match="bad payload") as caught:
        with wrap_client_error("Brain", "GetCell"):
            raise ValueError("bad payload")
    assert not isinstance(caught.value, PlatformServiceError)
    assert not isinstance(caught.value, grpc.RpcError)


def test_wrap_client_error_redacts_nested_aio_rpc_error_dump() -> None:
    """Nested AioRpcError repr dumps are not forwarded to the client message."""
    nested = (
        "Unexpected RuntimeError: lookup failed: <AioRpcError of RPC that terminated with:\n"
        "\tstatus = StatusCode.NOT_FOUND\n"
        '\tdetails = "cell missing"\n'
        ">"
    )
    rpc = _ClientRpcError(code=grpc.StatusCode.NOT_FOUND, details=nested)
    with pytest.raises(PlatformServiceError) as caught:
        with wrap_client_error("Brain", "GetCell"):
            raise rpc
    message = caught.value.message
    assert message == "Brain GetCell failed (NOT_FOUND): lookup failed: cell missing"
    assert "<AioRpcError" not in message
    assert "status = StatusCode" not in message


def test_grpc_upstream_error_code_reads_pair_and_object_metadata() -> None:
    """Pair and object-shaped trailing items expose the stable ``error-code`` value."""
    pair = _TrailingError((("error-code", "BRAIN_NOT_FOUND"),))
    keyed = _TrailingError((_KeyedMetadata("error-code", "BRAIN_NOT_FOUND"),))
    assert grpc_upstream_error_code(pair) == "BRAIN_NOT_FOUND"
    assert grpc_upstream_error_code(keyed) == "BRAIN_NOT_FOUND"


@pytest.mark.parametrize(
    "exc",
    [
        Exception("no metadata"),
        _TrailingError(None),
        _TrailingError((("retry-info", "1"),)),
        _TrailingError((("error-code", ""),)),
        _TrailingError((("error-code", 7),)),
        _TrailingError((_KeyedMetadata("error-code", None),)),
    ],
    ids=[
        "missing_trailing",
        "none_metadata",
        "other_key",
        "empty_string",
        "non_string_pair",
        "non_string_object",
    ],
)
def test_grpc_upstream_error_code_rejects_malformed_metadata(exc: Exception) -> None:
    """Absent or non-string ``error-code`` metadata does not invent a code."""
    assert grpc_upstream_error_code(exc) is None


def test_humanize_grpc_client_error_unknown_code_without_details() -> None:
    """Missing details and status name fall back to UNKNOWN plus ``str(exc)``."""
    message = humanize_grpc_client_error(_PlainError(), service="Router", rpc_name="ExecuteAgent")
    assert message == "Router ExecuteAgent failed (UNKNOWN): transport closed"
