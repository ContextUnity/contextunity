"""Process-group ownership regressions for local MCP Brain cleanup."""

from __future__ import annotations

import signal
import subprocess
import sys

import pytest


class _Leader:
    def __init__(self, pid: int) -> None:
        self.pid = pid
        self.returncode: int | None = None
        self.signals: list[signal.Signals] = []

    def poll(self) -> int | None:
        return self.returncode

    def terminate(self) -> None:
        self.signals.append(signal.SIGTERM)

    def kill(self) -> None:
        self.signals.append(signal.SIGKILL)

    def wait(self, timeout: float | None = None) -> int:
        _ = timeout
        return 0


def test_kill_escalation_reauthorizes_process_group_after_term_reuse(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """TERM exit followed by PGID reuse must not deliver a foreign SIGKILL."""
    from contextunity.cli.local import mcp_brain_process

    expected_identity = "owned-process"
    current_identity = expected_identity
    signals: list[signal.Signals | int] = []

    def signal_group(_process_group: int, signum: signal.Signals | int) -> None:
        nonlocal current_identity
        signals.append(signum)
        if signum == signal.SIGTERM:
            current_identity = "foreign-process"

    def current_process_identity(_pid: int) -> str:
        return current_identity

    def process_group_did_not_exit(
        _process_group: int,
        *,
        timeout: float,
        leader: object | None = None,
    ) -> bool:
        _ = timeout, leader
        return False

    monkeypatch.setattr(mcp_brain_process, "process_identity", current_process_identity)
    monkeypatch.setattr(mcp_brain_process.os, "killpg", signal_group)
    monkeypatch.setattr(mcp_brain_process, "_wait_for_process_group_exit", process_group_did_not_exit)

    with pytest.raises(RuntimeError, match="PID identity changed"):
        mcp_brain_process.stop_managed_process(7201, expected_identity)

    assert signals == [signal.SIGTERM]


@pytest.mark.parametrize(
    ("lookup_failure_signal", "expected_group_signals"),
    [
        pytest.param(signal.SIGTERM, (signal.SIGTERM,), id="term"),
        pytest.param(signal.SIGKILL, (signal.SIGTERM, signal.SIGKILL), id="kill"),
    ],
)
def test_group_lookup_failure_refences_reused_leader_before_fallback_signal(
    monkeypatch: pytest.MonkeyPatch,
    lookup_failure_signal: signal.Signals,
    expected_group_signals: tuple[signal.Signals, ...],
) -> None:
    """A reused leader PID cannot receive the TERM or KILL fallback signal."""
    from contextunity.cli.local import mcp_brain_process

    expected_identity = "owned-process"
    current_identity = expected_identity
    group_signals: list[signal.Signals] = []
    leader = _Leader(7201)

    def signal_group(_process_group: int, signum: signal.Signals | int) -> None:
        nonlocal current_identity
        assert isinstance(signum, signal.Signals)
        group_signals.append(signum)
        if signum == lookup_failure_signal:
            current_identity = "foreign-process"
            raise ProcessLookupError

    def current_process_identity(_pid: int) -> str:
        return current_identity

    def process_group_did_not_exit(
        _process_group: int,
        *,
        timeout: float,
        leader: object | None = None,
    ) -> bool:
        _ = timeout, leader
        return False

    monkeypatch.setattr(mcp_brain_process, "process_identity", current_process_identity)
    monkeypatch.setattr(mcp_brain_process.os, "killpg", signal_group)
    monkeypatch.setattr(mcp_brain_process, "_wait_for_process_group_exit", process_group_did_not_exit)

    with pytest.raises(RuntimeError, match="PID identity changed"):
        mcp_brain_process.stop_just_started_process(leader, expected_identity=expected_identity)

    assert group_signals == list(expected_group_signals)
    assert leader.signals == []


@pytest.mark.parametrize(
    ("lookup_failure_signal", "expected_group_signals"),
    [
        pytest.param(signal.SIGTERM, (signal.SIGTERM,), id="term"),
        pytest.param(signal.SIGKILL, (signal.SIGTERM, signal.SIGKILL), id="kill"),
    ],
)
def test_absent_identity_after_group_lookup_failure_never_signals_leader(
    monkeypatch: pytest.MonkeyPatch,
    lookup_failure_signal: signal.Signals,
    expected_group_signals: tuple[signal.Signals, ...],
) -> None:
    """TERM and KILL fallbacks cannot signal a leader whose identity disappeared."""
    from contextunity.cli.local import mcp_brain_process

    expected_identity = "owned-process"
    current_identity: str | None = expected_identity
    group_signals: list[signal.Signals] = []
    leader = _Leader(7201)
    wait_calls = 0

    def signal_group(_process_group: int, signum: signal.Signals | int) -> None:
        nonlocal current_identity
        assert isinstance(signum, signal.Signals)
        group_signals.append(signum)
        if signum == lookup_failure_signal:
            current_identity = None
            raise ProcessLookupError

    def current_process_identity(_pid: int) -> str | None:
        return current_identity

    def process_group_exit_after_reuse(
        _process_group: int,
        *,
        timeout: float,
        leader: object | None = None,
    ) -> bool:
        nonlocal current_identity, wait_calls
        _ = timeout, leader
        wait_calls += 1
        if lookup_failure_signal == signal.SIGTERM:
            current_identity = "foreign-process"
            return False
        if wait_calls == 1:
            return False
        current_identity = "foreign-process"
        return True

    monkeypatch.setattr(mcp_brain_process, "process_identity", current_process_identity)
    monkeypatch.setattr(mcp_brain_process.os, "killpg", signal_group)
    monkeypatch.setattr(mcp_brain_process, "_wait_for_process_group_exit", process_group_exit_after_reuse)

    if lookup_failure_signal == signal.SIGTERM:
        with pytest.raises(RuntimeError, match="PID identity changed"):
            mcp_brain_process.stop_just_started_process(leader, expected_identity=expected_identity)
    else:
        mcp_brain_process.stop_just_started_process(leader, expected_identity=expected_identity)

    assert group_signals == list(expected_group_signals)
    assert leader.signals == []


@pytest.mark.parametrize(
    ("lookup_failure_signal", "expected_group_signals"),
    [
        pytest.param(signal.SIGTERM, (signal.SIGTERM,), id="term"),
        pytest.param(signal.SIGKILL, (signal.SIGTERM, signal.SIGKILL), id="kill"),
    ],
)
def test_group_lookup_failure_signals_matching_identity_leader(
    monkeypatch: pytest.MonkeyPatch,
    lookup_failure_signal: signal.Signals,
    expected_group_signals: tuple[signal.Signals, ...],
) -> None:
    """A matching identity preserves the bounded leader fallback cleanup path."""
    from contextunity.cli.local import mcp_brain_process

    expected_identity = "owned-process"
    group_signals: list[signal.Signals] = []
    leader = _Leader(7201)
    wait_calls = 0

    def signal_group(_process_group: int, signum: signal.Signals | int) -> None:
        assert isinstance(signum, signal.Signals)
        group_signals.append(signum)
        if signum == lookup_failure_signal:
            raise ProcessLookupError

    def process_group_exits_after_fallback(
        _process_group: int,
        *,
        timeout: float,
        leader: object | None = None,
    ) -> bool:
        nonlocal wait_calls
        _ = timeout, leader
        wait_calls += 1
        return lookup_failure_signal == signal.SIGTERM or wait_calls == 2

    def matching_process_identity(_pid: int) -> str:
        return expected_identity

    monkeypatch.setattr(mcp_brain_process, "process_identity", matching_process_identity)
    monkeypatch.setattr(mcp_brain_process.os, "killpg", signal_group)
    monkeypatch.setattr(mcp_brain_process, "_wait_for_process_group_exit", process_group_exits_after_fallback)

    mcp_brain_process.stop_just_started_process(leader, expected_identity=expected_identity)

    assert group_signals == list(expected_group_signals)
    assert leader.signals == [lookup_failure_signal]


def test_absent_identity_reaps_exact_popen_child_without_group_signal(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A directly owned child remains safely killable after its identity disappears."""
    from contextunity.cli.local import mcp_brain_process

    process = subprocess.Popen(
        [
            sys.executable,
            "-c",
            "import signal, time; signal.signal(signal.SIGTERM, signal.SIG_IGN); print('ready', flush=True); time.sleep(60)",
        ],
        start_new_session=True,
        stdout=subprocess.PIPE,
        text=True,
    )
    assert process.stdout is not None
    assert process.stdout.readline() == "ready\n"
    signals: list[signal.Signals] = []
    original_send_signal = process.send_signal
    wait_calls = 0

    def send_signal(signum: signal.Signals | int) -> None:
        signals.append(signal.Signals(signum))
        original_send_signal(signum)

    def missing_process_identity(_pid: int) -> None:
        return None

    def process_group_exits_after_kill(
        _process_group: int,
        *,
        timeout: float,
        leader: object | None = None,
    ) -> bool:
        nonlocal wait_calls
        _ = timeout, leader
        wait_calls += 1
        return wait_calls == 2

    monkeypatch.setattr(process, "send_signal", send_signal)
    monkeypatch.setattr(mcp_brain_process, "process_identity", missing_process_identity)
    monkeypatch.setattr(mcp_brain_process, "_wait_for_process_group_exit", process_group_exits_after_kill)
    try:
        mcp_brain_process.stop_just_started_process(process, expected_identity="owned-process")

        assert signals == [signal.SIGTERM, signal.SIGKILL]
        assert process.returncode == -signal.SIGKILL
    finally:
        if process.poll() is None:
            process.kill()
        process.wait(timeout=5)
        process.stdout.close()


def test_absent_leader_then_reused_group_never_receives_nonzero_signal(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A missing leader cannot authorize a PGID that becomes foreign before KILL."""
    from contextunity.cli.local import mcp_brain_process

    expected_identity = "owned-process"
    current_identity: str | None = None
    group_signals: list[signal.Signals | int] = []

    def signal_group(_process_group: int, signum: signal.Signals | int) -> None:
        group_signals.append(signum)

    def current_process_identity(_pid: int) -> str | None:
        return current_identity

    def process_group_did_not_exit(
        _process_group: int,
        *,
        timeout: float,
        leader: object | None = None,
    ) -> bool:
        nonlocal current_identity
        _ = timeout, leader
        current_identity = "foreign-process"
        return False

    monkeypatch.setattr(mcp_brain_process, "process_identity", current_process_identity)
    monkeypatch.setattr(mcp_brain_process.os, "killpg", signal_group)
    monkeypatch.setattr(mcp_brain_process, "_wait_for_process_group_exit", process_group_did_not_exit)

    with pytest.raises(RuntimeError, match="PID identity changed"):
        mcp_brain_process.stop_managed_process(7201, expected_identity)

    assert group_signals == []


def test_absent_leader_and_absent_group_finishes_without_nonzero_signal(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A missing group finishes cleanup through its zero-signal probe only."""
    from contextunity.cli.local import mcp_brain_process

    signals: list[signal.Signals | int] = []

    def signal_group(_process_group: int, signum: signal.Signals | int) -> None:
        signals.append(signum)
        if signum == 0:
            raise ProcessLookupError

    def missing_process_identity(_pid: int) -> None:
        return None

    monkeypatch.setattr(mcp_brain_process, "process_identity", missing_process_identity)
    monkeypatch.setattr(mcp_brain_process.os, "killpg", signal_group)

    mcp_brain_process.stop_managed_process(7201, "owned-process")

    assert signals == [0]
