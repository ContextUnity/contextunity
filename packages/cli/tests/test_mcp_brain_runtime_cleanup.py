"""Live process cleanup and identity-fence contracts for local MCP Brain."""

from __future__ import annotations

import subprocess
import sys
import time
from select import select

import pytest


def test_reused_process_identity_is_rejected_before_cleanup_signal() -> None:
    from contextunity.cli.local import mcp_brain_process, mcp_brain_state

    deadline_seconds = 6.0
    process = subprocess.Popen([sys.executable, "-c", "import signal; signal.pause()"], start_new_session=True)
    try:
        identity = mcp_brain_state.process_identity(process.pid)
        assert identity is not None

        with pytest.raises(RuntimeError, match="PID identity changed"):
            mcp_brain_process.stop_managed_process(process.pid, f"reused-{identity}")

        assert process.poll() is None
        started_at = time.monotonic()
        mcp_brain_process.stop_just_started_process(process, expected_identity=identity)
        assert time.monotonic() - started_at < deadline_seconds
        assert process.returncode is not None
    finally:
        if process.poll() is None:
            process.kill()
            process.wait(timeout=deadline_seconds)


def test_resistant_process_is_escalated_and_reaped_within_deadline() -> None:
    from contextunity.cli.local import mcp_brain_process, mcp_brain_state

    deadline_seconds = 6.0
    child = "import signal; signal.signal(signal.SIGTERM, signal.SIG_IGN); signal.pause()"
    program = (
        "import signal, subprocess, sys; "
        f"subprocess.Popen([sys.executable, '-c', {child!r}]); "
        "print('READY', flush=True); signal.pause()"
    )
    process = subprocess.Popen(
        [sys.executable, "-c", program],
        start_new_session=True,
        stdout=subprocess.PIPE,
        text=True,
    )
    try:
        assert process.stdout is not None
        readable, _, _ = select([process.stdout], [], [], deadline_seconds)
        assert readable == [process.stdout]
        assert process.stdout.readline() == "READY\n"
        identity = mcp_brain_state.process_identity(process.pid)
        assert identity is not None

        started_at = time.monotonic()
        mcp_brain_process.stop_just_started_process(process, expected_identity=identity)

        assert time.monotonic() - started_at < deadline_seconds
        assert process.returncode is not None
    finally:
        if process.poll() is None:
            process.kill()
            process.wait(timeout=deadline_seconds)
