"""Base service client — shared infrastructure for all ContextUnity gRPC clients.
Eliminates the duplicated ``_ensure_protos`` / ``__init__`` / ``_get_metadata``
boilerplate across Shield, Zero, Worker, and Brain clients.
Each concrete client sets class-level attributes to declare which service
it connects to, and inherits all connection lifecycle management.
"""

from __future__ import annotations

import types
from typing import TYPE_CHECKING, Any, ClassVar

from contextunity.core.grpc_client_errors import wrap_client_error
from contextunity.core.logging import get_contextunit_logger

from ..contextunit import ContextUnit

if TYPE_CHECKING:
    from contextunity.core import ContextToken
    from contextunity.core.sdk.types import TokenProviderFactory

logger = get_contextunit_logger(__name__)

# Cache of lazily-loaded proto modules, keyed by service name.
# Avoids module-level globals scattered across every client file.
_proto_cache: dict[str, tuple[types.ModuleType, types.ModuleType]] = {}


def _load_protos(service_name: str) -> tuple[types.ModuleType, types.ModuleType]:
    """Lazy-load ``contextunit_pb2`` and ``<service>_pb2_grpc`` for a service.

    Results are cached so that repeated calls (e.g. creating multiple
    client instances) don't re-import.

    Args:
        service_name: One of "brain", "router", "shield", "worker".

    Returns:
        (contextunit_pb2, <service>_pb2_grpc) module tuple.

    Raises:
        ImportError: If the generated proto stubs are not available.
    """
    if service_name in _proto_cache:
        return _proto_cache[service_name]

    try:
        from contextunity.core import contextunit_pb2 as cu_pb2

        grpc_module = __import__(
            f"contextunity.core.{service_name}_pb2_grpc",
            fromlist=[f"{service_name}_pb2_grpc"],
        )
    except ImportError as exc:
        raise ImportError(f"{service_name.title()} gRPC protos not available") from exc

    _proto_cache[service_name] = (cu_pb2, grpc_module)
    return cu_pb2, grpc_module


class BaseServiceClient:
    """Shared base for all ContextUnity gRPC service clients.

    Subclasses declare their service identity via class variables:

    - ``_service_name``: Service identifier (e.g. ``"shield"``).
    - ``_default_port``: Fallback port for discovery (e.g. ``"50054"``).
    - ``_config_url_attr``: Attribute on ``SharedConfig`` holding the URL
      (e.g. ``"shield_url"``).
    - ``_stub_class_name``: Name of the gRPC stub class on the loaded
      ``<service>_pb2_grpc`` module (e.g. ``"ShieldServiceStub"``).
    """

    _service_name: ClassVar[str]
    _default_port: ClassVar[str]
    _config_url_attr: ClassVar[str]
    _stub_class_name: ClassVar[str]

    def __init__(
        self,
        host: str | None = None,
        token: ContextToken | TokenProviderFactory | None = None,
        tenant_id: str | None = None,
    ) -> None:
        """Initialize a new instance of BaseServiceClient.

        Args:
            host (str | None): The host address of the service.
            token (ContextToken | TokenProviderFactory | None): The security token for authentication.
            tenant_id (str | None): The tenant id parameter.
        """
        from contextunity.core.config import get_core_config
        from contextunity.core.discovery import resolve_service_endpoint
        from contextunity.core.grpc_utils import create_channel
        from contextunity.core.sdk.identity import get_tenant_id

        self._cu_pb2, grpc_stub_module = _load_protos(self._service_name)

        config = get_core_config()
        t_id = tenant_id or get_tenant_id()
        configured_host = getattr(config, self._config_url_attr, "") or ""

        self.host = host or resolve_service_endpoint(
            self._service_name,
            configured_host=configured_host,
            default_host=f"localhost:{self._default_port}",
            tenant_id=t_id,
        )

        # Token resolution — supports ContextToken instance or factory callable
        from contextunity.core.tokens import ContextToken as _CT

        self._token: ContextToken | None = None
        self._token_factory: TokenProviderFactory | None = None
        if isinstance(token, _CT):
            self._token = token
        elif token is not None:
            self._token_factory = token

        self.channel = create_channel(self.host)
        stub_cls = getattr(grpc_stub_module, self._stub_class_name)
        self._stub = stub_cls(self.channel)

    def _get_metadata(self) -> list[tuple[str, str]]:
        """Build gRPC metadata with signed token for requests.

        Returns:
            list[tuple[str, str]]: A list of list[tuple[str, str]].
        """
        from contextunity.core import create_grpc_metadata_with_token
        from contextunity.core.signing import get_signing_backend

        if self._token_factory is not None:
            resolved = self._token_factory()
        else:
            resolved = self._token

        if isinstance(resolved, str):
            return [("authorization", f"Bearer {resolved}")]

        backend = get_signing_backend()
        return create_grpc_metadata_with_token(resolved, backend=backend)

    async def _call(
        self,
        rpc_name: str,
        payload: dict[str, object],
    ) -> dict[str, Any]:
        """Dispatch a unary gRPC call using the ContextUnit protocol.

        Args:
            rpc_name (str): The rpc name parameter.
            payload (dict[str, object]): The payload dictionary to process.

        Returns:
            dict[str, object]: A dictionary containing the results.
        """
        unit = ContextUnit(
            payload=payload,
            provenance=[f"sdk:{self._service_name}_client:{rpc_name.lower()}"],
        )
        req = unit.to_protobuf(self._cu_pb2)
        rpc_method = getattr(self._stub, rpc_name)
        with wrap_client_error(self._service_name.title(), rpc_name):
            response_pb = await rpc_method(req, metadata=self._get_metadata())
        return dict(ContextUnit.from_protobuf(response_pb).payload)

    async def close(self) -> None:
        """Close the underlying gRPC channel."""
        if self.channel:
            await self.channel.close()

    async def __aenter__(self):
        """aenter  ."""
        return self

    async def __aexit__(self, exc_type, exc_val, exc_tb):
        """aexit  .

        Args:
            exc_type (Any): The exc type parameter.
            exc_val (Any): The exc val parameter.
            exc_tb (Any): The exc tb parameter.
        """
        await self.close()


__all__ = ["BaseServiceClient", "_load_protos"]
