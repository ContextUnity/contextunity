"""Forge read-only client for the Router instance-local FaultSpool operator RPCs."""

from __future__ import annotations

from contextunity.core import contextunit_pb2
from contextunity.core.config import get_core_config
from contextunity.core.grpc_client_errors import wrap_client_error
from contextunity.core.grpc_utils import create_channel
from contextunity.core.router_pb2_grpc import RouterServiceStub
from contextunity.core.sdk.clients.router.fault_spool_models import (
    FaultSpoolOperatorRecord,
    FaultSpoolOperatorStatus,
)
from contextunity.core.sdk.contextunit import ContextUnit
from contextunity.core.sdk.payload import get_json_dict, get_json_dict_list
from contextunity.core.sdk.types import GrpcMetadata


class RouterFaultSpoolClient:
    """Forward Forge's operator bearer to Router read-only spool RPCs only."""

    def __init__(self, host: str | None = None) -> None:
        config = get_core_config()
        self._host = host or config.router_url or "localhost:50050"
        self._channel = create_channel(self._host, config=config)
        self._stub = RouterServiceStub(self._channel)

    def _metadata(self) -> GrpcMetadata:
        from contextunity.core.exceptions import ConfigurationError

        from contextunity.forge.auth.operator_bearer import resolve_operator_bearer_string

        bearer = resolve_operator_bearer_string()
        if not bearer:
            raise ConfigurationError(
                "Forge Router FaultSpool client requires CU_FORGE_BOOTSTRAP_BEARER",
                code="CONFIGURATION_ERROR",
            )
        return (("authorization", f"Bearer {bearer}"),)

    async def get_status(self) -> FaultSpoolOperatorStatus:
        """Read gate-aware tenant-free status from the configured Router instance."""
        unit = ContextUnit(payload={}, provenance=["forge:router_fault_spool_status"])
        with wrap_client_error("Router", "GetFaultSpoolStatus"):
            response_pb = await self._stub.GetFaultSpoolStatus(
                unit.to_protobuf(contextunit_pb2), metadata=self._metadata()
            )
        response = ContextUnit.from_protobuf(response_pb)
        return FaultSpoolOperatorStatus.model_validate(
            get_json_dict(response.payload, "fault_spool")
        )

    async def list_records(self, *, limit: int = 20) -> list[FaultSpoolOperatorRecord]:
        """Read bounded sanitized rows; Forge cannot replay or dispose records."""
        if limit < 1 or limit > 100:
            raise ValueError("fault spool limit must be between 1 and 100")
        unit = ContextUnit(
            payload={"limit": limit},
            provenance=["forge:router_fault_spool_records"],
        )
        with wrap_client_error("Router", "ListFaultSpoolRecords"):
            response_pb = await self._stub.ListFaultSpoolRecords(
                unit.to_protobuf(contextunit_pb2), metadata=self._metadata()
            )
        response = ContextUnit.from_protobuf(response_pb)
        return [
            FaultSpoolOperatorRecord.model_validate(record)
            for record in get_json_dict_list(response.payload, "records")
        ]

    async def close(self) -> None:
        """Close the owned gRPC channel."""
        await self._channel.close()

    async def __aenter__(self) -> "RouterFaultSpoolClient":
        return self

    async def __aexit__(self, exc_type: object, exc: object, traceback: object) -> None:
        await self.close()


__all__ = ["RouterFaultSpoolClient"]
