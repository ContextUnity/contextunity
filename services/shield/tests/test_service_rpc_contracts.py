from __future__ import annotations

from unittest.mock import MagicMock

import grpc
import pytest
from contextunity.core.types import GrpcServicerContext
from contextunity.shield.service.shield_service import ShieldService


class _GrpcTestContext:
    """Minimal gRPC context for ``@grpc_error_handler`` tests."""

    def __init__(self) -> None:
        self.code: object | None = None
        self.details: str | None = None
        self.trailing: tuple[tuple[str, str], ...] = ()

    def set_trailing_metadata(self, metadata: tuple[tuple[str, str], ...]) -> None:
        self.trailing = metadata

    async def abort(self, code: object, details: str) -> None:
        self.code = code
        self.details = details
        raise grpc.RpcError("abort")

    def set_code(self, code: object) -> None:
        self.code = code

    def set_details(self, details: str) -> None:
        self.details = details

    def invocation_metadata(self) -> tuple[tuple[str, str | bytes], ...]:
        return ()


assert isinstance(_GrpcTestContext(), GrpcServicerContext)


@pytest.mark.asyncio
async def test_encrypt_rpc_aborts_unimplemented():
    service = ShieldService.__new__(ShieldService)
    context = MagicMock()
    context.abort.side_effect = grpc.RpcError("abort")

    with pytest.raises(grpc.RpcError):
        await service.Encrypt(object(), context)

    context.abort.assert_called_once_with(
        grpc.StatusCode.UNIMPLEMENTED,
        "Encrypt RPC is not implemented",
    )


@pytest.mark.asyncio
async def test_decrypt_rpc_aborts_unimplemented():
    service = ShieldService.__new__(ShieldService)
    context = MagicMock()
    context.abort.side_effect = grpc.RpcError("abort")

    with pytest.raises(grpc.RpcError):
        await service.Decrypt(object(), context)

    context.abort.assert_called_once_with(
        grpc.StatusCode.UNIMPLEMENTED,
        "Decrypt RPC is not implemented",
    )


@pytest.mark.asyncio
async def test_shield_decryption_error_aborts_failed_precondition():
    from contextunity.core.exceptions import ShieldDecryptionError

    service = ShieldService.__new__(ShieldService)
    service._pki = MagicMock()
    service._pki.issue_session_token.side_effect = ShieldDecryptionError("decryption failed")

    context = _GrpcTestContext()

    with pytest.raises(grpc.RpcError):
        await service.IssueSessionToken(object(), context)

    assert context.code == grpc.StatusCode.FAILED_PRECONDITION
    assert context.details is not None
    assert "decryption failed" in context.details
