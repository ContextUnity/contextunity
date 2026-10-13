"""Django host lifecycle adapters for ASGI and Gunicorn workers."""

from __future__ import annotations

from pathlib import Path
from typing import cast

import pytest
from asgiref.typing import ASGI3Application, ASGIReceiveCallable, ASGISendCallable, Scope
from contextunity.core.sdk.bootstrap.preparation import PreparedProject
from contextunity.django import asgi as asgi_module
from contextunity.django import wsgi as wsgi_module


def _lifespan_scope() -> Scope:
    return cast(
        Scope,
        cast(object, {"type": "lifespan", "asgi": {"version": "3.0", "spec_version": "2.0"}}),
    )


@pytest.mark.asyncio
async def test_asgi_lifespan_initializes_closes_and_forwards_host_scopes(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    project = PreparedProject(
        manifest_path="/srv/project/contextunity.project.yaml",
        project_id="django-project",
        router_url="127.0.0.1:50051",
    )
    resolved_base_dirs: list[str | Path | None] = []
    initialized: list[tuple[str, str, str]] = []
    forwarded: list[Scope] = []
    sent: list[dict[str, object]] = []
    messages: list[dict[str, object]] = [
        {"type": "lifespan.startup"},
        {"type": "lifespan.shutdown"},
    ]

    def prepare(*, base_dir: str | Path | None) -> PreparedProject:
        resolved_base_dirs.append(base_dir)
        return project

    def initialize(*, manifest_path: str, project_id: str, router_url: str) -> None:
        initialized.append((manifest_path, project_id, router_url))

    async def host_application(
        scope: Scope,
        receive: ASGIReceiveCallable,
        send: ASGISendCallable,
    ) -> None:
        _ = receive, send
        forwarded.append(scope)

    async def receive() -> dict[str, object]:
        return messages.pop(0)

    async def send(message: dict[str, object]) -> None:
        sent.append(message)

    monkeypatch.setattr(asgi_module, "configured_base_dir", lambda: Path("/srv/project"))
    monkeypatch.setattr(asgi_module, "prepare_project", prepare)
    monkeypatch.setattr(asgi_module, "initialize_contextunity_runtime", initialize)
    monkeypatch.setattr(asgi_module, "close_contextunity_runtimes", lambda: True)

    application: ASGI3Application = asgi_module.ContextUnityASGILifespan(host_application)
    http_scope = cast(Scope, cast(object, {"type": "http", "method": "GET", "path": "/"}))
    await application(http_scope, cast(ASGIReceiveCallable, receive), cast(ASGISendCallable, send))
    await application(_lifespan_scope(), cast(ASGIReceiveCallable, receive), cast(ASGISendCallable, send))

    assert forwarded == [http_scope]
    assert resolved_base_dirs == [Path("/srv/project")]
    assert initialized == [(project.manifest_path, project.project_id, project.router_url)]
    assert sent == [
        {"type": "lifespan.startup.complete"},
        {"type": "lifespan.shutdown.complete"},
    ]


@pytest.mark.asyncio
async def test_asgi_lifespan_reports_manifest_startup_failure(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    sent: list[dict[str, object]] = []
    messages: list[dict[str, object]] = [{"type": "lifespan.startup"}]

    def prepare(*, base_dir: str | Path | None) -> PreparedProject:
        _ = base_dir
        raise RuntimeError("manifest unavailable")

    async def host_application(
        scope: Scope,
        receive: ASGIReceiveCallable,
        send: ASGISendCallable,
    ) -> None:
        _ = scope, receive, send
        raise AssertionError("lifespan startup must not reach the host application")

    async def receive() -> dict[str, object]:
        return messages.pop(0)

    async def send(message: dict[str, object]) -> None:
        sent.append(message)

    monkeypatch.setattr(asgi_module, "prepare_project", prepare)

    application = asgi_module.ContextUnityASGILifespan(host_application)
    await application(
        _lifespan_scope(),
        cast(ASGIReceiveCallable, receive),
        cast(ASGISendCallable, send),
    )

    assert sent == [{"type": "lifespan.startup.failed", "message": "manifest unavailable"}]


def test_gunicorn_hooks_initialize_after_fork_and_close_worker_runtime(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    project = PreparedProject(
        manifest_path="/srv/project/contextunity.project.yaml",
        project_id="django-project",
        router_url="127.0.0.1:50051",
    )
    resolved_base_dirs: list[str | Path | None] = []
    initialized: list[tuple[str, str, str]] = []
    closed: list[bool] = []

    def prepare(*, base_dir: str | Path | None) -> PreparedProject:
        resolved_base_dirs.append(base_dir)
        return project

    def initialize(*, manifest_path: str, project_id: str, router_url: str) -> None:
        initialized.append((manifest_path, project_id, router_url))

    monkeypatch.setattr(wsgi_module, "configured_base_dir", lambda: Path("/srv/project"))
    monkeypatch.setattr(wsgi_module, "prepare_project", prepare)
    monkeypatch.setattr(wsgi_module, "initialize_contextunity_runtime", initialize)
    monkeypatch.setattr(wsgi_module, "close_contextunity_runtimes", lambda: closed.append(True))

    worker = object()
    wsgi_module.post_worker_init(worker)
    wsgi_module.worker_exit(object(), worker)

    assert resolved_base_dirs == [Path("/srv/project")]
    assert initialized == [(project.manifest_path, project.project_id, project.router_url)]
    assert closed == [True]


def test_gunicorn_post_fork_propagates_manifest_startup_failure(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def prepare(*, base_dir: str | Path | None) -> PreparedProject:
        _ = base_dir
        raise RuntimeError("manifest unavailable")

    monkeypatch.setattr(wsgi_module, "prepare_project", prepare)

    with pytest.raises(RuntimeError, match="manifest unavailable"):
        wsgi_module.post_worker_init(object())
