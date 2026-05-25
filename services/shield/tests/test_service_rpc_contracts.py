from __future__ import annotations

from unittest.mock import MagicMock

import grpc
import pytest
from contextunity.shield.service.shield_service import ShieldService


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

    context = MagicMock()
    context.abort.side_effect = grpc.RpcError("abort")

    with pytest.raises(grpc.RpcError):
        await service.IssueSessionToken(object(), context)

    context.abort.assert_called_once()
    args, kwargs = context.abort.call_args
    assert args[0] == grpc.StatusCode.FAILED_PRECONDITION
    assert "decryption failed" in args[1]
