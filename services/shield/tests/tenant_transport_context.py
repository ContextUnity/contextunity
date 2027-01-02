from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from typing import NoReturn

import grpc
from contextunity.core import contextunit_pb2
from grpc.aio import Metadata, ServicerContext

ContextUnit = contextunit_pb2.ContextUnit


class AbortContext(ServicerContext[ContextUnit, ContextUnit]):
    """Minimal ``grpc.aio`` context for asserting RPC abort outcomes."""

    def __init__(self) -> None:
        self.aborted = False
        self._code = grpc.StatusCode.OK
        self._details = ""
        self._trailing_metadata = Metadata()

    async def abort(
        self,
        code: grpc.StatusCode,
        details: str = "",
        trailing_metadata: Metadata | Sequence[tuple[str, str | bytes]] = (),
    ) -> NoReturn:
        del trailing_metadata
        self.aborted = True
        self._code = code
        self._details = details
        raise grpc.RpcError(details)

    def auth_context(self) -> Mapping[str, Iterable[bytes]]:
        return {}

    def disable_next_message_compression(self) -> None:
        return None

    def invocation_metadata(self) -> Metadata | None:
        return Metadata()

    def peer(self) -> str:
        return ""

    def peer_identities(self) -> Iterable[bytes] | None:
        return None

    def peer_identity_key(self) -> str | None:
        return None

    async def read(self) -> ContextUnit:
        raise NotImplementedError

    async def send_initial_metadata(self, initial_metadata: Metadata | Sequence[tuple[str, str | bytes]]) -> None:
        del initial_metadata

    def code(self) -> grpc.StatusCode:
        return self._code

    def set_code(self, code: grpc.StatusCode) -> None:
        self._code = code

    def set_compression(self, compression: grpc.Compression) -> None:
        del compression

    def details(self) -> str:
        return self._details

    def set_details(self, details: str) -> None:
        self._details = details

    def set_trailing_metadata(self, trailing_metadata: Metadata | Sequence[tuple[str, str | bytes]]) -> None:
        is_metadata = isinstance(trailing_metadata, Metadata)
        self._trailing_metadata = trailing_metadata if is_metadata else Metadata(*trailing_metadata)

    def trailing_metadata(self) -> Metadata:
        return self._trailing_metadata

    async def write(self, message: ContextUnit) -> None:
        del message


class MetadataContext(AbortContext):
    """RPC context that carries the given request metadata."""

    def __init__(self, *metadata: tuple[str, str | bytes]) -> None:
        super().__init__()
        self._metadata = Metadata(*metadata)

    def invocation_metadata(self) -> Metadata | None:
        return self._metadata


def bearer_context(token: str) -> MetadataContext:
    """Return a context whose caller presents ``token`` as a bearer credential."""
    return MetadataContext(("authorization", f"Bearer {token}"))
