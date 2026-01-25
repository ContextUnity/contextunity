import grpc
import os
from typing import Optional
from contextcore import (
    context_unit_pb2,
    brain_pb2_grpc,
    worker_pb2_grpc,
    ContextUnit,
    ContextToken,
)


class BrainClient:
    def __init__(self, host=None, token: Optional[ContextToken] = None):
        self.host = host or os.getenv("CONTEXT_BRAIN_URL", "localhost:50051")
        self.channel = grpc.insecure_channel(self.host)
        self.stub = brain_pb2_grpc.BrainServiceStub(self.channel)
        self.token = token

    def query_memory(self, unit: ContextUnit, token: Optional[ContextToken] = None):
        """Streams semantic search results from Brain memory.

        Args:
            unit: ContextUnit with query payload
            token: Optional ContextToken for authorization (uses instance token if not provided)
        """
        # Validate token against unit security scopes if present
        auth_token = token or self.token
        if auth_token and unit.security:
            scopes = unit.security
            if scopes.read and not auth_token.can_read(scopes):
                raise PermissionError(
                    f"Token lacks read permission for unit scopes: {scopes.read}"
                )

        # Set token_id in payload for audit trail
        if auth_token and auth_token.token_id:
            if unit.payload is None:
                unit.payload = {}
            unit.payload["token_id"] = auth_token.token_id

        unit_pb = unit.to_protobuf(context_unit_pb2)
        for response_pb in self.stub.QueryMemory(unit_pb):
            yield ContextUnit.from_protobuf(response_pb)

    def upsert_taxonomy(self, unit: ContextUnit, token: Optional[ContextToken] = None):
        """Upsert taxonomy entry to Brain.

        Args:
            unit: ContextUnit with taxonomy data
            token: Optional ContextToken for authorization
        """
        auth_token = token or self.token
        if auth_token and unit.security:
            scopes = unit.security
            if scopes.write and not auth_token.can_write(scopes):
                raise PermissionError(
                    f"Token lacks write permission for unit scopes: {scopes.write}"
                )

        if auth_token and auth_token.token_id:
            if unit.payload is None:
                unit.payload = {}
            unit.payload["token_id"] = auth_token.token_id

        unit_pb = unit.to_protobuf(context_unit_pb2)
        return self.stub.UpsertTaxonomy(unit_pb)

    def get_taxonomy(self, unit: ContextUnit, token: Optional[ContextToken] = None):
        """Fetch taxonomy entries from Brain.

        Args:
            unit: ContextUnit with taxonomy query
            token: Optional ContextToken for authorization
        """
        auth_token = token or self.token
        if auth_token and (unit.security.read or unit.security.write):
            if not auth_token.can_read(unit.security):
                raise PermissionError(
                    f"Token lacks read permission for unit scopes: {unit.security.read}"
                )

        if auth_token and auth_token.token_id:
            if unit.payload is None:
                unit.payload = {}
            unit.payload["token_id"] = auth_token.token_id

        unit_pb = unit.to_protobuf(context_unit_pb2)
        for res in self.stub.GetTaxonomy(unit_pb):
            yield ContextUnit.from_protobuf(res)


class WorkerClient:
    def __init__(self, host=None, token: Optional[ContextToken] = None):
        self.host = host or os.getenv("CONTEXT_WORKER_URL", "localhost:50052")
        self.channel = grpc.insecure_channel(self.host)
        self.stub = worker_pb2_grpc.WorkerServiceStub(self.channel)
        self.token = token

    def start_workflow(
        self, unit: ContextUnit, token: Optional[ContextToken] = None
    ) -> ContextUnit:
        """Triggers a durable workflow in ContextWorker.

        Args:
            unit: ContextUnit with workflow data
            token: Optional ContextToken for authorization (uses instance token if not provided)
        """
        auth_token = token or self.token
        if auth_token and unit.security:
            scopes = unit.security
            if scopes.write and not auth_token.can_write(scopes):
                raise PermissionError(
                    f"Token lacks write permission for unit scopes: {scopes.write}"
                )

        if auth_token and auth_token.token_id:
            if unit.payload is None:
                unit.payload = {}
            unit.payload["token_id"] = auth_token.token_id

        unit_pb = unit.to_protobuf(context_unit_pb2)
        response_pb = self.stub.StartWorkflow(unit_pb)
        return ContextUnit.from_protobuf(response_pb)
