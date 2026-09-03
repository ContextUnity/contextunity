"""Lease-local Forge worker semantic-token regressions."""

from __future__ import annotations

import asyncio
import hashlib
import json
import subprocess
from pathlib import Path
from types import SimpleNamespace

import pytest
from support.mcp_write_contract import (
    configure_local_mcp_worker,
    manifest_lease,
    read_manifest_payload,
    write_manifest_payload,
)


def _worker_token_payload() -> dict[str, object]:
    from contextunity.core.cell_source import CELL_SOURCE_COMMAND_SCHEMA, CELL_SOURCE_DELETE_SCHEMA

    from contextunity.forge.documentation.models import FORGE_DOCUMENT_RECORD_SCHEMA
    from contextunity.forge.documentation.normalization import (
        DOCUMENTATION_NORMALIZATION_PROFILE_ID,
        DOCUMENTATION_NORMALIZATION_PROFILE_VERSION,
    )
    from contextunity.forge.jobs.repository_contract import (
        FORGE_JOBS_CLAIM_LEASE_PROTOCOL,
        FORGE_JOBS_SCHEMA,
    )
    from contextunity.forge.jobs.worker import FORGE_MAINTENANCE_HANDLER_PROTOCOL
    from contextunity.forge.workspace.code_map.index_inventory import INDEX_VERSION
    from contextunity.forge.workspace.code_map.index_schema import SCHEMA_VERSION

    return {
        "code_map_index_version": INDEX_VERSION,
        "code_map_schema_version": SCHEMA_VERSION,
        "forge_jobs_claim_lease_protocol": FORGE_JOBS_CLAIM_LEASE_PROTOCOL,
        "forge_jobs_schema": FORGE_JOBS_SCHEMA,
        "forge_maintenance_handler_protocol": FORGE_MAINTENANCE_HANDLER_PROTOCOL,
        "persisted_document_contract": {
            "cell_source_command_schema": CELL_SOURCE_COMMAND_SCHEMA,
            "cell_source_delete_schema": CELL_SOURCE_DELETE_SCHEMA,
            "forge_document_record_schema": FORGE_DOCUMENT_RECORD_SCHEMA,
            "normalization_profile_id": DOCUMENTATION_NORMALIZATION_PROFILE_ID,
            "normalization_profile_version": DOCUMENTATION_NORMALIZATION_PROFILE_VERSION,
        },
    }


def _worker_token(payload: dict[str, object]) -> str:
    serialized = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode()
    return f"sha256:{hashlib.sha256(serialized).hexdigest()}"


def test_worker_fingerprint_hashes_the_exact_semantic_descriptor() -> None:
    from contextunity.forge.mcp import write_contract

    payload = _worker_token_payload()

    assert set(payload) == {
        "code_map_index_version",
        "code_map_schema_version",
        "forge_jobs_schema",
        "forge_jobs_claim_lease_protocol",
        "forge_maintenance_handler_protocol",
        "persisted_document_contract",
    }
    assert write_contract.local_mcp_forge_worker_fingerprint() == _worker_token(payload)


@pytest.mark.parametrize("component", ("index_version", "schema_version"))
def test_worker_fingerprint_changes_for_each_persisted_code_map_component(
    monkeypatch: pytest.MonkeyPatch,
    component: str,
) -> None:
    from contextunity.forge.mcp import write_contract
    from contextunity.forge.workspace.code_map import index_inventory, index_schema

    baseline = write_contract.local_mcp_forge_worker_fingerprint()
    if component == "index_version":
        monkeypatch.setattr(index_inventory, "INDEX_VERSION", "mutated-index-version")
    else:
        monkeypatch.setattr(index_schema, "SCHEMA_VERSION", "mutated-schema-version")

    assert write_contract.local_mcp_forge_worker_fingerprint() != baseline


@pytest.mark.parametrize("component", ("index_version", "schema_version"))
def test_worker_rejects_code_map_contract_drift_before_readiness_lock_claim_or_work(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    component: str,
) -> None:
    from contextunity.cli.local import forge_jobs_worker

    from contextunity.forge.mcp import write_contract
    from contextunity.forge.workspace.code_map import index_inventory, index_schema

    configure_local_mcp_worker(
        monkeypatch,
        tmp_path,
        worker_contract=write_contract.local_mcp_forge_worker_fingerprint(),
    )
    if component == "index_version":
        monkeypatch.setattr(index_inventory, "INDEX_VERSION", "mutated-index-version")
    else:
        monkeypatch.setattr(index_schema, "SCHEMA_VERSION", "mutated-schema-version")

    def fail_if_called(*_args: object, **_kwargs: object) -> None:
        pytest.fail("drifted worker must reject before activation, lock, claim, or work")

    from contextunity.cli.local import activation

    from contextunity.forge.jobs import worker

    monkeypatch.setattr(activation, "activate_local_service_config", fail_if_called)
    monkeypatch.setattr(worker, "run_worker", fail_if_called)

    with pytest.raises(write_contract.McpWriteContractUnavailableError):
        forge_jobs_worker.run_local_forge_jobs_worker(once=True, poll_seconds=0.0)


def test_inherited_worker_contract_requires_and_returns_active_fingerprint(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.forge.mcp.write_contract import (
        McpWriteContractUnavailableError,
        require_inherited_local_mcp_write_contract,
    )

    configure_local_mcp_worker(monkeypatch, tmp_path, worker_contract="sha256:worker")
    assert require_inherited_local_mcp_write_contract() == "sha256:matching"

    monkeypatch.delenv("CU_FORGE_LOCAL_MCP_LEASE_ID")
    with pytest.raises(McpWriteContractUnavailableError):
        require_inherited_local_mcp_write_contract()


@pytest.mark.parametrize(
    ("mutation", "expected"),
    [
        ("missing", "sha256:worker"),
        ("forged", "sha256:worker"),
        ("stale", "sha256:replacement"),
        ("mismatched", "sha256:replacement"),
    ],
)
def test_inherited_worker_contract_rejects_invalid_lease_or_semantic_token(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    mutation: str,
    expected: str,
) -> None:
    from contextunity.forge.mcp import write_contract

    state_path = configure_local_mcp_worker(monkeypatch, tmp_path, worker_contract="sha256:worker")
    monkeypatch.setattr(write_contract, "local_mcp_forge_worker_fingerprint", lambda: expected)
    if mutation == "missing":
        monkeypatch.delenv("CU_FORGE_LOCAL_MCP_WORKER_CONTRACT")
    elif mutation == "forged":
        monkeypatch.setenv("CU_FORGE_LOCAL_MCP_WORKER_CONTRACT", "sha256:forged")
    elif mutation == "stale":
        payload = read_manifest_payload(state_path)
        manifest_lease(payload, "client")["worker_contract"] = "sha256:stale"
        write_manifest_payload(state_path, payload)

    with pytest.raises(write_contract.McpWriteContractUnavailableError):
        write_contract.require_inherited_local_mcp_worker_contract()


def test_inherited_worker_contract_returns_the_matching_semantic_token(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.forge.mcp import write_contract

    configure_local_mcp_worker(monkeypatch, tmp_path, worker_contract="sha256:worker")
    monkeypatch.setattr(
        write_contract,
        "local_mcp_forge_worker_fingerprint",
        lambda: "sha256:worker",
    )

    assert write_contract.require_inherited_local_mcp_worker_contract() == "sha256:worker"


def test_supervisor_propagates_the_lease_worker_token_to_its_worker(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.cli.local import mcp_brain_runtime, mcp_supervisor, runtime_env
    from contextunity.cli.local.mcp_brain_runtime import BrainLease

    from contextunity.forge.mcp.write_contract import LocalMcpWriteContractContext

    captured: dict[str, str] = {}

    class StopAfterWorkerEnvironment(RuntimeError):
        pass

    class Owner:
        dev_mode = True

        def __init__(self) -> None:
            self.subprocesses: dict[str, subprocess.Popen[bytes]] = {}
            self.reader_tasks: dict[str, asyncio.Task[None]] = {}
            self.shutdown_event = asyncio.Event()
            self.mcp_brain_lease: BrainLease | None = BrainLease(
                endpoint="127.0.0.1:50151",
                lease_id="lease-1",
                runtime_dir=tmp_path,
                started=False,
                worker_contract="sha256:worker-token",
            )

        @property
        def workspace_root(self) -> Path:
            return tmp_path

        def start_service_subprocess(
            self,
            name: str,
            cmd: list[str],
            cwd: str | None = None,
        ) -> subprocess.Popen[bytes]:
            _ = name, cmd, cwd
            raise AssertionError("worker environment capture must precede process startup")

        async def stream_output(self, name: str, proc: subprocess.Popen[bytes]) -> None:
            _ = name, proc
            return None

        def start_forge_mcp(
            self,
            mode: str,
            *,
            write_contract_context: LocalMcpWriteContractContext,
            write_enabled: bool,
        ) -> str:
            _ = mode, write_contract_context, write_enabled
            raise AssertionError("the standalone start function is under test")

        async def ensure_mcp_brain(self) -> bool:
            return True

        async def shutdown(self) -> None:
            return None

    def capture_worker_environment(*, env_overrides: dict[str, str], **_kwargs: object) -> None:
        captured.update(env_overrides)
        raise StopAfterWorkerEnvironment()

    def platform_secret(_endpoint: str, *, runtime_dir: Path) -> str:
        return "secret"

    def read_bearer(*, platform_secret: str) -> str:
        _ = platform_secret
        return "read"

    def worker_bearer(*, platform_secret: str) -> str:
        _ = platform_secret
        return "write"

    def worker_runtime_env(*, workspace_root: Path) -> dict[str, str]:
        _ = workspace_root
        return {}

    def operational_env(_endpoint: str, *, runtime_dir: Path) -> dict[str, str]:
        _ = runtime_dir
        return {}

    monkeypatch.setattr(mcp_supervisor, "is_forge_available", lambda: True)
    monkeypatch.setattr(mcp_supervisor, "local_mcp_platform_secret", platform_secret)
    monkeypatch.setattr(mcp_supervisor, "mint_local_forge_docs_read_bearer", read_bearer)
    monkeypatch.setattr(mcp_supervisor, "mint_local_forge_docs_service_bearer", worker_bearer)
    monkeypatch.setattr(mcp_supervisor, "build_mcp_runtime_env_overrides", worker_runtime_env)
    monkeypatch.setattr(mcp_brain_runtime, "runtime_operational_env", operational_env)
    monkeypatch.setattr(
        mcp_supervisor,
        "start_forge_jobs_worker_service",
        capture_worker_environment,
    )
    monkeypatch.setattr(
        "contextunity.cli.config.get_cli_config",
        lambda: SimpleNamespace(forge=SimpleNamespace(mcp_brain_runtime_dir=tmp_path)),
    )
    monkeypatch.setattr(
        runtime_env,
        "local_mcp_brain_url",
        lambda: "127.0.0.1:50151",
    )
    owner = Owner()
    context = LocalMcpWriteContractContext(
        runtime_state_path=tmp_path / "mcp-brain-93ffdb4b6f18e88b.json",
        runtime_dir=tmp_path,
        lease_id="lease-1",
        expected_endpoint="127.0.0.1:50151",
    )

    with pytest.raises(StopAfterWorkerEnvironment):
        mcp_supervisor.start_forge_mcp(
            owner,
            "subprocess",
            write_contract_context=context,
            write_enabled=True,
        )

    assert captured["CU_FORGE_LOCAL_MCP_WORKER_CONTRACT"] == "sha256:worker-token"
    assert captured["CU_FORGE_LOCAL_MCP_EXPECTED_ENDPOINT"] == "127.0.0.1:50151"
