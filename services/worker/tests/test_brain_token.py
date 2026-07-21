"""Worker service-token signing bootstrap behavior."""

from __future__ import annotations

import pytest
from contextunity.core.exceptions import ConfigurationError
from contextunity.core.sdk.types import GrpcMetadata


class _Backend:
    def __init__(self, algorithm: str) -> None:
        self.algorithm = algorithm
        self.active_kid = "kid"
        self.project_id = "sample"

    def get_auth_metadata(self) -> GrpcMetadata:
        return (("authorization", "Bearer service-session"),)

    def create_grpc_metadata(self, _token: object) -> GrpcMetadata:
        return (("authorization", "Bearer nested-session"),)

    def verify(self, _token_str: str) -> bytes | None:
        return None


def test_service_auth_selection_comes_from_manifest(tmp_path) -> None:
    from contextunity.worker.core.brain_token import _project_auth_from_manifest

    manifest = tmp_path / "contextunity.project.yaml"
    manifest.write_text(
        """apiVersion: contextunity/v1alpha8
kind: ContextUnityProject
project:
  id: sample-project
  name: Sample Project
services:
  router: {enabled: false}
  brain: {enabled: true}
  worker: {enabled: true}
  shield: {enabled: true}
""",
        encoding="utf-8",
    )

    assert _project_auth_from_manifest(str(manifest)) == ("sample-project", True)


def test_configured_invalid_manifest_fails_closed(tmp_path) -> None:
    from contextunity.worker.core.brain_token import _project_auth_from_manifest

    manifest = tmp_path / "invalid.yaml"
    manifest.write_text("kind: wrong\n", encoding="utf-8")

    with pytest.raises(ConfigurationError, match="validation failed"):
        _project_auth_from_manifest(str(manifest))


def test_worker_signing_bootstraps_once_without_registering_process_global(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.worker.core import brain_token

    configured: list[tuple[object, str, bool, bool, str, str, tuple[str, ...], bool]] = []
    backend = object()

    config = type(
        "Config",
        (),
        {
            "security": object(),
            "shield_url": "shield:50054",
            "worker_tenants": "tenant-a,_doc",
            "manifest_path": "",
            "local_mode": False,
        },
    )()

    def configure(
        security: object,
        *,
        project_id: str,
        local_mode: bool,
        shield_enabled: bool,
        shield_url: str,
        service_name: str,
        allowed_tenants: tuple[str, ...],
        register_global: bool,
    ) -> object:
        configured.append(
            (
                security,
                project_id,
                local_mode,
                shield_enabled,
                shield_url,
                service_name,
                allowed_tenants,
                register_global,
            )
        )
        return backend

    monkeypatch.setattr("contextunity.worker.config.get_config", lambda: config)
    monkeypatch.setattr("contextunity.core.signing.configure_service_signing_backend", configure)

    first = brain_token.ensure_brain_signing_backend()
    second = brain_token.ensure_brain_signing_backend()

    assert first is backend
    assert second is backend
    assert configured == [
        (
            config.security,
            "contextworker",
            False,
            False,
            "shield:50054",
            "worker",
            ("tenant-a", "_doc"),
            False,
        )
    ]


def test_worker_backend_reset_forces_fresh_bootstrap(monkeypatch: pytest.MonkeyPatch) -> None:
    from contextunity.worker.core import brain_token

    backends = iter((object(), object()))
    monkeypatch.setattr(
        "contextunity.worker.config.get_config",
        lambda: type(
            "Config",
            (),
            {
                "security": object(),
                "shield_url": "",
                "worker_tenants": "tenant-a",
                "manifest_path": "",
                "local_mode": False,
            },
        )(),
    )
    monkeypatch.setattr(
        "contextunity.core.signing.configure_service_signing_backend",
        lambda *_args, **_kwargs: next(backends),
    )

    first = brain_token.ensure_brain_signing_backend()
    brain_token.reset_brain_signing_backend()
    second = brain_token.ensure_brain_signing_backend()

    assert first is not second


def test_shield_maintenance_client_uses_existing_service_session(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.worker.core import brain_token

    captured: dict[str, object] = {}
    backend = _Backend("session_token")

    class CapturingClient:
        def __init__(self, *, host: str, token: object, auth_backend: object) -> None:
            captured.update(host=host, token=token, auth_backend=auth_backend)

    monkeypatch.setattr(brain_token, "ensure_brain_signing_backend", lambda: backend)
    monkeypatch.setattr(brain_token, "BrainClient", CapturingClient)
    monkeypatch.setattr(
        brain_token,
        "_get_brain_service_token",
        lambda *_args, **_kwargs: pytest.fail("Shield maintenance must not mint a nested session"),
    )

    client = brain_token.create_brain_client(host="brain:50051", allowed_tenants=("sample",))

    assert client is not None
    assert captured == {"host": "brain:50051", "token": None, "auth_backend": backend}


def test_hmac_maintenance_client_uses_tenant_scoped_token(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.worker.core import brain_token

    captured: dict[str, object] = {}
    backend = _Backend("hmac")
    scoped_token = object()

    class CapturingClient:
        def __init__(self, *, host: str, token: object, auth_backend: object) -> None:
            captured.update(host=host, token=token, auth_backend=auth_backend)

    monkeypatch.setattr(brain_token, "ensure_brain_signing_backend", lambda: backend)
    monkeypatch.setattr(brain_token, "BrainClient", CapturingClient)
    monkeypatch.setattr(
        brain_token,
        "_get_brain_service_token",
        lambda caller, *, allowed_tenants, project_binding: (
            scoped_token
            if (
                caller,
                allowed_tenants,
                getattr(project_binding, "project_id", ""),
            )
            == ("worker", ("sample",), "contextworker")
            else pytest.fail("unexpected token scope")
        ),
    )

    client = brain_token.create_brain_client(host="brain:50051", allowed_tenants=("sample",))

    assert client is not None
    assert captured == {"host": "brain:50051", "token": scoped_token, "auth_backend": backend}
