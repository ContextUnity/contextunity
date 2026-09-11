"""External SDK doubles for composed platform-tool runtime tests."""

from __future__ import annotations

from dataclasses import dataclass, field

from contextunity.core.engram_view import EngramViewIndex, EngramViewRequest
from contextunity.core.engrams import EngramRecord
from contextunity.core.search_cells import SearchScope
from contextunity.core.tokens import ContextToken
from contextunity.core.types import JsonDict


@dataclass
class PlatformSdkBoundary:
    """Record calls crossing the public Worker, Shield, and Brain SDK constructors."""

    brain_tenants: list[str] = field(default_factory=list)
    worker_tenants: list[str] = field(default_factory=list)
    shield_tenants: list[str] = field(default_factory=list)
    brain_tokens: list[ContextToken] = field(default_factory=list)
    worker_tokens: list[ContextToken] = field(default_factory=list)
    shield_tokens: list[ContextToken] = field(default_factory=list)
    brain_get_ids: list[str] = field(default_factory=list)
    brain_get_scopes: list[SearchScope] = field(default_factory=list)
    worker_calls: list[object] = field(default_factory=list)
    shield_calls: list[object] = field(default_factory=list)
    shield_response: JsonDict = field(default_factory=lambda: {"allowed": True, "blocked": False})
    brain_response: EngramRecord | None = None
    brain_responses: list[EngramRecord | None] = field(default_factory=list)

    def brain_client(self, *, tenant_id: str, token: ContextToken) -> BrainSdkFake:
        self.brain_tenants.append(tenant_id)
        self.brain_tokens.append(token)
        return BrainSdkFake(self)

    def worker_client(self, *, tenant_id: str, token: ContextToken) -> WorkerSdkFake:
        self.worker_tenants.append(tenant_id)
        self.worker_tokens.append(token)
        return WorkerSdkFake(self)

    def shield_client(self, *, tenant_id: str, token: ContextToken) -> ShieldSdkFake:
        self.shield_tenants.append(tenant_id)
        self.shield_tokens.append(token)
        return ShieldSdkFake(self)


@dataclass
class WorkerSdkFake:
    """External Worker SDK boundary with stable response shapes."""

    boundary: PlatformSdkBoundary

    async def start_workflow(
        self,
        *,
        workflow_type: str,
        task_queue: str,
        args: list[JsonDict],
        timeout_seconds: int,
        provenance: list[str],
    ) -> JsonDict:
        self.boundary.worker_calls.append(
            {
                "operation": "start_workflow",
                "workflow_type": workflow_type,
                "task_queue": task_queue,
                "args": args,
                "timeout_seconds": timeout_seconds,
                "provenance": provenance,
            }
        )
        return {"workflow_id": "wf-1", "status": "started"}

    async def get_task_status(self, *, workflow_id: str) -> JsonDict:
        self.boundary.worker_calls.append(
            {"operation": "get_task_status", "workflow_id": workflow_id}
        )
        return {"status": "running"}

    async def register_schedules(
        self,
        *,
        project_id: str,
        schedules: list[JsonDict],
        provenance: list[str],
    ) -> JsonDict:
        self.boundary.worker_calls.append(
            {
                "operation": "register_schedules",
                "project_id": project_id,
                "schedules": schedules,
                "provenance": provenance,
            }
        )
        return {"status": "ok", "registered_count": 1}

    async def execute_code(
        self,
        *,
        code: str,
        language: str,
        timeout_seconds: int,
        sandbox: bool,
    ) -> JsonDict:
        self.boundary.worker_calls.append(
            {
                "operation": "execute_code",
                "code": code,
                "language": language,
                "timeout_seconds": timeout_seconds,
                "sandbox": sandbox,
            }
        )
        return {"stdout": "ok"}


@dataclass
class ShieldSdkFake:
    """External Shield SDK boundary with a configurable service response."""

    boundary: PlatformSdkBoundary

    async def scan(self, *, content: str, categories: list[str]) -> JsonDict:
        self.boundary.shield_calls.append({"content": content, "categories": categories})
        return self.boundary.shield_response


@dataclass
class BrainSdkFake:
    """Bounded external Brain SDK fake for one authorized Engram read."""

    boundary: PlatformSdkBoundary

    async def get_engram(self, *, engram_id: str, scope: SearchScope) -> EngramRecord | None:
        self.boundary.brain_get_ids.append(engram_id)
        self.boundary.brain_get_scopes.append(scope)
        return (
            self.boundary.brain_responses.pop(0)
            if self.boundary.brain_responses
            else self.boundary.brain_response
        )

    async def get_engram_view(self, request: EngramViewRequest) -> EngramViewIndex | None:
        """Represent the unavailable derived View branch of the public SDK contract."""
        del request
        return None
