"""Shared local MCP Brain lifecycle contracts."""

from __future__ import annotations

import ast
import json
import os
import subprocess
import sys
import time
from pathlib import Path

import pytest


class _FakeProcess:
    def __init__(self, pid: int) -> None:
        self.pid = pid
        self.returncode: int | None = None

    def poll(self) -> int | None:
        return self.returncode

    def terminate(self) -> None:
        self.returncode = 0

    def kill(self) -> None:
        self.returncode = -9

    def wait(self, timeout: float | None = None) -> int:
        _ = timeout
        assert self.returncode is not None
        return self.returncode


def test_runtime_state_rejects_malformed_field_types(tmp_path: Path) -> None:
    from contextunity.cli.local import mcp_brain_runtime as runtime

    state_path = tmp_path / "runtime.json"
    state_path.write_text(
        json.dumps(
            {
                "schema": 1,
                "endpoint": "127.0.0.1:50151",
                "fingerprint": "current",
                "pid": "not-an-integer",
                "process_identity": "proc-7001",
                "leases": {},
            }
        )
    )

    assert runtime._read_state(state_path) is None


def test_write_contract_fingerprint_covers_admission_guard(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.cli.local import mcp_brain_runtime as runtime

    guard_module = "contextunity.forge.mcp.write_contract"
    assert guard_module in runtime._WRITE_CONTRACT_MODULES
    signatures = {
        module_name: [(module_name, "module.py", "baseline")] for module_name in runtime._WRITE_CONTRACT_MODULES
    }

    def embedding_profile() -> dict[str, object]:
        return {"model": "test"}

    def source_signature(
        module_name: str,
        _relative_paths: tuple[str, ...],
    ) -> list[tuple[str, str, str]]:
        return signatures[module_name]

    monkeypatch.setattr(runtime, "_embedding_profile", embedding_profile)
    monkeypatch.setattr(runtime, "_source_signature", source_signature)

    before = runtime._runtime_fingerprint()
    signatures[guard_module] = [(guard_module, "write_contract.py", "changed")]

    assert runtime._runtime_fingerprint() != before


def test_write_contract_package_inventory_resolves_only_exact_files() -> None:
    from contextunity.cli.local import mcp_brain_runtime as runtime

    assert dict(runtime._WRITE_CONTRACT_SOURCES)["contextunity.forge.documentation"] == (
        "__init__.py",
        "contracts.py",
        "jobs.py",
        "models.py",
        "normalization.py",
        "refresh.py",
        "service.py",
        "sources.py",
    )
    for module_name, relative_paths in runtime._WRITE_CONTRACT_SOURCES:
        signature = runtime._source_signature(module_name, relative_paths)
        expected_names = relative_paths or (signature[0][1],)

        assert tuple(item[1] for item in signature) == expected_names
        assert all(len(item[2]) == 64 for item in signature)


@pytest.mark.parametrize("relative_path", ("models.py", "normalization.py"))
def test_write_contract_fingerprint_covers_document_normalization_dependencies(
    monkeypatch: pytest.MonkeyPatch,
    relative_path: str,
) -> None:
    from contextunity.cli.local import mcp_brain_runtime as runtime

    documentation_module = "contextunity.forge.documentation"
    signatures = {
        module_name: [
            (module_name, path, "baseline") for path in relative_paths or ("module.py",)
        ]
        for module_name, relative_paths in runtime._WRITE_CONTRACT_SOURCES
    }

    def embedding_profile() -> dict[str, object]:
        return {"model": "test"}

    def source_signature(
        module_name: str,
        _relative_paths: tuple[str, ...],
    ) -> list[tuple[str, str, str]]:
        return signatures[module_name]

    monkeypatch.setattr(runtime, "_embedding_profile", embedding_profile)
    monkeypatch.setattr(
        runtime,
        "_source_signature",
        source_signature,
    )

    before = runtime._runtime_fingerprint()
    signatures[documentation_module] = [
        (module_name, path, "changed" if path == relative_path else digest)
        for module_name, path, digest in signatures[documentation_module]
    ]

    assert runtime._runtime_fingerprint() != before


def test_write_contract_fingerprint_covers_all_admission_callers() -> None:
    from contextunity.cli.local import mcp_brain_runtime as runtime

    repository_root = Path(__file__).parents[3]
    source_roots = (
        repository_root / "packages/cli/src/contextunity",
        repository_root / "services/forge/src/contextunity",
    )
    admission_callers: set[str] = set()
    for source_root in source_roots:
        for source_path in source_root.rglob("*.py"):
            parsed = ast.parse(source_path.read_text(encoding="utf-8"), filename=str(source_path))
            if any(
                isinstance(node, ast.Call)
                and isinstance(node.func, ast.Name)
                and node.func.id
                in {
                    "require_inherited_local_mcp_write_contract",
                    "require_local_mcp_write_contract",
                }
                for node in ast.walk(parsed)
            ):
                relative = source_path.relative_to(source_root).with_suffix("")
                admission_callers.add("contextunity." + ".".join(relative.parts))

    uncovered = {
        module_name
        for module_name in admission_callers
        if not any(
            module_name == inventory_root or module_name.startswith(f"{inventory_root}.")
            for inventory_root in runtime._WRITE_CONTRACT_MODULES
        )
    }

    assert not uncovered


def test_two_leases_share_one_brain_and_last_release_stops_it(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.cli.local import mcp_brain_runtime as runtime

    process = _FakeProcess(7101)
    starts: list[int] = []
    stops: list[int] = []
    reachable = False

    def probe(_endpoint: str) -> tuple[bool, str]:
        return reachable, "ready" if reachable else "down"

    def start(_log_path: Path) -> _FakeProcess:
        nonlocal reachable
        starts.append(process.pid)
        reachable = True
        return process

    def stop(pid: int, _identity: str) -> None:
        nonlocal reachable
        stops.append(pid)
        reachable = False

    monkeypatch.setattr(runtime, "check_endpoint_reachable", probe)
    monkeypatch.setattr(runtime, "_runtime_fingerprint", lambda: "current")
    monkeypatch.setattr(runtime, "_process_identity", lambda pid: f"proc-{pid}")
    monkeypatch.setattr(runtime, "_start_brain", start)
    monkeypatch.setattr(runtime, "_stop_managed_process", stop)

    first = runtime.acquire_brain_lease("127.0.0.1:50151", runtime_dir=tmp_path)
    second = runtime.acquire_brain_lease("127.0.0.1:50151", runtime_dir=tmp_path)

    assert starts == [7101]
    assert first.runtime_alive()
    reachable = False
    assert not first.runtime_alive()
    reachable = True
    first.release()
    assert stops == []
    second.release()
    assert stops == [7101]


def test_final_owner_reaps_started_brain_through_process_handle(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.cli.local import mcp_brain_runtime as runtime

    class _StartedProcess(_FakeProcess):
        terminated = False
        waited = False

        def terminate(self) -> None:
            self.terminated = True

        def kill(self) -> None:
            raise AssertionError("graceful termination should be sufficient")

        def wait(self, timeout: float | None = None) -> int:
            assert timeout == 5.0
            self.waited = True
            self.returncode = 0
            return 0

    process = _StartedProcess(7102)
    reachable = False

    def probe(_endpoint: str) -> tuple[bool, str]:
        return reachable, "ready" if reachable else "down"

    def start(_log_path: Path) -> _StartedProcess:
        nonlocal reachable
        reachable = True
        return process

    def reject_pid_only_stop(*_args: object) -> None:
        raise AssertionError("final owner must reap through its process handle")

    monkeypatch.setattr(runtime, "check_endpoint_reachable", probe)
    monkeypatch.setattr(runtime, "_runtime_fingerprint", lambda: "current")
    monkeypatch.setattr(runtime, "_process_identity", lambda pid: f"proc-{pid}")
    monkeypatch.setattr(runtime, "_start_brain", start)
    monkeypatch.setattr(runtime, "_stop_managed_process", reject_pid_only_stop)

    lease = runtime.acquire_brain_lease("127.0.0.1:50151", runtime_dir=tmp_path)
    lease.release()

    assert process.terminated
    assert process.waited
    assert not runtime.runtime_state_path("127.0.0.1:50151", runtime_dir=tmp_path).exists()


def test_final_owner_reaps_real_subprocess_within_client_grace(tmp_path: Path) -> None:
    """Final release must finish before the MCP client's two-second kill fallback."""
    from contextunity.cli.local import mcp_brain_runtime as runtime

    endpoint = "127.0.0.1:50151"
    state_path = runtime.runtime_state_path(endpoint, runtime_dir=tmp_path)
    process = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"])
    try:
        process_identity = runtime._process_identity(process.pid)
        borrower_identity = runtime._process_identity(os.getpid())
        assert process_identity is not None
        assert borrower_identity is not None
        state_path.write_text(
            json.dumps(
                {
                    "schema": 1,
                    "endpoint": endpoint,
                    "fingerprint": "current",
                    "pid": process.pid,
                    "process_identity": process_identity,
                    "leases": {
                        "owner": {
                            "pid": os.getpid(),
                            "process_identity": borrower_identity,
                        }
                    },
                }
            )
        )
        lease = runtime.BrainLease(
            endpoint=endpoint,
            lease_id="owner",
            runtime_dir=tmp_path,
            started=True,
            _owned_process=process,
        )

        started_at = time.monotonic()
        lease.release()

        assert time.monotonic() - started_at < 2.0
        assert process.returncode is not None
        assert not state_path.exists()
    finally:
        if process.poll() is None:
            process.kill()
            process.wait(timeout=5)


def test_different_write_contract_attaches_without_restarting_managed_brain(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.cli.local import mcp_brain_runtime as runtime

    state_path = runtime.runtime_state_path("127.0.0.1:50151", runtime_dir=tmp_path)
    state_path.parent.mkdir(parents=True, exist_ok=True)
    state_path.write_text(
        json.dumps(
            {
                "schema": 1,
                "endpoint": "127.0.0.1:50151",
                "fingerprint": "sha256:old",
                "pid": 7001,
                "process_identity": "proc-7001",
                "leases": {
                    "active": {
                        "pid": 7101,
                        "process_identity": "proc-7101",
                        "write_contract": "sha256:old",
                        "client_name": "cursor-agent",
                        "acquired_order": 1,
                    }
                },
                "lease_sequence": 1,
            }
        )
    )
    stopped: list[int] = []

    monkeypatch.setattr(runtime, "check_endpoint_reachable", lambda _endpoint: (True, "ready"))
    monkeypatch.setattr(runtime, "_runtime_fingerprint", lambda: "sha256:current")
    monkeypatch.setattr(runtime, "_process_identity", lambda pid: f"proc-{pid}")
    monkeypatch.setattr(runtime, "_stop_managed_process", lambda pid, _identity: stopped.append(pid))

    lease = runtime.acquire_brain_lease("127.0.0.1:50151", runtime_dir=tmp_path)

    assert stopped == []
    assert lease.started is False
    assert lease.write_enabled is False
    state = json.loads(state_path.read_text())
    assert state["pid"] == 7001
    assert state["schema"] == 1
    assert state["fingerprint"] == "sha256:old"
    assert state["leases"][lease.lease_id]["write_contract"] == "sha256:current"
    lease.release()


def test_releasing_active_writer_withholds_incompatible_borrower_promotion(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.cli.local import mcp_brain_runtime as runtime

    endpoint = "127.0.0.1:50151"
    state_path = runtime.runtime_state_path(endpoint, runtime_dir=tmp_path)
    fingerprint = "sha256:old"
    reachable = False
    starts: list[int] = []

    def probe(_endpoint: str) -> tuple[bool, str]:
        return reachable, "ready" if reachable else "down"

    def start(_log_path: Path) -> _FakeProcess:
        nonlocal reachable
        pid = 7001 + len(starts)
        starts.append(pid)
        reachable = True
        return _FakeProcess(pid)

    def stop(_pid: int, _identity: str) -> None:
        nonlocal reachable
        reachable = False

    monkeypatch.setattr(runtime, "check_endpoint_reachable", probe)
    monkeypatch.setattr(runtime, "_runtime_fingerprint", lambda: fingerprint)
    monkeypatch.setattr(runtime, "_process_identity", lambda pid: f"proc-{pid}")
    monkeypatch.setattr(runtime, "_start_brain", start)
    monkeypatch.setattr(runtime, "_stop_managed_process", stop)

    active = runtime.acquire_brain_lease(endpoint, runtime_dir=tmp_path)
    assert active.write_enabled is True

    fingerprint = "sha256:next"
    first_borrower = runtime.acquire_brain_lease(endpoint, runtime_dir=tmp_path)
    second_borrower = runtime.acquire_brain_lease(endpoint, runtime_dir=tmp_path)
    assert first_borrower.write_enabled is False
    assert second_borrower.write_enabled is False

    active.release()

    state = json.loads(state_path.read_text())
    assert state["pid"] == 7001
    assert state["fingerprint"] == "sha256:old"
    assert set(state["leases"]) == {first_borrower.lease_id, second_borrower.lease_id}
    assert first_borrower.write_enabled is False
    assert second_borrower.write_enabled is False

    next_borrower = runtime.acquire_brain_lease(endpoint, runtime_dir=tmp_path)
    assert next_borrower.write_enabled is False
    assert json.loads(state_path.read_text())["fingerprint"] == "sha256:old"

    first_borrower.release()
    second_borrower.release()
    next_borrower.release()
    assert not state_path.exists()

    controlled = runtime.acquire_brain_lease(endpoint, runtime_dir=tmp_path)
    assert starts == [7001, 7002]
    assert controlled.write_enabled is True
    assert json.loads(state_path.read_text())["fingerprint"] == "sha256:next"
    controlled.release()


def test_started_brain_is_stopped_when_state_publication_is_interrupted(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.cli.local import mcp_brain_runtime as runtime

    class _Interrupted(BaseException):
        pass

    class _StartedProcess(_FakeProcess):
        terminated = False
        waited = False

        def terminate(self) -> None:
            self.terminated = True

        def kill(self) -> None:
            raise AssertionError("graceful termination should be sufficient")

        def wait(self, timeout: float | None = None) -> int:
            assert timeout == 5.0
            self.waited = True
            self.returncode = 0
            return 0

    process = _StartedProcess(7003)
    state_path = runtime.runtime_state_path("127.0.0.1:50151", runtime_dir=tmp_path)

    def interrupt_state_publication(*_args: object) -> None:
        raise _Interrupted

    def reject_pid_only_stop(*_args: object) -> None:
        raise AssertionError("owned child must use process handle")

    monkeypatch.setattr(runtime, "check_endpoint_reachable", lambda _endpoint: (False, "down"))
    monkeypatch.setattr(runtime, "_runtime_fingerprint", lambda: "current")
    monkeypatch.setattr(runtime, "_start_brain", lambda _log_path: process)
    monkeypatch.setattr(runtime, "_wait_until_reachable", lambda *_args: None)
    monkeypatch.setattr(runtime, "_process_identity", lambda pid: f"proc-{pid}")
    monkeypatch.setattr(runtime, "_stop_managed_process", reject_pid_only_stop)
    monkeypatch.setattr(runtime, "_write_state", interrupt_state_publication)

    with pytest.raises(_Interrupted):
        runtime.acquire_brain_lease("127.0.0.1:50151", runtime_dir=tmp_path)

    assert process.terminated
    assert process.waited
    assert not state_path.exists()


def test_reachable_unmanaged_endpoint_is_rejected(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.cli.local import mcp_brain_runtime as runtime

    monkeypatch.setattr(
        runtime,
        "check_endpoint_reachable",
        lambda _endpoint: (True, "ready"),
    )
    monkeypatch.setattr(runtime, "_runtime_fingerprint", lambda: "current")

    with pytest.raises(RuntimeError, match="not managed by the local MCP runtime"):
        runtime.acquire_brain_lease("127.0.0.1:50151", runtime_dir=tmp_path)


def test_dead_borrower_lease_is_pruned(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.cli.local import mcp_brain_runtime as runtime

    state_path = runtime.runtime_state_path("127.0.0.1:50151", runtime_dir=tmp_path)
    state_path.parent.mkdir(parents=True, exist_ok=True)
    state_path.write_text(
        json.dumps(
            {
                "schema": 1,
                "endpoint": "127.0.0.1:50151",
                "fingerprint": "current",
                "pid": 7001,
                "process_identity": "proc-7001",
                "leases": {"dead": {"pid": 9999, "process_identity": "gone"}},
            }
        )
    )
    monkeypatch.setattr(runtime, "check_endpoint_reachable", lambda _endpoint: (True, "ready"))
    monkeypatch.setattr(runtime, "_runtime_fingerprint", lambda: "current")
    monkeypatch.setattr(
        runtime,
        "_process_identity",
        lambda pid: None if pid == 9999 else f"proc-{pid}",
    )

    lease = runtime.acquire_brain_lease("127.0.0.1:50151", runtime_dir=tmp_path)

    state = json.loads(state_path.read_text())
    assert state["schema"] == 1
    assert "dead" not in state["leases"]
    assert len(state["leases"]) == 1
    monkeypatch.setattr(runtime, "_stop_managed_process", lambda *_args: None)
    lease.release()
