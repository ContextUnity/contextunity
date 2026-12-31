"""Operator-local guard and the one subprocess stdio runner shared by CLI adapters."""

from __future__ import annotations

import asyncio
import contextlib
import os
import re
import signal
import subprocess
import sys
from collections.abc import AsyncGenerator, Sequence
from pathlib import Path

from contextunity.core.auth_posture import resolve_auth_runtime_posture
from contextunity.core.authz.context import get_auth_context
from contextunity.core.exceptions import ConfigurationError, SecurityError
from contextunity.core.parsing import json_loads
from contextunity.core.types import is_object_dict

from contextunity.router.core import RouterConfig
from contextunity.router.core.config.models import CliSubscriptionProvider
from contextunity.router.core.context import get_current_access_token

from ...types import (
    ModelAuthenticationError,
    ModelError,
    ModelQuotaExhaustedError,
    ModelTimeoutError,
    ProviderInfo,
)

# Allowlist, so API keys and platform/project secrets never reach a child process.
_ENV_ALLOWLIST = (
    "PATH HOME USER LANG LC_ALL LC_CTYPE TERM TMPDIR XDG_CONFIG_HOME XDG_DATA_HOME XDG_CACHE_HOME "
    "XDG_STATE_HOME XDG_RUNTIME_DIR DBUS_SESSION_BUS_ADDRESS CLAUDE_CONFIG_DIR CODEX_HOME"
).split()
_LOOPBACK_HOSTS = frozenset({"127.0.0.1", "localhost", "::1"})
_QUOTA = re.compile(
    r"usage limit|session limit|weekly limit|quota|limit reached|resource_exhausted", re.IGNORECASE
)
_AUTH = re.compile(
    r"not logged in|/login|log ?in again|authenticat|unauthorized|\b401\b", re.IGNORECASE
)
_LINE_LIMIT_BYTES = 8 * 1024 * 1024
_STDERR_TAIL_BYTES = 8192
_TERMINATE_GRACE_SEC = 2.0
_EXIT_POLL_SEC = 0.02
# Gemini ignores ``--admin-policy`` while this directory holds any policy file.
_GEMINI_SYSTEM_POLICIES = Path(
    "/Library/Application Support/GeminiCli/policies"
    if sys.platform == "darwin"
    else "/etc/gemini-cli/policies"
)


def _deny_tools_is_ignored() -> bool:
    try:
        return any(name.endswith(".toml") for name in os.listdir(_GEMINI_SYSTEM_POLICIES))
    except FileNotFoundError:
        return False
    except OSError:
        return True


def require_operator_local(config: RouterConfig, provider: CliSubscriptionProvider) -> None:
    """Admit CLI subscription transport only for a single operator on this machine.

    The caller is the verified ingress identity, which node attenuation keeps.
    An access token without one has an unknown origin and is refused.

    Raises:
        ConfigurationError: If the transport or provider is not enabled in C0 config.
        SecurityError: For non-local, non-loopback, multi-tenant, Worker or unverified
            execution, and for Gemini when its deny-tools policy cannot take effect.
    """
    settings = config.models.cli_subscriptions
    if not settings.enabled or provider not in settings.providers:
        raise ConfigurationError(f"CLI subscription transport is disabled for {provider!r}")
    ingress = get_auth_context()
    posture = resolve_auth_runtime_posture(
        local_mode=config.local_mode, shield_enabled=bool(config.shield_url)
    )
    if not posture.is_local:
        reason = "local mode"
    elif config.host not in _LOOPBACK_HOSTS:
        reason = "a loopback bind host"
    elif len(config.router.tenants) > 1:
        reason = "a single tenant"
    elif config.service_name == "worker" or (
        ingress is not None
        and (
            ingress.token.token_id.startswith("worker-")
            or ingress.token.agent_id == "service:worker"
        )
    ):
        reason = "a non-Worker execution"
    elif ingress is None and get_current_access_token() is not None:
        reason = "a verified caller identity"
    elif provider == "gemini" and _deny_tools_is_ignored():
        reason = f"no Gemini system policies in {_GEMINI_SYSTEM_POLICIES}"
    else:
        return
    raise SecurityError(f"CLI subscription transport requires {reason}")


def classify_cli_failure(detail: str, provider_info: ProviderInfo) -> ModelError:
    """Map CLI failure text to a typed error that never repeats the text."""
    if _QUOTA.search(detail):
        return ModelQuotaExhaustedError(
            "CLI subscription quota exhausted", provider_info=provider_info
        )
    if _AUTH.search(detail):
        return ModelAuthenticationError(
            "CLI subscription login required", provider_info=provider_info
        )
    return ModelError("CLI subscription provider failed", provider_info=provider_info)


def _peek(pid: int) -> os.waitid_result | None:
    """Read the child's exit without reaping it, so its PID stays reserved."""
    return os.waitid(os.P_PID, pid, os.WEXITED | os.WNOWAIT | os.WNOHANG)


async def _wait_exit(pid: int) -> bool:
    """Wait for the child to exit and report whether it succeeded, without reaping."""
    while (status := _peek(pid)) is None:
        await asyncio.sleep(_EXIT_POLL_SEC)
    return status.si_code == os.CLD_EXITED and status.si_status == 0


def _signal_group(pid: int, signum: int) -> None:
    """Signal the child's session, which includes helpers its launcher started.

    Only an unreaped leader proves the group id is ours: the kernel cannot
    reassign it. ``waitid`` raises once anything else has reaped the leader.
    """
    try:
        _ = _peek(pid)
    except ChildProcessError:
        return
    # macOS refuses to signal a group that holds only the zombie leader.
    with contextlib.suppress(ProcessLookupError, PermissionError):
        os.killpg(pid, signum)


async def _reap(process: subprocess.Popen[bytes]) -> None:
    """Terminate, then kill the group, and only then reap the leader."""
    _signal_group(process.pid, signal.SIGTERM)
    with contextlib.suppress(TimeoutError, ChildProcessError):
        _ = await asyncio.wait_for(_wait_exit(process.pid), _TERMINATE_GRACE_SEC)
    _signal_group(process.pid, signal.SIGKILL)
    with contextlib.suppress(ChildProcessError):
        _ = await _wait_exit(process.pid)
    _ = process.wait()


async def _connect(
    process: subprocess.Popen[bytes],
    prompt: str,
    pipes: list[asyncio.BaseTransport],
    provider_info: ProviderInfo,
) -> tuple[asyncio.StreamReader, asyncio.StreamReader]:
    """Send the prompt and attach stdout/stderr; ``pipes`` collects what to close."""
    if process.stdin is None or process.stdout is None or process.stderr is None:
        raise ModelError("CLI subscription pipes are unavailable", provider_info=provider_info)
    loop = asyncio.get_running_loop()
    # The transport buffers the prompt and closes once it is written; a child
    # that exits early reports its failure through stdout/stderr.
    writing, _ = await loop.connect_write_pipe(asyncio.Protocol, process.stdin)
    writing.write(prompt.encode())
    writing.close()
    readers: list[asyncio.StreamReader] = []
    for pipe in (process.stdout, process.stderr):
        reader = asyncio.StreamReader(limit=_LINE_LIMIT_BYTES)
        reading, _ = await loop.connect_read_pipe(
            lambda reader=reader: asyncio.StreamReaderProtocol(reader), pipe
        )
        pipes.append(reading)
        readers.append(reader)
    return readers[0], readers[1]


async def _tail(stderr: asyncio.StreamReader) -> str:
    tail = b""
    while chunk := await stderr.read(_STDERR_TAIL_BYTES):
        tail = (tail + chunk)[-_STDERR_TAIL_BYTES:]
    return tail.decode(errors="replace")


async def stream_cli_json(
    argv: Sequence[str],
    prompt: str,
    *,
    cwd: str,
    timeout_sec: float,
    provider_info: ProviderInfo,
    notices: Sequence[str] = (),
) -> AsyncGenerator[dict[str, object], None]:
    """Run one CLI turn and yield each JSON object it writes to stdout.

    The prompt travels on stdin. The process group is terminated, killed and
    reaped on completion, failure, timeout, cancellation and ``aclose()``;
    cancellation is re-raised only after that cleanup ends. ``notices`` is error
    text the caller read from stdout, classified with stderr on a failed exit.

    Raises:
        ConfigurationError: If the executable is missing.
        ModelError: For malformed output, timeout or a non-zero exit (typed by cause).
    """
    # Not asyncio's subprocess API: its child watcher reaps on exit, which would
    # free the process group id while cleanup still has to signal it.
    try:
        process = subprocess.Popen(
            list(argv),
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            cwd=cwd,
            env={name: value for name, value in os.environ.items() if name in _ENV_ALLOWLIST},
            start_new_session=True,
        )
    except FileNotFoundError as exc:
        raise ConfigurationError(f"CLI executable {argv[0]!r} is not installed") from exc
    pipes: list[asyncio.BaseTransport] = []
    errors: asyncio.Task[str] | None = None
    deadline = asyncio.get_running_loop().time() + timeout_sec
    try:
        stdout, stderr = await _connect(process, prompt, pipes, provider_info)
        errors = asyncio.create_task(_tail(stderr))
        while True:
            async with asyncio.timeout_at(deadline):
                line = await stdout.readline()
            if not line:
                break
            if line.strip():
                event = json_loads(line)
                if not is_object_dict(event):
                    raise ValueError("CLI event is not a JSON object")
                yield event
        async with asyncio.timeout_at(deadline):
            if not await _wait_exit(process.pid):
                raise classify_cli_failure(" ".join([*notices, await errors]), provider_info)
    except TimeoutError as exc:
        raise ModelTimeoutError("CLI subscription timed out", provider_info=provider_info) from exc
    except ChildProcessError:
        raise ModelError(
            "CLI subscription exit status was lost", provider_info=provider_info
        ) from None
    except ValueError:
        # The decode error quotes raw CLI output, so it is not chained.
        raise ModelError(
            "CLI subscription output is malformed", provider_info=provider_info
        ) from None
    finally:
        reaper = asyncio.create_task(_reap(process))
        cancelled: asyncio.CancelledError | None = None
        while not reaper.done():
            try:
                _ = await asyncio.wait({reaper})
            except asyncio.CancelledError as exc:
                cancelled = exc
        if errors is not None:
            _ = errors.cancel()
        for pipe in pipes:
            pipe.close()
        reaper.result()
        if cancelled is not None:
            raise cancelled
