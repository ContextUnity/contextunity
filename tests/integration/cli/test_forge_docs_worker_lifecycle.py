"""Cross-process stdio teardown evidence for the public local MCP CLI."""

from __future__ import annotations

import json
import os
import selectors
import signal
import socket
import subprocess
import sys
import time
from pathlib import Path
from typing import TypeGuard

import pytest

pytestmark = pytest.mark.forge_mcp


@pytest.mark.integration
def test_local_jobs_worker_subprocess_fails_fast_without_inherited_contract() -> None:
    from contextunity.forge.mcp.write_contract import (
        LOCAL_MCP_LEASE_ID_ENV,
        LOCAL_MCP_RUNTIME_STATE_ENV,
        LOCAL_MCP_WRITE_ENABLED_ENV,
    )

    env = os.environ.copy()
    for name in (
        LOCAL_MCP_LEASE_ID_ENV,
        LOCAL_MCP_RUNTIME_STATE_ENV,
        LOCAL_MCP_WRITE_ENABLED_ENV,
    ):
        env.pop(name, None)

    completed = subprocess.run(
        [sys.executable, "-m", "contextunity.cli.local.forge_jobs_worker"],
        env=env,
        capture_output=True,
        check=False,
        timeout=10,
    )

    assert completed.returncode != 0
    assert b"RuntimeWarning" not in completed.stderr


def _is_object_dict(value: object) -> TypeGuard[dict[str, object]]:
    return isinstance(value, dict)


def _is_object_list(value: object) -> TypeGuard[list[object]]:
    return isinstance(value, list)


@pytest.mark.integration
def test_real_stdio_mcp_shutdown_writes_only_json_rpc_to_stdout(tmp_path: Path) -> None:
    """Operational teardown output must not corrupt the FastMCP stdio stream."""
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as port_probe:
        port_probe.bind(("127.0.0.1", 0))
        brain_port = port_probe.getsockname()[1]
    env = os.environ.copy()
    env.update(
        {
            "CU_FORGE_MCP_BRAIN_PORT": str(brain_port),
            "CU_FORGE_MCP_RUNTIME_BASE_DIR": str(tmp_path),
            "CU_BRAIN_SQLITE_PATH": str(tmp_path / "brain.sqlite3"),
        }
    )
    process = subprocess.Popen(
        [sys.executable, "-c", "from contextunity.cli.main import app; app()", "local", "mcp"],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        env=env,
    )
    stdin = process.stdin
    stdout = process.stdout
    stderr = process.stderr
    assert stdin is not None
    assert stdout is not None
    assert stderr is not None
    stdout_lines: list[bytes] = []
    stderr_chunks: list[bytes] = []
    stdout_buffer = b""
    selector = selectors.DefaultSelector()
    selector.register(stdout, selectors.EVENT_READ, "stdout")
    selector.register(stderr, selectors.EVENT_READ, "stderr")
    leader_pid = process.pid
    docs_worker_descendant_pid: int | None = None
    production_cleanup_observed = False

    def descendant_pids(root_pid: int) -> list[int]:
        pending = [root_pid]
        descendants: list[int] = []
        while pending:
            parent_pid = pending.pop()
            try:
                child_text = Path(f"/proc/{parent_pid}/task/{parent_pid}/children").read_text(encoding="utf-8")
            except FileNotFoundError:
                continue
            children = [int(value) for value in child_text.split()]
            descendants.extend(children)
            pending.extend(children)
        return descendants

    def process_state(pid: int) -> str | None:
        try:
            return Path(f"/proc/{pid}/stat").read_text(encoding="utf-8").split()[2]
        except FileNotFoundError:
            return None

    def failure_evidence() -> str:
        stderr_text = b"".join(stderr_chunks)[-4096:].decode("utf-8", errors="replace")
        return f"exit_status={process.poll()!r}; stderr={stderr_text!r}"

    def request(payload: dict[str, object]) -> dict[str, object]:
        nonlocal stdout_buffer
        stdin.write((json.dumps(payload) + "\n").encode())
        stdin.flush()
        deadline = time.monotonic() + 10
        while True:
            if b"\n" in stdout_buffer:
                line, stdout_buffer = stdout_buffer.split(b"\n", maxsplit=1)
                line += b"\n"
                assert line, "stdio MCP closed stdout"
                stdout_lines.append(line)
                response: object = json.loads(line)
                assert _is_object_dict(response)
                if response.get("id") == payload["id"]:
                    return response
            remaining = deadline - time.monotonic()
            assert remaining > 0, f"stdio MCP response timed out; {failure_evidence()}"
            ready = selector.select(timeout=remaining)
            assert ready, f"stdio MCP response timed out; {failure_evidence()}"
            for key, _ in ready:
                data = os.read(key.fd, 4096)
                if key.data == "stderr":
                    stderr_chunks.append(data)
                else:
                    assert data, f"stdio MCP closed stdout; {failure_evidence()}"
                    stdout_buffer += data

    try:
        initialize = request(
            {
                "jsonrpc": "2.0",
                "id": 1,
                "method": "initialize",
                "params": {
                    "protocolVersion": "2025-06-18",
                    "capabilities": {},
                    "clientInfo": {"name": "stdio-protocol-test", "version": "1"},
                },
            }
        )
        assert "result" in initialize
        stdin.write(
            (json.dumps({"jsonrpc": "2.0", "method": "notifications/initialized", "params": {}}) + "\n").encode()
        )
        stdin.flush()
        tools = request({"jsonrpc": "2.0", "id": 2, "method": "tools/list", "params": {}})
        result = tools.get("result")
        assert _is_object_dict(result)
        tool_definitions = result.get("tools")
        assert _is_object_list(tool_definitions)
        tool_names = {tool.get("name") for value in tool_definitions if _is_object_dict(value) for tool in (value,)}
        assert {"search_docs", "get_doc"} <= tool_names

        def call_tool(call_id: int, name: str, arguments: dict[str, object]) -> tuple[dict[str, object], str]:
            response = request(
                {
                    "jsonrpc": "2.0",
                    "id": call_id,
                    "method": "tools/call",
                    "params": {"name": name, "arguments": arguments},
                }
            )
            result = response.get("result")
            assert _is_object_dict(result)
            content = result.get("content")
            assert _is_object_list(content) and content
            first_content = content[0]
            assert _is_object_dict(first_content)
            text = first_content.get("text")
            assert isinstance(text, str)
            return result, text

        search_result, search_text = call_tool(3, "search_docs", {"query": "ContextUnity", "limit": 1})
        assert search_result.get("isError") is not True
        search_payload: object = json.loads(search_text)
        assert _is_object_dict(search_payload)
        items = search_payload.get("items")
        assert _is_object_list(items)
        source_path = items[0].get("source_path") if items and _is_object_dict(items[0]) else "docs/missing.md"
        assert isinstance(source_path, str)

        get_result, get_text = call_tool(4, "get_doc", {"source_path": source_path, "limit": 1})
        if items:
            assert get_result.get("isError") is not True
            assert json.loads(get_text).get("records")
        else:
            assert get_result.get("isError") is True
            assert get_text

        # A successful JSON-RPC tools call is the launcher's readiness barrier:
        # it starts the worker before it starts the Forge stdio child.
        for pid in descendant_pids(process.pid):
            try:
                command = Path(f"/proc/{pid}/cmdline").read_bytes()
            except FileNotFoundError:
                continue
            if b"forge_jobs_worker" in command:
                docs_worker_descendant_pid = pid
                break
        assert docs_worker_descendant_pid is not None, "stdio MCP did not start the docs worker descendant"
        worker_environment = {
            entry.partition(b"=")[0]: entry.partition(b"=")[2]
            for entry in Path(f"/proc/{docs_worker_descendant_pid}/environ").read_bytes().split(b"\0")
            if b"=" in entry
        }
        assert worker_environment[b"CU_FORGE_LOCAL_MCP_LEASE_ID"]
        assert worker_environment[b"FORGE_DOCS_SERVICE_BEARER"]

        shutdown_deadline = time.monotonic() + 2
        process.terminate()
        remaining = shutdown_deadline - time.monotonic()
        assert remaining > 0, "production stdio shutdown exceeded its cleanup deadline"
        _ = process.wait(timeout=remaining)
        while time.monotonic() < shutdown_deadline:
            leader_state = process_state(leader_pid)
            descendant_state = process_state(docs_worker_descendant_pid)
            if leader_state is None and descendant_state is None:
                production_cleanup_observed = True
                break
            time.sleep(0.01)
        assert process_state(leader_pid) is None, "production stdio cleanup left the MCP leader running or zombie"
        assert process_state(docs_worker_descendant_pid) is None, (
            "production stdio cleanup left the credential-bearing docs-worker descendant running or zombie"
        )
        assert production_cleanup_observed
    finally:
        selector.close()
        try:
            if process.poll() is None:
                process.kill()
            fallback_deadline = time.monotonic() + 2
            remaining = fallback_deadline - time.monotonic()
            assert remaining > 0, "fallback MCP leader teardown exceeded its cleanup deadline"
            _ = process.wait(timeout=remaining)
            if not production_cleanup_observed and docs_worker_descendant_pid is not None:
                try:
                    os.kill(docs_worker_descendant_pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
            stdout_lines.extend(stdout.read().splitlines(keepends=True))
            stderr_chunks.append(stderr.read())
        finally:
            stdin.close()
            stdout.close()
            stderr.close()

    assert stdout_lines
    for line in stdout_lines:
        assert line.strip()
        assert json.loads(line).get("jsonrpc") == "2.0"
