"""Subscription CLI transport: normalization, guards, reaping, accounting and failover.

The only fake is the OS process; adapters, runner, registry and gateway are real.
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import os
import signal
from collections.abc import Iterator
from contextvars import Token
from pathlib import Path
from types import SimpleNamespace
from typing import IO, Protocol, TypedDict

import pytest
from contextunity.core.authz.context import (
    VerifiedAuthContext,
    reset_auth_context,
    set_auth_context,
)
from contextunity.core.exceptions import ConfigurationError, SecurityError
from contextunity.core.tokens import ContextToken, TokenBuilder
from langchain_core.runnables.config import RunnableConfig

from contextunity.router.core import RouterConfig
from contextunity.router.core.config.models import (
    CliSubscriptionsSettings,
    ModelsConfig,
    RouterSection,
)
from contextunity.router.core.context import (
    reset_current_access_token,
    set_current_access_token,
)
from contextunity.router.modules.models.budget import BudgetManager
from contextunity.router.modules.models.invocation_gateway import (
    ModelInvocationContext,
    RunRecorderModelInvocationObserver,
)
from contextunity.router.modules.models.langchain_gateway import (
    create_langchain_model_invocation_gateway,
)
from contextunity.router.modules.models.llm.cli import transport
from contextunity.router.modules.models.model_io_capture import (
    BrainProtectedModelIOObserver,
    ModelIOCaptureSelection,
)
from contextunity.router.modules.models.registry.core import Registry
from contextunity.router.modules.models.registry.main import ModelRegistry
from contextunity.router.modules.models.types import (
    FinalTextEvent,
    ModelAuthenticationError,
    ModelBudgetExceededError,
    ModelError,
    ModelQuotaExhaustedError,
    ModelRequest,
    ModelResponse,
    ModelTimeoutError,
    ProviderInfo,
    TextDeltaEvent,
    TextPart,
    UsageEvent,
    UsageStats,
)

from .test_langchain_gateway import CallbackCapture
from .test_model_io_capture import FakeArtifactClient, build_attempt, build_record, build_runtime

_REQUEST = ModelRequest(system="be brief", parts=[TextPart(text="héllo")])
_PROVIDER = ProviderInfo(provider="openai", model_name="test", model_key="openai/test")
_SUCCESS: dict[str, list[dict[str, object]]] = {
    "claude": [
        {"type": "system", "subtype": "init"},
        {"type": "stream_event", "event": {"delta": {"type": "text_delta", "text": "Привіт "}}},
        {"type": "stream_event", "event": {"delta": {"type": "text_delta", "text": "world"}}},
        {
            "type": "result",
            "subtype": "success",
            "result": "Привіт world",
            "usage": {"input_tokens": 3, "cache_read_input_tokens": 4, "output_tokens": 2},
        },
    ],
    "codex": [
        {"type": "thread.started"},
        {"type": "error", "message": "Reconnecting... 1/5"},
        {"type": "item.completed", "item": {"type": "reasoning", "text": "hidden"}},
        {"type": "item.completed", "item": {"type": "agent_message", "text": "Привіт world"}},
        {
            "type": "turn.completed",
            "usage": {"input_tokens": 7, "cached_input_tokens": 4, "output_tokens": 2},
        },
    ],
    "gemini": [
        {"type": "message", "role": "user", "content": "echo"},
        {"type": "message", "role": "assistant", "content": "Привіт ", "delta": True},
        {"type": "message", "role": "assistant", "content": "world", "delta": True},
        {"type": "result", "status": "success", "stats": {"input_tokens": 7, "output_tokens": 2}},
    ],
}
_ISOLATION = {
    "claude": ("--tools", "--strict-mcp-config", "--setting-sources", "--no-session-persistence"),
    "codex": ("read-only", "shell_tool", "--ignore-user-config", "--ephemeral"),
    "gemini": ("--admin-policy", "plan", "--extensions"),
}


def _lines(events: list[dict[str, object]]) -> bytes:
    return b"\n" + b"".join(
        json.dumps(event, ensure_ascii=False).encode() + b"\n" for event in events
    )


def _pipe(data: bytes = b"") -> tuple[IO[bytes], IO[bytes]]:
    read_fd, write_fd = os.pipe()
    _ = os.write(write_fd, data)
    return os.fdopen(read_fd, "rb", 0), os.fdopen(write_fd, "wb", 0)


class _Process:
    """A child and the kernel's view of it; its pipes are real."""

    pid = 4321

    def __init__(
        self, stdout: bytes, *, stderr: bytes = b"", code: int = 0, hang: bool = False
    ) -> None:
        self._prompt, self.stdin = _pipe()
        self.stdout, self._out = _pipe(stdout)
        self.stderr, errors = _pipe(stderr)
        errors.close()
        if not hang:
            self._out.close()
        self.code, self.exited, self.reaped = code, not hang, False
        # ``strays`` are signals sent once the group id could belong to a stranger.
        self.signals: list[int] = []
        self.strays: list[int] = []
        self.foreign_reap_after: int | None = None

    @property
    def prompt(self) -> bytes:
        return self._prompt.read()

    def waitid(self, _idtype: int, _pid: int, options: int) -> SimpleNamespace | None:
        assert options & os.WNOWAIT and options & os.WNOHANG
        if len(self.signals) == self.foreign_reap_after:
            self.reaped = self.exited = True
        if self.reaped:
            raise ChildProcessError
        if not self.exited:
            return None
        return SimpleNamespace(si_code=os.CLD_EXITED, si_status=self.code)

    def killpg(self, _pid: int, signum: int) -> None:
        (self.strays if self.reaped else self.signals).append(signum)
        if signum == signal.SIGKILL:  # a hung child ignores SIGTERM
            self.exited = True
            self._out.close()

    def wait(self) -> int:
        assert self.exited, "reaping a live child would block the event loop"
        self.reaped = True
        return self.code


class _Spawner:
    def __init__(self) -> None:
        self.processes: Iterator[_Process] = iter(())
        self.calls: list[tuple[tuple[str, ...], dict[str, str]]] = []

    def __call__(
        self, argv: list[str], *, env: dict[str, str], start_new_session: bool, **_: object
    ) -> _Process:
        assert start_new_session
        self.calls.append((tuple(argv), env))
        return next(self.processes)

    def script(self, monkeypatch: pytest.MonkeyPatch, *processes: _Process) -> None:
        self.processes = iter(processes)
        monkeypatch.setattr(transport.os, "killpg", processes[0].killpg)
        monkeypatch.setattr(transport.os, "waitid", processes[0].waitid)


@pytest.fixture
def spawner(monkeypatch: pytest.MonkeyPatch) -> _Spawner:
    fake = _Spawner()
    monkeypatch.setattr(transport.subprocess, "Popen", fake)
    monkeypatch.setattr(transport, "_TERMINATE_GRACE_SEC", 0.01)
    monkeypatch.setattr(transport, "_GEMINI_SYSTEM_POLICIES", Path("/nonexistent/policies"))
    return fake


def _config(**overrides: object) -> RouterConfig:
    values: dict[str, object] = {
        "local_mode": True,
        "host": "127.0.0.1",
        "models": ModelsConfig(cli_subscriptions=CliSubscriptionsSettings(enabled=True)),
    }
    return RouterConfig.model_validate({**values, **overrides})


@pytest.mark.parametrize("cli", ["claude", "codex", "gemini"])
@pytest.mark.asyncio
async def test_cli_stream_is_normalized_isolated_and_unpriced(
    cli: str, spawner: _Spawner, monkeypatch: pytest.MonkeyPatch
) -> None:
    for name in (
        "ANTHROPIC_API_KEY",
        "OPENAI_API_KEY",
        "GEMINI_API_KEY",
        "CU_PLATFORM_SECRET",
        "CU_PROJECT_SECRET",
    ):
        monkeypatch.setenv(name, "secret")
    process = _Process(_lines(_SUCCESS[cli]))
    spawner.script(monkeypatch, process)
    model = ModelRegistry().create_llm(f"{cli}-cli/model-1", config=_config())

    events = [event async for event in model.stream(_REQUEST)]

    assert (
        "".join(event.delta for event in events if isinstance(event, TextDeltaEvent))
        == "Привіт world"
    )
    assert [event.text for event in events if isinstance(event, FinalTextEvent)] == ["Привіт world"]
    assert isinstance(events[-1], UsageEvent)
    assert events[-1].usage == UsageStats(
        input_tokens=7, output_tokens=2, total_tokens=9, billing_mode="subscription"
    )
    argv, env = spawner.calls[0]
    assert argv[0] == cli and {*_ISOLATION[cli], "model-1"} <= set(argv)
    assert "secret" not in env.values() and env["PATH"] == os.environ["PATH"]
    assert process.prompt.decode() == "be brief\n\nhéllo"
    assert process.reaped


@pytest.mark.parametrize(
    ("cli", "stdout", "stderr", "code", "expected"),
    [
        (
            "claude",
            _lines(
                [
                    {
                        "type": "result",
                        "subtype": "success",
                        "is_error": True,
                        "result": "You've hit your session limit SECRET",
                    }
                ]
            ),
            b"",
            1,
            ModelQuotaExhaustedError,
        ),
        (
            "codex",
            _lines([{"type": "turn.failed", "error": {"message": "usage limit SECRET"}}]),
            b"",
            1,
            ModelQuotaExhaustedError,
        ),
        (
            "codex",
            _lines([{"type": "error", "message": "401 Unauthorized SECRET"}]),
            b"",
            0,
            ModelAuthenticationError,
        ),
        (
            "gemini",
            _lines(
                [
                    {
                        "type": "result",
                        "status": "error",
                        "error": {"type": "RESOURCE_EXHAUSTED", "message": "SECRET"},
                    }
                ]
            ),
            b"",
            1,
            ModelQuotaExhaustedError,
        ),
        ("gemini", b"", b"Please /login SECRET", 1, ModelAuthenticationError),
        (
            "codex",
            _lines([{"type": "error", "message": "usage limit SECRET"}]),
            b"",
            1,
            ModelQuotaExhaustedError,
        ),
        (
            "gemini",
            _lines([{"type": "error", "message": "quota exceeded SECRET"}]),
            b"SECRET trace",
            1,
            ModelQuotaExhaustedError,
        ),
        ("claude", _lines(_SUCCESS["claude"]), b"SECRET crash", 2, ModelError),
        ("claude", b"SECRET not json\n", b"", 0, ModelError),
        ("claude", b'["SECRET"]\n', b"", 0, ModelError),
        (
            "claude",
            _lines([{"type": "result", "subtype": "success", "result": "x"}]),
            b"",
            0,
            ModelError,
        ),
    ],
)
@pytest.mark.asyncio
async def test_cli_failures_are_typed_redacted_and_reaped(
    cli: str,
    stdout: bytes,
    stderr: bytes,
    code: int,
    expected: type[ModelError],
    spawner: _Spawner,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    process = _Process(stdout, stderr=stderr, code=code)
    spawner.script(monkeypatch, process)
    model = ModelRegistry().create_llm(f"{cli}-cli/m", config=_config())

    with pytest.raises(ModelError) as caught:
        _ = await model.generate(_REQUEST)

    assert type(caught.value) is expected
    assert "SECRET" not in str(caught.value) and caught.value.__cause__ is None
    assert caught.value.__context__ is None or caught.value.__suppress_context__
    assert process.reaped


@pytest.mark.asyncio
async def test_missing_executable_is_a_configuration_error(monkeypatch: pytest.MonkeyPatch) -> None:
    def missing(*_: object, **__: object) -> None:
        raise FileNotFoundError

    monkeypatch.setattr(transport.subprocess, "Popen", missing)

    with pytest.raises(ConfigurationError, match="not installed"):
        _ = await ModelRegistry().create_llm("codex-cli/m", config=_config()).generate(_REQUEST)


@pytest.mark.parametrize(
    ("foreign_reap_after", "signals"),
    [(None, [signal.SIGTERM, signal.SIGKILL]), (0, []), (1, [signal.SIGTERM])],
)
@pytest.mark.asyncio
async def test_cli_group_is_never_signaled_after_its_leader_is_reaped(
    foreign_reap_after: int | None,
    signals: list[int],
    spawner: _Spawner,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    process = _Process(_lines(_SUCCESS["claude"]))
    process.foreign_reap_after = foreign_reap_after
    spawner.script(monkeypatch, process)
    model = ModelRegistry().create_llm("claude-cli/m", config=_config())

    if foreign_reap_after == 0:
        with pytest.raises(ModelError, match="exit status was lost"):
            _ = await model.generate(_REQUEST)
    else:
        _ = await model.generate(_REQUEST)

    assert (process.signals, process.strays) == (signals, [])


@pytest.mark.parametrize("ending", ["timeout", "cancel", "aclose", "cancel-reaping"])
@pytest.mark.asyncio
async def test_hung_cli_is_terminated_killed_and_reaped(
    ending: str, spawner: _Spawner, monkeypatch: pytest.MonkeyPatch
) -> None:
    process = _Process(_lines(_SUCCESS["claude"][:2]), hang=True)
    spawner.script(monkeypatch, process)
    stream = (
        ModelRegistry()
        .create_llm("claude-cli/m", config=_config())
        .stream(_REQUEST.model_copy(update={"timeout_sec": 0.05 if ending == "timeout" else 30}))
    )
    _ = await anext(stream)

    if ending == "timeout":
        with pytest.raises(ModelTimeoutError):
            _ = await anext(stream)
    elif ending == "cancel":
        pending = asyncio.ensure_future(anext(stream))
        await asyncio.sleep(0)
        _ = pending.cancel()
        with pytest.raises(asyncio.CancelledError):
            _ = await pending
    elif ending == "aclose":
        await stream.aclose()
    else:
        closing = asyncio.ensure_future(stream.aclose())
        while not process.signals:
            await asyncio.sleep(0)
        _ = closing.cancel()
        with pytest.raises(asyncio.CancelledError):
            await closing

    assert (process.signals, process.strays) == ([signal.SIGTERM, signal.SIGKILL], [])
    assert process.reaped


_DISABLED = ModelsConfig()
_CODEX_ONLY = ModelsConfig(
    cli_subscriptions=CliSubscriptionsSettings(enabled=True, providers=frozenset({"codex"}))
)


_HMAC_WORKER = ContextToken(token_id="worker-brain-service")
# What Shield issues to the Worker: a session-family id and the service agent id.
_SHIELD_WORKER = ContextToken(token_id="session:project:1", agent_id="service:worker")
_DEVELOPER = ContextToken(token_id="session:project:2", agent_id="project:dev")


class _EnterNode(Protocol):
    def __call__(self, ingress: ContextToken | None, active: ContextToken | None) -> None: ...


@pytest.fixture
def enter_node() -> Iterator[_EnterNode]:
    """Reproduce gRPC ingress followed by secure-node attenuation."""
    refs: list[Token[ContextToken | None]] = []

    def enter(ingress: ContextToken | None, active: ContextToken | None) -> None:
        if ingress is not None:
            set_auth_context(VerifiedAuthContext.from_token(ingress, "signed"))
            active = TokenBuilder().attenuate(ingress, agent_id="node:project:draft")
        if active is not None:
            refs.append(set_current_access_token(active))

    reset_auth_context()
    yield enter
    reset_auth_context()
    for ref in reversed(refs):
        # An async test set its token in its own task context, which is already gone.
        with contextlib.suppress(ValueError):
            reset_current_access_token(ref)


@pytest.mark.parametrize(
    ("overrides", "ingress", "active", "expected"),
    [
        ({"models": _DISABLED}, None, None, ConfigurationError),
        ({"models": _CODEX_ONLY}, None, None, ConfigurationError),
        ({"local_mode": False}, None, None, SecurityError),
        ({"host": "0.0.0.0"}, None, None, SecurityError),
        ({"host": "10.0.0.5"}, None, None, SecurityError),
        ({"router": RouterSection(tenants=["a", "b"])}, None, None, SecurityError),
        ({"service_name": "worker"}, None, None, SecurityError),
        ({}, _HMAC_WORKER, None, SecurityError),
        ({}, _SHIELD_WORKER, None, SecurityError),
        ({}, None, _HMAC_WORKER, SecurityError),
        ({}, None, _DEVELOPER, SecurityError),
        ({"host": "localhost", "router": RouterSection(tenants=["a"])}, _DEVELOPER, None, None),
        ({"host": "::1"}, None, None, None),
    ],
)
@pytest.mark.asyncio
async def test_only_a_single_local_operator_is_admitted(
    overrides: dict[str, object],
    ingress: ContextToken | None,
    active: ContextToken | None,
    expected: type[Exception] | None,
    spawner: _Spawner,
    monkeypatch: pytest.MonkeyPatch,
    enter_node: _EnterNode,
) -> None:
    admitted = ModelRegistry().create_llm("claude-cli/m", config=_config())
    enter_node(ingress, active)
    config = _config(**overrides)
    if expected is None:
        assert (
            ModelRegistry().create_llm("claude-cli/m", config=config).billing_mode == "subscription"
        )
        return

    with pytest.raises(expected):
        _ = ModelRegistry().create_llm("claude-cli/m", config=config)
    # An adapter built while admitted is re-checked before it can spawn.
    monkeypatch.setattr(admitted, "_config", config)
    with pytest.raises(expected):
        _ = await admitted.generate(_REQUEST)
    assert spawner.calls == []


@pytest.mark.parametrize(
    ("policy_files", "admitted"),
    [(None, True), ([], True), (["readme.md"], True), (["org.toml"], False), ("unreadable", False)],
)
@pytest.mark.asyncio
async def test_gemini_is_refused_when_its_deny_tools_policy_would_be_ignored(
    policy_files: list[str] | str | None,
    admitted: bool,
    spawner: _Spawner,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    built = ModelRegistry().create_llm("gemini-cli/m", config=_config())
    policies = tmp_path / "policies"
    if isinstance(policy_files, str):
        _ = policies.write_text("")  # not a directory, so listing it fails
    elif policy_files is not None:
        policies.mkdir()
        for name in policy_files:
            _ = (policies / name).write_text("")
    monkeypatch.setattr(transport, "_GEMINI_SYSTEM_POLICIES", policies)

    if admitted:
        _ = ModelRegistry().create_llm("gemini-cli/m", config=_config())
        return
    with pytest.raises(SecurityError, match="system policies"):
        _ = ModelRegistry().create_llm("gemini-cli/m", config=_config())
    with pytest.raises(SecurityError, match="system policies"):
        _ = await built.generate(_REQUEST)
    assert spawner.calls == []


# The capability a secure node holds for its manifest ``model_secret_ref``.
_BOUND = ContextToken(
    token_id="session:project:3",
    permissions=("shield:secrets:read:t/api_keys/draft/model_secret_ref",),
    allowed_tenants=("t",),
)


@pytest.mark.parametrize("resolve", ["get_llm", "create_llm", "resolve_llm_candidates"])
def test_a_shield_bound_node_never_gets_a_subscription(
    resolve: str, monkeypatch: pytest.MonkeyPatch, enter_node: _EnterNode
) -> None:
    enter_node(_BOUND, None)
    registry = ModelRegistry()
    resolvers = {
        "get_llm": registry.get_llm,
        "create_llm": registry.create_llm,
        "resolve_llm_candidates": registry.resolve_llm_candidates,
    }
    config = _config(openai={"api_key": "[REDACTED:API key param]"})

    with pytest.raises(SecurityError, match="project credentials"):
        _ = resolvers[resolve]("codex-cli/m", config=config)
    if resolve == "resolve_llm_candidates":
        monkeypatch.setattr(Registry, "get", _candidate_class)
        candidates = registry.resolve_llm_candidates("openai/gpt-x", config=config)
        assert [candidate.candidate_id for candidate in candidates] == ["openai/gpt-x"]


@pytest.mark.parametrize(
    ("key", "kwargs", "expected"),
    [
        ("claude-cli/--dangerous", {}, ConfigurationError),
        ("claude-cli/m", {"api_key": "k"}, SecurityError),
        ("claude-cli/m", {"shield_key_name": "k", "tenant_id": "t"}, SecurityError),
    ],
)
def test_explicit_cli_key_rejects_flags_and_credentials(
    key: str, kwargs: _Credentials, expected: type[Exception]
) -> None:
    with pytest.raises(expected):
        _ = ModelRegistry().create_llm(key, config=_config(), **kwargs)


class _Credentials(TypedDict, total=False):
    api_key: str
    shield_key_name: str
    tenant_id: str


class _Candidate:
    def __init__(self, _config: RouterConfig, **_kwargs: object) -> None: ...


def _candidate_class(_registry: object, _key: str) -> type[_Candidate]:
    return _Candidate


@pytest.mark.parametrize(
    ("key", "config", "kwargs", "expected"),
    [
        ("anthropic/claude-x", _config(), {}, ["claude-cli/claude-x"]),
        ("openai/gpt-x", _config(), {}, ["codex-cli/gpt-x"]),
        ("vertex/gemini-x", _config(), {}, ["gemini-cli/gemini-x", "vertex/gemini-x"]),
        ("vertex/llama-x", _config(), {}, ["vertex/llama-x"]),
        ("vertex/gemini-x", _config(models=_CODEX_ONLY), {}, ["vertex/gemini-x"]),
        ("vertex/gemini-x", _config(models=_DISABLED), {}, ["vertex/gemini-x"]),
        ("vertex/gemini-x", _config(), {"api_key": "k"}, ["vertex/gemini-x"]),
        ("vertex/gemini-x", _config(), {"shield_key_name": "k", "tenant_id": "t"}, None),
        ("openai/gpt-x", _config(openai={"api_key": "k"}), {}, ["codex-cli/gpt-x", "openai/gpt-x"]),
    ],
)
def test_registry_places_the_subscription_cli_ahead_of_its_api_model(
    key: str,
    config: RouterConfig,
    kwargs: _Credentials,
    expected: list[str] | None,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    registry = ModelRegistry()
    # Only candidate ordering is under test; API adapters would need SDKs and cloud credentials.
    monkeypatch.setattr(Registry, "get", _candidate_class)
    if expected is None:
        with pytest.raises(SecurityError):
            _ = registry.resolve_llm_candidates(key, config=config, **kwargs)
        return
    candidates = registry.resolve_llm_candidates(key, config=config, **kwargs)

    assert [candidate.candidate_id for candidate in candidates] == expected


@pytest.mark.parametrize(
    ("model", "budget", "quota", "expected", "api_calls"),
    [
        ("gpt-5.6-luna", None, True, ModelError, ["api"]),
        # A monetary budget prices the API fallback only if the pool reaches it.
        ("unpriced", 0, False, None, []),
        ("unpriced", 0, True, ModelBudgetExceededError, []),
    ],
)
@pytest.mark.asyncio
async def test_quota_fails_over_to_the_api_candidate(
    model: str,
    budget: int | None,
    quota: bool,
    expected: type[Exception] | None,
    api_calls: list[str],
    spawner: _Spawner,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    spawner.script(
        monkeypatch,
        _Process(b"", stderr=b"usage limit reached", code=1)
        if quota
        else _Process(_lines(_SUCCESS["codex"])),
    )
    config = _config(openai={"api_key": "[REDACTED:API key param]"})
    candidates = ModelRegistry().resolve_llm_candidates(f"openai/{model}", config=config)
    attempted: list[str] = []

    async def api_generate(*_: object, **__: object) -> None:
        attempted.append("api")
        raise ModelError("stop here")

    # Stubbed by identity, so a reordered pool can never reach the real provider.
    api = next(c for c in candidates if c.candidate_id == f"openai/{model}")
    monkeypatch.setattr(api.model, "generate", api_generate)
    pool = create_langchain_model_invocation_gateway(
        RunnableConfig(), display_name="d"
    ).generate_pool(
        candidates,
        _REQUEST,
        context=ModelInvocationContext.platform_generation(),
        budget_manager=None if budget is None else BudgetManager(budget),
    )

    if expected is None:
        _ = await pool
    else:
        with pytest.raises(expected):
            _ = await pool

    assert attempted == api_calls and len(spawner.calls) == 1


@pytest.mark.asyncio
async def test_subscription_accounting_reaches_every_observer_without_money(
    spawner: _Spawner, monkeypatch: pytest.MonkeyPatch
) -> None:
    spawner.script(monkeypatch, _Process(_lines(_SUCCESS["codex"])))
    capture = CallbackCapture()
    gateway = create_langchain_model_invocation_gateway(
        RunnableConfig(callbacks=[capture]), display_name="d"
    )
    model = ModelRegistry().create_llm("codex-cli/m", config=_config())

    result = await gateway.generate(
        model, _REQUEST, context=ModelInvocationContext.platform_generation()
    )

    record = result.telemetry
    assert (record.billing_mode, record.cost_micros, record.total_tokens) == (
        "subscription",
        None,
        9,
    )
    assert result.response.usage is not None and result.response.usage.total_cost is None
    assert capture.ends[0].llm_output == {
        "token_usage": {"prompt_tokens": 7, "completion_tokens": 2, "total_tokens": 9},
        "model_name": "m",
    }


@pytest.mark.parametrize("field", ["input_cost", "output_cost", "total_cost", "cost_micros"])
def test_subscription_usage_rejects_any_monetary_value(field: str) -> None:
    with pytest.raises(ValueError, match="no monetary cost"):
        _ = UsageStats.model_validate({"billing_mode": "subscription", field: 0})
    priced = UsageStats(input_tokens=9, output_tokens=9, billing_mode="subscription")
    assert priced.estimate_cost("openai/gpt-6-luna").total_cost is None


@pytest.mark.asyncio
async def test_run_ledger_observers_accept_unpriced_records(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    identity, recorder = build_runtime()
    ends: list[object] = []

    def record_end(_attempt_id: object, *, cost_micros: object = None, **_: object) -> None:
        ends.append(cost_micros)

    monkeypatch.setattr(recorder, "record_model_end", record_end)
    attempt = build_attempt()
    record = build_record(attempt).model_copy(
        update={"cost_micros": None, "billing_mode": "subscription"}
    )
    capture = BrainProtectedModelIOObserver(
        identity=identity,
        recorder=recorder,
        client=FakeArtifactClient(),
        selection=ModelIOCaptureSelection(capture="brain_protected", failure_policy="best_effort"),
    )

    for observer in (RunRecorderModelInvocationObserver(recorder), capture):
        await observer.on_succeeded(record, ModelResponse(text="", raw_provider=_PROVIDER))

    assert ends == [0, 0]
