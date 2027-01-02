"""Django host lifecycle adapters for ASGI and Gunicorn workers."""

from __future__ import annotations

import asyncio
import logging
import threading
from collections.abc import Callable, Generator
from concurrent.futures import ThreadPoolExecutor
from contextlib import nullcontext, suppress
from contextvars import ContextVar
from dataclasses import replace
from pathlib import Path
from unittest.mock import MagicMock, Mock

import pytest
from asgiref.typing import (
    ASGIReceiveCallable,
    ASGIReceiveEvent,
    ASGISendCallable,
    ASGISendEvent,
    LifespanScope,
    Scope,
)
from contextunity.core.config import get_core_config
from contextunity.core.config.env import get_env
from contextunity.core.sdk.bootstrap.preparation import PreparedProject, prepare_project, resolve_manifest_path
from contextunity.core.types import is_object_dict
from contextunity.django import asgi as asgi_module
from contextunity.django import client as client_module
from contextunity.django import wsgi as wsgi_module
from django.conf import settings
from django.http import HttpRequest

_LIFESPAN: LifespanScope = {"type": "lifespan", "asgi": {"version": "3.0", "spec_version": "2.0"}}
_APP_EVENTS: dict[str, ASGISendEvent] = {
    "startup.complete": {"type": "lifespan.startup.complete"},
    "startup.failed": {"type": "lifespan.startup.failed", "message": "app error"},
    "shutdown.complete": {"type": "lifespan.shutdown.complete"},
    "shutdown.failed": {"type": "lifespan.shutdown.failed", "message": "app error"},
    "shutdown.unexplained": {"type": "lifespan.shutdown.failed", "message": ""},
    "unknown": {"type": "http.response.body", "body": b"", "more_body": False},
}
_LOAD = ("load", Path("/srv/project"))
_START = ("/srv/project/contextunity.project.yaml", "django-project", "127.0.0.1:50051")
_MANIFEST = (
    "{{apiVersion: contextunity/v1alpha8, kind: ContextUnityProject, services: {{}}, project: {{id: {0}, name: {0}}}}}"
)
_TIMEOUT = "ContextUnity runtime shutdown did not finish in time"
_threads = ContextVar[set[int]]("_threads", default=set())
_APP, _SERVE, _SERVED = "Wrapped application", "read startup.complete read", "startup|startup.complete"
_STOPPED = f"{_SERVED}|shutdown|close|shutdown.failed"
_UNANSWERED, _STRAY = f"{_APP} did not answer lifespan", f"{_APP} failed: Unexpected"


class _Host:
    """Log lifecycle steps in order, with fakes for the manifest loader, the SDK runtime, and the ASGI server."""

    def __init__(self) -> None:
        self.log: list[object] = []
        self.threads: set[int] = set()  # where the blocking steps ran
        self.load_error: Exception | None = None
        self.closed: object = True
        self.overlap = threading.Barrier(1)
        self.events = asyncio.Queue[ASGIReceiveEvent]()
        self.events.put_nowait({"type": "lifespan.startup"})
        self.events.put_nowait({"type": "lifespan.shutdown"})
        self.entered, self.release = threading.Event(), threading.Event()
        self.held: object = None  # the blocking step that waits for ``release``
        self.drift: Callable[[PreparedProject], PreparedProject] = lambda project: project  # runs during a load
        self.client = Mock()

    def _block(self, step: object) -> None:
        self.log.append(step)
        _threads.get().add(threading.get_ident())
        if step == self.held:
            self.entered.set()
            assert self.release.wait(5)

    def prepare(self, *, base_dir: str | Path | None, manifest_path: str) -> PreparedProject:
        assert manifest_path == (get_env("CU_MANIFEST_PATH", "") or "")  # never the resolved path
        self._block(("load", base_dir))
        with suppress(threading.BrokenBarrierError):
            _ = self.overlap.wait(0.2)
        if self.load_error is not None:
            raise self.load_error
        resolved = str(resolve_manifest_path(base_dir=base_dir, manifest_path=manifest_path))
        return self.drift(PreparedProject(resolved, "django-project", get_core_config().router_url))

    def initialize(self, *, manifest_path: str, project_id: str, router_url: str) -> None:
        self._block((manifest_path, project_id, router_url))

    def close(self) -> object:
        self._block("close")
        if isinstance(self.closed, Exception):
            raise self.closed
        return self.closed

    def connect(self) -> None:
        request = HttpRequest()
        request.META["HTTP_AUTHORIZATION"] = "Bearer signed"
        _ = client_module.contextunity_client(request=request)

    async def receive(self) -> ASGIReceiveEvent:
        if self.events.empty():
            self.entered.set()
        event = await self.events.get()
        assert event["type"] == "lifespan.startup" or "close" not in self.log
        return event

    async def send(self, event: ASGISendEvent) -> None:
        self.log.append(event)

    async def run_asgi(self, script: str) -> None:
        """Serve one lifespan to an application that performs the steps of ``script``; "!" ignores cancellation."""
        _ = _threads.set(self.threads)  # empty unless the blocking steps see this context
        cancellation = suppress(asyncio.CancelledError) if "!" in script else nullcontext()

        async def application(scope: Scope, receive: ASGIReceiveCallable, send: ASGISendCallable) -> None:
            assert scope is _LIFESPAN
            for step in script.strip("!").split():
                if step == "read":
                    self.log.append((await receive())["type"])
                elif step == "wait":
                    self.entered.set()
                    with cancellation:
                        _ = await asyncio.Event().wait()
                elif step == "cancel":
                    assert (task := asyncio.current_task()) is not None and task.cancel()
                elif step == "drain":
                    _ = self.events.get_nowait()
                elif step == "timeout":
                    with suppress(TimeoutError):
                        async with asyncio.timeout(0):  # ends the read in the next step of the loop
                            _ = await receive()
                elif step == "raise":
                    raise ValueError("boom")
                else:
                    with cancellation:
                        await send(_APP_EVENTS[step])

        await asgi_module.ContextUnityASGILifespan(application)(_LIFESPAN, self.receive, self.send)


@pytest.fixture
def host(monkeypatch: pytest.MonkeyPatch) -> Generator[_Host]:
    if not settings.configured:
        settings.configure(SECRET_KEY="contextunity-test")
    host = _Host()
    monkeypatch.delenv("CU_MANIFEST_PATH", raising=False)
    monkeypatch.setattr(settings, "BASE_DIR", _LOAD[1], raising=False)
    monkeypatch.setattr(get_core_config(), "router_url", _START[2])
    monkeypatch.setattr(client_module, "prepare_project", host.prepare)
    monkeypatch.setattr(client_module, "initialize_contextunity_runtime", host.initialize)
    monkeypatch.setattr(client_module, "close_contextunity_runtimes", host.close)
    monkeypatch.setattr(client_module, "_verify_request_bearer", Mock())
    monkeypatch.setattr(client_module, "ContextUnityClient", host.client)
    client_module.clear_prepared_project_cache()
    yield host
    client_module.clear_prepared_project_cache()


@pytest.mark.parametrize(
    ("script", "closed", "expected"),
    [
        # Lifespan is unsupported: the application returns or raises before it reads or sends an event
        ("raise", True, "startup.complete|close|shutdown.complete"),
        ("", OSError("broken"), "startup.complete|close|shutdown.failed broken"),
        # The application answers every event, and later answers are ignored
        (f"{_SERVE} shutdown.complete shutdown.failed", True, f"{_SERVED}|shutdown|close|shutdown.complete"),
        (f"{_SERVE} shutdown.complete", None, f"{_STOPPED} {_TIMEOUT}"),
        (f"{_SERVE} shutdown.failed", False, f"{_STOPPED} app error; {_TIMEOUT}"),
        (f"{_SERVE} shutdown.unexplained", None, f"{_STOPPED} {_TIMEOUT}"),
        (f"{_SERVE} shutdown.unexplained", True, f"{_STOPPED} "),
        ("read startup.failed startup.complete", True, "startup|close|startup.failed app error"),
        ("read startup.failed", False, f"startup|close|startup.failed app error; {_TIMEOUT}"),
        # The application leaves before, between, or after the events
        ("read raise", True, f"startup|close|startup.failed {_APP} failed: boom"),
        ("read", True, f"startup|close|startup.failed {_UNANSWERED}.startup"),
        ("read startup.complete", True, f"{_SERVED}|close|shutdown.failed {_UNANSWERED}.shutdown"),
        ("read startup.complete raise", True, f"{_SERVED}|close|shutdown.failed {_APP} failed: boom"),
        (_SERVE, True, f"{_STOPPED} {_UNANSWERED}.shutdown"),
        (f"{_SERVE} raise", True, f"{_STOPPED} {_APP} failed: boom"),
        # The application reads or sends what its phase does not allow
        ("read read", True, f"startup|close|startup.failed {_STRAY} lifespan receive in STARTING"),
        (f"{_SERVE} read", True, f"{_STOPPED} {_STRAY} lifespan receive in SHUTTING_DOWN"),
        *(
            (f"{steps} {event}", True, f"{log}{_STRAY} {_APP_EVENTS[event]['type']}")
            for steps, log, events in (
                ("", "close|startup.failed ", _APP_EVENTS),
                ("read", "startup|close|startup.failed ", ("shutdown.complete", "shutdown.failed", "unknown")),
                ("read startup.complete", f"{_SERVED}|close|shutdown.failed ", _APP_EVENTS),
                (_SERVE, f"{_STOPPED} ", ("startup.complete", "startup.failed", "unknown")),
            )
            for event in events
        ),
    ],
)
async def test_asgi_lifespan_wraps_the_application(
    host: _Host, caplog: pytest.LogCaptureFixture, script: str, closed: object, expected: str
) -> None:
    caplog.set_level(logging.DEBUG, "contextunity.django.asgi")
    host.closed = closed
    await host.run_asgi(script)
    assert host.log[:2] == [_LOAD, _START]
    steps = [" ".join(map(str, step.values())) if is_object_dict(step) else str(step) for step in host.log[2:]]
    assert "|".join(step.removeprefix("lifespan.") for step in steps) == expected
    assert host.threads and threading.get_ident() not in host.threads
    assert host.events.empty() is ("|shutdown." in expected)  # a started runtime waits for the shutdown event
    level = "DEBUG" if script == "raise" else "ERROR"  # an application without lifespan support is no error
    raised = "raise" in script or _STRAY in expected
    assert (level in caplog.text and "Lifespan application raised" in caplog.text) is raised
    assert ("runtime shutdown failed" in caplog.text, "did not stop" in caplog.text) == (closed is not True, not closed)


async def test_asgi_lifespan_reports_manifest_startup_failure(host: _Host) -> None:
    async def host_application(scope: Scope, receive: ASGIReceiveCallable, send: ASGISendCallable) -> None:
        _ = scope, receive, send
        raise AssertionError("lifespan startup must not reach the host application")

    host.load_error = RuntimeError("manifest unavailable")
    await asgi_module.ContextUnityASGILifespan(host_application)(_LIFESPAN, host.receive, host.send)
    assert host.log == [_LOAD, "close", {"type": "lifespan.startup.failed", "message": "manifest unavailable"}]


@pytest.mark.parametrize(("step", "error"), [("raise", "boom"), ("read", "Unexpected lifespan receive in FINISHED")])
async def test_asgi_lifespan_propagates_late_errors(host: _Host, step: str, error: str) -> None:
    assert (task := asyncio.current_task()) is not None and task.cancel()
    with suppress(asyncio.CancelledError):  # a cancellation from before the lifespan does not count
        await asyncio.sleep(0)
    with pytest.raises((ValueError, RuntimeError), match=error):
        await host.run_asgi(f"read startup.failed {step}")
    assert host.log.count("close") == 1 and not host.events.empty()


@pytest.mark.parametrize(
    "script", ["drain", "read startup.complete drain timeout", "read startup.complete drain raise"]
)
async def test_asgi_lifespan_serves_until_the_server_shuts_down(host: _Host, script: str) -> None:
    lifespan = asyncio.create_task(host.run_asgi(script))
    assert await asyncio.to_thread(host.entered.wait, 5)  # the wrapper asks for the shutdown event
    assert "close" not in host.log and not lifespan.done()
    host.events.put_nowait({"type": "lifespan.shutdown"})
    await lifespan
    assert host.log[-2] == "close" and ("shutdown.complete" in str(host.log[-1])) is (script == "drain")
    assert host.events.empty()  # also when the application gave up an earlier read


@pytest.mark.parametrize(
    ("script", "held", "steps"),
    [
        ("", None, 0),  # the server sent no event yet
        ("wait", _START, 3),  # the startup thread still runs, the application must not start
        ("read startup.complete wait", None, 5),
        (f"{_SERVE} wait", None, 6),  # the application still handles the shutdown
        (f"{_SERVE} shutdown.complete", "close", 6),
        ("read startup.complete cancel wait", "close", 5),
        ("drain", None, 4),  # the application does not support lifespan, and the server sends no shutdown
        # The application returns, answers, or fails after it ignored the cancellation
        ("!read startup.complete wait", None, 5),
        ("!read startup.complete drain wait", None, 5),
        ("!read startup.complete wait shutdown.complete", None, 5),
        ("!read startup.complete wait raise", None, 5),
        ("!read startup.failed wait", None, 5),
        ("!read startup.failed wait raise", None, 5),
        ("!read wait startup.complete", None, 4),
        ("!read startup.complete wait read", None, 5),
    ],
)
async def test_asgi_lifespan_closes_the_runtime_once_when_cancelled(
    host: _Host, caplog: pytest.LogCaptureFixture, script: str, held: object, steps: int
) -> None:
    host.closed, host.held = False, held  # the failed close must not replace the cancellation
    host.events = host.events if steps else asyncio.Queue()
    lifespan = asyncio.create_task(host.run_asgi(script))
    assert await asyncio.to_thread(host.entered.wait, 5)
    for _ in range(2 if held else 1):
        assert lifespan.cancel()
        _ = await asyncio.to_thread(int)  # the task handles the cancellation before this thread hop ends
    assert held is None or (host.log[-1] == held and not lifespan.done())
    host.release.set()
    with pytest.raises(asyncio.CancelledError):
        await lifespan
    assert (len(host.log), host.log.count("close")) == (steps, int(steps > 0))  # no event was read or sent afterwards
    assert ("step failed during cancellation" in caplog.text) is (held == "close")
    assert asyncio.all_tasks() == {asyncio.current_task()} and threading.get_ident() not in host.threads


async def test_asgi_lifespan_initializes_closes_and_forwards_host_scopes(host: _Host) -> None:
    forwarded: list[Scope] = []
    accepted, release = asyncio.Event(), asyncio.Event()

    async def server_send(event: ASGISendEvent) -> None:
        await host.send(event)
        if event["type"] == "lifespan.startup.complete":  # the server shuts down before this send returns
            accepted.set()
            _ = await release.wait()

    async def host_application(scope: Scope, receive: ASGIReceiveCallable, send: ASGISendCallable) -> None:
        async def stop() -> None:
            _ = await accepted.wait()
            _ = await receive()
            _ = await asyncio.gather(*(send(_APP_EVENTS["shutdown.complete"]) for _ in range(2)))  # one is sent
            release.set()

        forwarded.append(scope)
        if scope is _LIFESPAN:
            _ = await receive()
            _ = await asyncio.gather(send(_APP_EVENTS["startup.complete"]), stop())

    application, http_scope = asgi_module.ContextUnityASGILifespan(host_application), MagicMock()
    await application(http_scope, host.receive, server_send)
    assert host.log == []
    await application(_LIFESPAN, host.receive, server_send)
    assert forwarded == [http_scope, _LIFESPAN]
    assert host.log == [_LOAD, _START, _APP_EVENTS["startup.complete"], "close", _APP_EVENTS["shutdown.complete"]]
    assert asyncio.all_tasks() == {asyncio.current_task()}


def test_gunicorn_hooks_initialize_after_fork_and_close_worker_runtime(host: _Host) -> None:
    for closed, error in ((True, ""), (OSError("broken"), "broken"), (False, _TIMEOUT), (None, _TIMEOUT)):
        host.log.clear()
        host.closed = closed
        wsgi_module.post_worker_init(object())
        assert host.log == [_LOAD, _START]  # the previous exit dropped the cached project
        with pytest.raises((RuntimeError, OSError), match=error) if error else nullcontext():
            wsgi_module.worker_exit(object(), object())
        assert host.log == [_LOAD, _START, "close"]


def test_gunicorn_post_fork_propagates_manifest_startup_failure(host: _Host) -> None:
    host.load_error = RuntimeError("manifest unavailable")
    with pytest.raises(RuntimeError, match="manifest unavailable"):
        wsgi_module.post_worker_init(object())


def test_client_loads_the_manifest_once_per_configuration(host: _Host, monkeypatch: pytest.MonkeyPatch) -> None:
    unloadable = "manifest unavailable"
    for change, error, loads in (
        (lambda: None, unloadable, 2),  # errors are not cached
        (lambda: None, "", 3),
        (lambda: monkeypatch.setattr(settings, "BASE_DIR", "/srv/other"), "", 4),
        (lambda: monkeypatch.setattr(settings, "BASE_DIR", Path("/srv/sub/../other")), "", 4),
        (lambda: monkeypatch.setenv("CU_MANIFEST_PATH", "/srv/env.yaml"), "", 5),
        (lambda: monkeypatch.setenv("CU_MANIFEST_PATH", " /srv/sub/../env.yaml "), "", 6),
        (lambda: monkeypatch.setattr(get_core_config(), "router_url", "router:1"), "", 7),
        (client_module.clear_prepared_project_cache, "", 8),
        (lambda: monkeypatch.setattr(get_core_config(), "router_url", "router:2"), unloadable, 10),
        (lambda: monkeypatch.setattr(get_core_config(), "router_url", "router:1"), "", 11),
        # A selector that cannot be resolved loads nothing, and still drops the cached project
        (lambda: monkeypatch.setenv("CU_MANIFEST_PATH", "~no-such-user/env.yaml"), "home directory", 11),
        (lambda: monkeypatch.setenv("CU_MANIFEST_PATH", " /srv/sub/../env.yaml "), "", 12),
    ):
        change()
        host.load_error = RuntimeError(unloadable) if error == unloadable else None
        for _ in range(2):
            with pytest.raises(RuntimeError, match=error) if error else nullcontext():
                host.connect()
        assert len(host.log) == loads
    started = {"manifest_path": "/srv/env.yaml", "project_id": "django-project", "router_url": "router:1"}
    host.client.assert_called_with(**started, bearer="signed")
    client_module.clear_prepared_project_cache()
    host.overlap = threading.Barrier(2)  # broken unless two loads run at once
    with ThreadPoolExecutor(2) as pool:
        for call in [pool.submit(host.connect) for _ in range(2)]:
            call.result()
    assert len(host.log) == 13


@pytest.mark.parametrize("drift", ["environment", "symlink", "manifest", "router"])
def test_client_does_not_cache_a_project_loaded_during_a_configuration_change(
    host: _Host, monkeypatch: pytest.MonkeyPatch, tmp_path: Path, drift: str
) -> None:
    link = tmp_path / "link.yaml"

    def configure(selector: Path, target: str) -> None:
        link.unlink(missing_ok=True)
        link.symlink_to(target)
        monkeypatch.setenv("CU_MANIFEST_PATH", str(selector))

    def change(project: PreparedProject) -> PreparedProject:
        host.drift = lambda later: later
        if drift == "environment":
            configure(link.resolve(), "a.yaml")
        elif drift == "symlink":
            configure(link, "b.yaml")
        # The other two cases are changes that were undone before the load ended
        stale = {"manifest": {"manifest_path": "/srv/b.yaml"}, "router": {"router_url": "b:1"}}
        return replace(project, **stale.get(drift, {}))

    host.drift = change
    for _ in range(2):
        configure(link, "a.yaml")
        host.connect()
    assert len(host.log) == 2
    current = {"manifest_path": str(link.resolve()), "project_id": "django-project", "router_url": _START[2]}
    host.client.assert_called_with(**current, bearer="signed")


@pytest.mark.parametrize("configured", [True, False])
def test_client_follows_a_manifest_symlink(
    host: _Host, monkeypatch: pytest.MonkeyPatch, tmp_path: Path, configured: bool
) -> None:
    link, load = tmp_path / "contextunity.project.yaml", Mock(wraps=prepare_project)
    monkeypatch.setattr(client_module, "prepare_project", load)
    monkeypatch.setattr(settings, "BASE_DIR", tmp_path)
    if configured:
        monkeypatch.setenv("CU_MANIFEST_PATH", str(link))
    for name in ("project-a", "project-b"):
        target = tmp_path / f"{name}.yaml "  # Core strips a selector, so the resolved path would not load
        _ = target.write_text(_MANIFEST.format(name))
        link.unlink(missing_ok=True)
        link.symlink_to(target)
        wsgi_module.post_worker_init(object())
        assert host.log[-1] == (str(target), name, _START[2])
        host.connect()
        assert host.client.call_args.kwargs["project_id"] == name
    (other := tmp_path / "other").mkdir()
    (other / link.name).symlink_to(link)
    monkeypatch.setattr(settings, "BASE_DIR", other)  # the same file; only an unset CU_MANIFEST_PATH makes it count
    host.connect()
    assert load.call_count == (2 if configured else 3)
