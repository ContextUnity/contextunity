"""Typed in-process Shield harness for Router's public secret client."""

# ruff: noqa: I001

from __future__ import annotations

import asyncio
from datetime import datetime, timezone
from pathlib import Path
from secrets import token_urlsafe
from threading import Event, Lock, Thread

import grpc

from contextunity.core import shield_pb2_grpc
from contextunity.core.auth_posture import resolve_auth_runtime_posture
from contextunity.core.authz.context import (
    VerifiedAuthContext,
    set_auth_context,
)
from contextunity.core.signing import HmacBackend
from contextunity.core.security import ServicePermissionInterceptor
from contextunity.core.token_utils import serialize_token
from contextunity.core.tokens import ContextToken, ProjectBound
from contextunity.core.config.models import RedisConfig, SharedSecurityConfig
from contextunity.router.core.config import RouterConfig
from contextunity.shield.config import ShieldConfig
from contextunity.shield.db import ShieldDB
from contextunity.shield.secrets.models import SecretMeta, SecretValue
from contextunity.shield.service.handlers.secrets import SecretsHandler
from contextunity.shield.service.interceptors import RPC_PERMISSION_MAP, ShieldPermissionInterceptor
from contextunity.shield.service.shield_service import ShieldService
from services.router.tests.unit.cortex.prompt_source_test_support import PROJECT_ID, TENANT_ID

PROMPT_PATH = f"{PROJECT_ID}/prompts/planner"
# Only stops a hung server thread; readiness itself is signalled by ``_ready``.
_LIVENESS_TIMEOUT_S = 30.0


def router_config_for_shield_harness(endpoint: str, hmac_secret: str) -> RouterConfig:
    """Build the typed no-Shield HMAC config required by Router's prompt client."""
    return RouterConfig(
        shield_url=endpoint,
        local_mode=True,
        redis=RedisConfig(enabled=False),
        security=SharedSecurityConfig(platform_secret=hmac_secret),
    )


class _RouterHarnessPermissionInterceptor(ServicePermissionInterceptor):
    """Test-only verifier limited to one Harness HMAC authority."""

    def __init__(self, *, config: ShieldConfig, hmac_secret: str) -> None:
        super().__init__(
            RPC_PERMISSION_MAP,
            service_name="Shield",
            config=config,
            posture=resolve_auth_runtime_posture(local_mode=config.local_mode, shield_enabled=True),
            allow_local_platform_hmac=False,
        )
        self._hmac_secret = hmac_secret

    async def _build_verifier_backend(self, token_str: str) -> HmacBackend | None:
        token_parts = token_str.rsplit(".", 2)
        expected_kid = f"{PROJECT_ID}:hmac-001"
        if len(token_parts) != 3 or token_parts[0] != expected_kid:
            return None
        return HmacBackend(PROJECT_ID, self._hmac_secret)


class InMemorySecretBackend:
    """External storage fake; authorization and RPC handling stay production-real."""

    def __init__(self) -> None:
        self._values: dict[tuple[str, str], SecretValue] = {}
        self.read_requests: list[tuple[str, str]] = []
        self.outage_message: str | None = None

    @property
    def is_empty(self) -> bool:
        return not self._values

    async def get(self, path: str, *, version: int = 0, tenant_id: str = "") -> SecretValue | None:
        if self.outage_message is not None:
            raise RuntimeError(self.outage_message)
        self.read_requests.append((path, tenant_id))
        value = self._values.get((tenant_id, path))
        if value is None or (version and value.version != version):
            return None
        return value

    async def put(
        self,
        path: str,
        value: str,
        *,
        tenant_id: str = "",
        created_by: str = "",
        tags: dict[str, str] | None = None,
        ttl_seconds: int = 0,
    ) -> SecretMeta:
        _ = ttl_seconds
        key = (tenant_id, path)
        previous = self._values.get(key)
        version = 1 if previous is None else previous.version + 1
        now = datetime.now(timezone.utc)
        stored = SecretValue(
            path=path,
            value=value,
            version=version,
            created_at=now,
            updated_at=now,
            created_by=created_by,
            tenant_id=tenant_id,
            tags=tags or {},
            encryption_backend="test-external-store",
        )
        self._values[key] = stored
        return SecretMeta.model_validate(stored.model_dump(exclude={"value"}))

    async def list(self, prefix: str = "", *, tenant_id: str = "") -> list[SecretMeta]:
        return [
            SecretMeta.model_validate(value.model_dump(exclude={"value"}))
            for (stored_tenant, path), value in self._values.items()
            if stored_tenant == tenant_id and path.startswith(prefix)
        ]

    async def rotate(
        self,
        path: str,
        new_value: str,
        *,
        tenant_id: str = "",
        created_by: str = "",
        invalidate_previous: bool = False,
    ) -> tuple[int, int]:
        _ = invalidate_previous
        previous = self._values.get((tenant_id, path))
        old_version = previous.version if previous is not None else 0
        meta = await self.put(path, new_value, tenant_id=tenant_id, created_by=created_by)
        return old_version, meta.version

    async def delete(self, path: str, *, version: int = 0, tenant_id: str = "") -> bool:
        key = (tenant_id, path)
        value = self._values.get(key)
        if value is None or (version and value.version != version):
            return False
        del self._values[key]
        return True


class ShieldGrpcHarness:
    """Run the production aio Shield service and permission interceptor in a thread."""

    def __init__(
        self,
        database_path: str,
        *,
        production_auth: bool = False,
        project_permissions: tuple[str, ...] = (),
        project_tenants: tuple[str, ...] = (),
    ) -> None:
        self.backend = InMemorySecretBackend()
        self._production_auth = production_auth
        self._hmac_secret = token_urlsafe(32)
        self._config = ShieldConfig(
            dev_mode=True,
            local_mode=True,
            shield_master_key="",
            shield_db_path=database_path,
            redis=RedisConfig(enabled=False, url=""),
            security=SharedSecurityConfig(platform_secret=self._hmac_secret),
        )
        database = ShieldDB(database_path, dev_mode=True)
        database.create_project(PROJECT_ID, hmac_secret=self._hmac_secret)
        if project_permissions or project_tenants:
            database.update_policy(
                PROJECT_ID,
                only_permissions=list(project_permissions),
                only_tenants=list(project_tenants),
            )
        self._ready = Event()
        self._stopped = Event()
        # Guards the close request against the worker publishing its loop.
        self._lifecycle_lock = Lock()
        self._close_requested = False
        self._endpoint = ""
        self._loop: asyncio.AbstractEventLoop | None = None
        self._shutdown: asyncio.Event | None = None
        self._startup_error: BaseException | None = None
        self._thread = Thread(target=self._run, daemon=True)

    @property
    def endpoint(self) -> str:
        if not self._endpoint:
            raise RuntimeError("Shield gRPC server did not start")
        return self._endpoint

    @property
    def hmac_secret(self) -> str:
        """Return this harness's test-only HMAC authority."""
        return self._hmac_secret

    def start(self) -> None:
        self._thread.start()
        if not self._ready.wait(timeout=_LIVENESS_TIMEOUT_S):
            self.close()
            raise RuntimeError("Shield gRPC server never signalled readiness")
        if self._startup_error is not None:
            self.close()
            raise RuntimeError("Shield gRPC server failed to start") from self._startup_error

    def close(self) -> None:
        if self._stopped.is_set():
            return
        with self._lifecycle_lock:
            self._close_requested = True
            loop = self._loop
            shutdown = self._shutdown
        if loop is None or shutdown is None:
            # The worker reads the request before publishing and never starts a server.
            return
        loop.call_soon_threadsafe(shutdown.set)
        self._thread.join(timeout=_LIVENESS_TIMEOUT_S)
        assert not self._thread.is_alive()
        assert self._stopped.is_set()

    def authorization(
        self,
        permissions: tuple[str, ...],
        *,
        tenant_id: str = TENANT_ID,
        project_id: str = PROJECT_ID,
    ) -> None:
        token = ContextToken(
            token_id="router-shield-inproc",
            project_binding=ProjectBound(project_id),
            permissions=permissions,
            allowed_tenants=(tenant_id,),
            agent_id=f"node:{project_id}:planner",
        )
        serialized = serialize_token(token, backend=HmacBackend(project_id, self._hmac_secret))
        set_auth_context(
            VerifiedAuthContext.from_token(
                token,
                serialized,
                project_binding=ProjectBound(project_id),
            )
        )

    async def seed_secret(self, path: str, value: str, *, tenant_id: str = TENANT_ID) -> None:
        """Seed Shield-owned storage without routing the write through Router."""
        await self.backend.put(path, value, tenant_id=tenant_id, created_by="shield-test-seed")

    def _run(self) -> None:
        try:
            asyncio.run(self._serve())
        except BaseException as error:
            self._startup_error = error
            self._ready.set()
            self._stopped.set()

    async def _serve(self) -> None:
        with self._lifecycle_lock:
            if self._close_requested:
                self._stopped.set()
                return
            self._loop = asyncio.get_running_loop()
            self._shutdown = asyncio.Event()
        server: grpc.aio.Server | None = None
        try:
            service = ShieldService(self._config)
            service.secrets = SecretsHandler(backend=self.backend)
            if self._production_auth:
                interceptor = ShieldPermissionInterceptor(config=self._config)
            else:
                interceptor = _RouterHarnessPermissionInterceptor(
                    config=self._config,
                    hmac_secret=self._hmac_secret,
                )
            server = grpc.aio.server(interceptors=(interceptor,))
            shield_pb2_grpc.add_ShieldServiceServicer_to_server(service, server)
            port = server.add_insecure_port("127.0.0.1:0")
            await server.start()
            self._endpoint = f"127.0.0.1:{port}"
            self._ready.set()
            await self._shutdown.wait()
        finally:
            if server is not None:
                await server.stop(0)
            self._stopped.set()


def start_shield_grpc_harness(
    tmp_path: Path,
    *,
    production_auth: bool = False,
    project_permissions: tuple[str, ...] = (),
    project_tenants: tuple[str, ...] = (),
) -> ShieldGrpcHarness:
    """Start an in-process Shield harness rooted in pytest's temporary directory."""
    harness = ShieldGrpcHarness(
        str(tmp_path / "shield.db"),
        production_auth=production_auth,
        project_permissions=project_permissions,
        project_tenants=project_tenants,
    )
    harness.start()
    return harness
