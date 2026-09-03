"""Worker service-token signing through the public Brain client seam."""

from __future__ import annotations

from collections.abc import AsyncIterator, Awaitable, Callable, Iterator
from pathlib import Path

import grpc
import pytest
from contextunity.core import contextunit_pb2
from contextunity.core.config import reset_core_config
from contextunity.core.config.models import SharedSecurityConfig
from contextunity.core.exceptions import ConfigurationError
from contextunity.core.sdk.types import GrpcMetadata
from contextunity.core.signing import HmacBackend, get_signing_backend, reset_signing_backend, set_signing_backend
from contextunity.core.token_utils.serialization import verify_token_string
from contextunity.core.tokens import ContextToken, ProjectBound
from contextunity.worker.config import WorkerConfig, reset_config, set_config
from contextunity.worker.core import brain_token

_WORKER_SECRET = "worker-platform-secret"


class _NotFound(grpc.RpcError):
    def code(self) -> grpc.StatusCode:
        return grpc.StatusCode.NOT_FOUND


class _BrainMetadataChannel:
    """External Brain transport double that records public RPC metadata."""

    def __init__(self) -> None:
        self.metadata: list[GrpcMetadata] = []

    async def close(self) -> None:
        return None

    def unary_unary(
        self,
        method: str,
        **_: object,
    ) -> Callable[..., Awaitable[contextunit_pb2.ContextUnit]]:
        if method.endswith("/GetCell"):
            return self._get_cell
        return self._unexpected_unary

    def unary_stream(
        self,
        method: str,
        **_: object,
    ) -> Callable[..., AsyncIterator[contextunit_pb2.ContextUnit]]:
        del method
        return self._unexpected_stream

    async def _get_cell(
        self,
        request: contextunit_pb2.ContextUnit,
        *,
        metadata: GrpcMetadata | None = None,
        **_: object,
    ) -> contextunit_pb2.ContextUnit:
        del request
        if metadata is None:
            raise AssertionError("Brain GetCell must receive authorization metadata")
        self.metadata.append(metadata)
        raise _NotFound()

    async def _unexpected_unary(
        self,
        request: contextunit_pb2.ContextUnit,
        **_: object,
    ) -> contextunit_pb2.ContextUnit:
        del request
        raise AssertionError("unexpected Brain unary RPC")

    async def _unexpected_stream(
        self,
        request: contextunit_pb2.ContextUnit,
        **_: object,
    ) -> AsyncIterator[contextunit_pb2.ContextUnit]:
        del request
        raise AssertionError("unexpected Brain streaming RPC")
        yield contextunit_pb2.ContextUnit()


@pytest.fixture(autouse=True)
def reset_worker_auth_state() -> Iterator[None]:
    """Keep public config and global auth registries isolated between tests."""
    reset_config()
    reset_core_config()
    reset_signing_backend()
    yield
    reset_signing_backend()
    reset_config()
    reset_core_config()


def _install_worker_config(
    *,
    manifest_path: str = "",
    worker_tenants: str = "tenant-a",
    platform_secret: str = _WORKER_SECRET,
) -> None:
    set_config(
        WorkerConfig(
            worker_tenants=worker_tenants,
            manifest_path=manifest_path,
            local_mode=True,
            security=SharedSecurityConfig(platform_secret=platform_secret),
        )
    )


def _write_manifest(path: Path, project_id: str) -> None:
    path.write_text(
        f"""apiVersion: contextunity/v1alpha8
kind: ContextUnityProject
project:
  id: {project_id}
  name: Sample Project
services:
  router: {{enabled: false}}
  brain: {{enabled: true}}
  worker: {{enabled: true}}
  shield: {{enabled: false}}
""",
        encoding="utf-8",
    )


def _install_metadata_channel(monkeypatch: pytest.MonkeyPatch, channel: _BrainMetadataChannel) -> None:
    def create_channel(
        target: str,
        config: object | None = None,
        *,
        tls_server_name_override: str | None = None,
    ) -> _BrainMetadataChannel:
        _ = (target, config, tls_server_name_override)
        return channel

    monkeypatch.setattr("contextunity.core.grpc_utils.create_channel", create_channel)


async def _worker_brain_metadata(channel: _BrainMetadataChannel, *, tenant_id: str) -> GrpcMetadata:
    client = brain_token.create_brain_client(host="brain:50051", allowed_tenants=(tenant_id,))
    assert await client.get_cell(cell_id="missing", tenant_id=tenant_id) is None
    await client.close()
    return channel.metadata[-1]


def _worker_token(metadata: GrpcMetadata, *, project_id: str, platform_secret: str) -> ContextToken:
    authorization = next((value for key, value in metadata if key == "authorization"), None)
    assert isinstance(authorization, str)
    token = verify_token_string(authorization, HmacBackend(project_id, platform_secret))
    assert token is not None
    return token


@pytest.mark.asyncio
async def test_manifest_project_identity_reaches_brain_metadata(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    manifest = tmp_path / "contextunity.project.yaml"
    _write_manifest(manifest, "sample-project")
    _install_worker_config(manifest_path=str(manifest), worker_tenants="tenant-a,_doc")
    channel = _BrainMetadataChannel()
    _install_metadata_channel(monkeypatch, channel)

    token = _worker_token(
        await _worker_brain_metadata(channel, tenant_id="tenant-a"),
        project_id="sample-project",
        platform_secret=_WORKER_SECRET,
    )

    assert token.project_binding == ProjectBound("sample-project")
    assert token.allowed_tenants == ("tenant-a",)
    assert token.token_id == "worker-brain-service"


def test_invalid_manifest_fails_closed_through_worker_config(tmp_path: Path) -> None:
    manifest = tmp_path / "invalid.yaml"
    manifest.write_text("kind: wrong\n", encoding="utf-8")
    _install_worker_config(manifest_path=str(manifest))

    with pytest.raises(ConfigurationError, match="validation failed"):
        brain_token.ensure_brain_signing_backend()


@pytest.mark.asyncio
async def test_worker_brain_metadata_uses_client_owned_signing_backend(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    process_global = HmacBackend("global-project", "global-platform-secret")
    set_signing_backend(process_global)
    _install_worker_config(worker_tenants="tenant-a,_doc")
    channel = _BrainMetadataChannel()
    _install_metadata_channel(monkeypatch, channel)

    metadata = await _worker_brain_metadata(channel, tenant_id="tenant-a")
    token = _worker_token(
        metadata,
        project_id="contextworker",
        platform_secret=_WORKER_SECRET,
    )

    assert get_signing_backend() is process_global
    assert token.project_binding == ProjectBound("contextworker")
    assert token.allowed_tenants == ("tenant-a",)


@pytest.mark.asyncio
async def test_worker_backend_reset_refreshes_public_brain_identity(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    channel = _BrainMetadataChannel()
    _install_metadata_channel(monkeypatch, channel)
    _install_worker_config(platform_secret="first-platform-secret")

    first = _worker_token(
        await _worker_brain_metadata(channel, tenant_id="tenant-a"),
        project_id="contextworker",
        platform_secret="first-platform-secret",
    )
    manifest = tmp_path / "contextunity.project.yaml"
    _write_manifest(manifest, "second-project")
    _install_worker_config(
        manifest_path=str(manifest),
        worker_tenants="tenant-b",
        platform_secret="second-platform-secret",
    )
    brain_token.reset_brain_signing_backend()

    second = _worker_token(
        await _worker_brain_metadata(channel, tenant_id="tenant-b"),
        project_id="second-project",
        platform_secret="second-platform-secret",
    )

    assert first.project_binding == ProjectBound("contextworker")
    assert second.project_binding == ProjectBound("second-project")
    assert second.allowed_tenants == ("tenant-b",)
