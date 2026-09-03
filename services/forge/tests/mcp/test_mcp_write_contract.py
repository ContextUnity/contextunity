"""Local MCP write-contract admission regressions."""

from __future__ import annotations

import os
import shutil
from pathlib import Path
from typing import Never

import pytest
from support.mcp_write_contract import (
    DEFAULT_LOCAL_MCP_ENDPOINT,
    LOCAL_MCP_EXPECTED_ENDPOINT_ENV,
    LOCAL_MCP_WRITE_ENABLED_ENV,
    configure_local_mcp_client,
    current_process_identity,
    local_mcp_state_path,
    read_manifest_payload,
    schema_2_manifest,
    write_manifest_payload,
    write_schema_2_manifest,
)


def _unexpected_enqueue(**_kwargs: object) -> Never:
    pytest.fail("local MCP contract rejection must precede queue I/O")


def test_absent_local_context_preserves_nonlocal_write_admission(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.forge.mcp.write_contract import (
        LOCAL_MCP_EXPECTED_ENDPOINT_ENV,
        LOCAL_MCP_LEASE_ID_ENV,
        LOCAL_MCP_RUNTIME_DIR_ENV,
        LOCAL_MCP_RUNTIME_STATE_ENV,
        require_local_mcp_write_contract,
    )

    for name in (
        LOCAL_MCP_EXPECTED_ENDPOINT_ENV,
        LOCAL_MCP_LEASE_ID_ENV,
        LOCAL_MCP_RUNTIME_DIR_ENV,
        LOCAL_MCP_RUNTIME_STATE_ENV,
    ):
        monkeypatch.delenv(name, raising=False)

    assert require_local_mcp_write_contract() is None


@pytest.mark.parametrize(
    "mutation",
    ("alternate_endpoint", "copied_state", "parent_symlink", "oversize"),
)
def test_doc_enqueue_rejects_noncanonical_or_oversize_local_context_before_queue_io(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    mutation: str,
) -> None:
    from contextunity.forge.lab.mcp.tools import doc_job_tools
    from contextunity.forge.mcp.write_contract import McpWriteContractUnavailableError

    state_path = configure_local_mcp_client(monkeypatch, tmp_path)
    if mutation == "alternate_endpoint":
        monkeypatch.setenv(LOCAL_MCP_EXPECTED_ENDPOINT_ENV, "127.0.0.1:50152")
    elif mutation == "copied_state":
        copied_runtime = tmp_path / "copied-runtime"
        copied_runtime.mkdir(mode=0o700)
        copied = local_mcp_state_path(copied_runtime)
        shutil.copyfile(state_path, copied)
        copied.chmod(0o600)
        monkeypatch.setenv("CU_FORGE_LOCAL_MCP_RUNTIME_STATE", str(copied))
    elif mutation == "parent_symlink":
        linked_parent = tmp_path / "linked-runtime"
        linked_parent.symlink_to(tmp_path, target_is_directory=True)
        monkeypatch.setenv("CU_FORGE_LOCAL_MCP_RUNTIME_STATE", str(linked_parent / state_path.name))
        monkeypatch.setenv("CU_FORGE_LOCAL_MCP_RUNTIME_DIR", str(linked_parent))
    else:
        payload = read_manifest_payload(state_path)
        payload["padding"] = "x" * (64 * 1024)
        write_manifest_payload(state_path, payload)
        assert state_path.stat().st_size > 64 * 1024
    monkeypatch.setattr(doc_job_tools, "enqueue_doc_refresh_job", _unexpected_enqueue)

    with pytest.raises(McpWriteContractUnavailableError):
        doc_job_tools.enqueue_doc_refresh(paths=["docs/example.md"])


def test_doc_enqueue_rejects_wrong_persisted_endpoint_before_queue_io(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.forge.lab.mcp.tools import doc_job_tools
    from contextunity.forge.mcp.write_contract import McpWriteContractUnavailableError

    state_path = configure_local_mcp_client(monkeypatch, tmp_path)
    payload = read_manifest_payload(state_path)
    payload["endpoint"] = "127.0.0.1:50152"
    write_manifest_payload(state_path, payload)
    monkeypatch.setattr(doc_job_tools, "enqueue_doc_refresh_job", _unexpected_enqueue)

    with pytest.raises(McpWriteContractUnavailableError):
        doc_job_tools.enqueue_doc_refresh(paths=["docs/example.md"])


def test_doc_enqueue_rejects_canonical_manifest_symlink_before_queue_io(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.forge.lab.mcp.tools import doc_job_tools
    from contextunity.forge.mcp.write_contract import McpWriteContractUnavailableError
    from contextunity.forge.workspace import code_map_service

    state_path = configure_local_mcp_client(monkeypatch, tmp_path)
    target_runtime = tmp_path / "valid-target-runtime"
    target_runtime.mkdir(mode=0o700)
    target_path = local_mcp_state_path(target_runtime)
    shutil.copyfile(state_path, target_path)
    target_path.chmod(0o600)
    state_path.unlink()
    state_path.symlink_to(target_path)
    monkeypatch.setattr(doc_job_tools, "enqueue_doc_refresh_job", _unexpected_enqueue)
    monkeypatch.setattr(
        code_map_service,
        "_workspace",
        lambda: pytest.fail("canonical manifest symlink must reject before workspace I/O"),
    )

    with pytest.raises(McpWriteContractUnavailableError):
        doc_job_tools.enqueue_doc_refresh(paths=["docs/example.md"])
    with pytest.raises(McpWriteContractUnavailableError):
        code_map_service.code_map_build()


def test_promoted_local_lease_may_write_without_mcp_restart(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.forge.lab.mcp.tools import doc_job_tools

    configure_local_mcp_client(
        monkeypatch,
        tmp_path,
        active_contract="sha256:matching",
        client_contract="sha256:matching",
    )
    monkeypatch.setenv(LOCAL_MCP_WRITE_ENABLED_ENV, "0")
    expected = {"job_id": "job-promoted", "status": "queued"}

    def enqueue(**_kwargs: object) -> dict[str, str]:
        return expected

    monkeypatch.setattr(doc_job_tools, "enqueue_doc_refresh_job", enqueue)

    assert doc_job_tools.enqueue_doc_refresh(paths=["docs/example.md"]) == expected


@pytest.mark.parametrize(
    "mutation",
    ("missing", "tampered"),
)
def test_doc_enqueue_rejects_missing_or_tampered_operational_profile_before_queue_io(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    mutation: str,
) -> None:
    from contextunity.forge.lab.mcp.tools import doc_job_tools
    from contextunity.forge.mcp.write_contract import McpWriteContractUnavailableError

    configure_local_mcp_client(
        monkeypatch,
        tmp_path,
        active_contract="sha256:matching",
        client_contract="sha256:matching",
    )
    state_path = local_mcp_state_path(tmp_path)
    payload = read_manifest_payload(state_path)
    if mutation == "missing":
        payload.pop("operational_profile")
    else:
        profile = payload.get("operational_profile")
        assert isinstance(profile, dict)
        profile["global_limit"] = 13
    write_manifest_payload(state_path, payload)
    monkeypatch.setattr(doc_job_tools, "enqueue_doc_refresh_job", _unexpected_enqueue)

    with pytest.raises(McpWriteContractUnavailableError):
        doc_job_tools.enqueue_doc_refresh(paths=["docs/example.md"])


@pytest.mark.parametrize(
    ("section", "record", "field"),
    (
        ("capacity", None, "global_limit"),
        ("capacity", None, "heavy_limit"),
        ("capacity", None, "long_poll_limit"),
        ("operational_profile", None, "global_limit"),
        ("operational_profile", None, "heavy_limit"),
        ("operational_profile", None, "long_poll_limit"),
        ("operational_profile", None, "code_map_refresh_quiet_delay_ms"),
        ("operational_profile", None, "code_map_refresh_max_delay_ms"),
        ("operational_profile", None, "jobs_idle_poll_ms"),
        ("leases", "active", "pid"),
        ("leases", "client", "pid"),
        ("leases", "active", "acquired_order"),
        ("leases", "client", "acquired_order"),
    ),
)
def test_doc_enqueue_rejects_boolean_write_contract_integer_before_queue_io(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    section: str,
    record: str | None,
    field: str,
) -> None:
    from contextunity.forge.lab.mcp.tools import doc_job_tools
    from contextunity.forge.mcp.write_contract import McpWriteContractUnavailableError

    configure_local_mcp_client(monkeypatch, tmp_path)
    state_path = local_mcp_state_path(tmp_path)
    payload = read_manifest_payload(state_path)
    target = payload.get(section)
    assert isinstance(target, dict)
    if record is not None:
        target = target.get(record)
        assert isinstance(target, dict)
    target[field] = True
    write_manifest_payload(state_path, payload)
    monkeypatch.setattr(doc_job_tools, "enqueue_doc_refresh_job", _unexpected_enqueue)

    with pytest.raises(McpWriteContractUnavailableError):
        doc_job_tools.enqueue_doc_refresh(paths=["docs/example.md"])


def test_private_state_rejects_insecure_manifest_permissions(tmp_path: Path) -> None:
    from contextunity.forge.mcp.write_contract import (
        LocalMcpWriteContractContext,
        McpWriteContractUnavailableError,
        require_local_mcp_write_contract,
    )

    state_path = local_mcp_state_path(tmp_path)
    write_schema_2_manifest(
        state_path,
        active_contract="sha256:active",
        client_contract="sha256:client",
    )
    state_path.chmod(0o644)
    with pytest.raises(McpWriteContractUnavailableError):
        require_local_mcp_write_contract(
            LocalMcpWriteContractContext(
                runtime_state_path=state_path,
                runtime_dir=tmp_path,
                lease_id="client",
                expected_endpoint=DEFAULT_LOCAL_MCP_ENDPOINT,
            )
        )


def test_private_state_rejects_invalid_manifest_schema(tmp_path: Path) -> None:
    from contextunity.forge.mcp.write_contract import (
        LocalMcpWriteContractContext,
        McpWriteContractUnavailableError,
        require_local_mcp_write_contract,
    )

    state_path = local_mcp_state_path(tmp_path)
    write_schema_2_manifest(
        state_path,
        active_contract="sha256:active",
        client_contract="sha256:client",
    )
    payload = read_manifest_payload(state_path)
    payload["schema"] = "invalid"
    write_manifest_payload(state_path, payload)

    with pytest.raises(McpWriteContractUnavailableError):
        require_local_mcp_write_contract(
            LocalMcpWriteContractContext(
                runtime_state_path=state_path,
                runtime_dir=tmp_path,
                lease_id="client",
                expected_endpoint=DEFAULT_LOCAL_MCP_ENDPOINT,
            )
        )


def test_private_state_rejects_malformed_manifest_json(tmp_path: Path) -> None:
    from contextunity.forge.mcp.write_contract import (
        LocalMcpWriteContractContext,
        McpWriteContractUnavailableError,
        require_local_mcp_write_contract,
    )

    state_path = local_mcp_state_path(tmp_path)
    state_path.write_text("{malformed", encoding="utf-8")

    with pytest.raises(McpWriteContractUnavailableError):
        require_local_mcp_write_contract(
            LocalMcpWriteContractContext(
                runtime_state_path=state_path,
                runtime_dir=tmp_path,
                lease_id="client",
                expected_endpoint=DEFAULT_LOCAL_MCP_ENDPOINT,
            )
        )


def test_private_state_rejects_symlinked_manifest(tmp_path: Path) -> None:
    from contextunity.forge.mcp.write_contract import (
        LocalMcpWriteContractContext,
        McpWriteContractUnavailableError,
        require_local_mcp_write_contract,
    )

    target_path = tmp_path / "target.json"
    write_schema_2_manifest(
        target_path,
        active_contract="sha256:active",
        client_contract="sha256:client",
    )
    symlink_path = tmp_path / "manifest-link.json"
    symlink_path.symlink_to(target_path)

    with pytest.raises(McpWriteContractUnavailableError):
        require_local_mcp_write_contract(
            LocalMcpWriteContractContext(
                runtime_state_path=symlink_path,
                runtime_dir=tmp_path,
                lease_id="client",
                expected_endpoint=DEFAULT_LOCAL_MCP_ENDPOINT,
            )
        )


def test_explicit_local_write_context_enforces_the_same_lease_contract(tmp_path: Path) -> None:
    from contextunity.forge.mcp.write_contract import (
        LocalMcpWriteContractContext,
        McpWriteContractMismatchError,
        require_local_mcp_write_contract,
    )

    state_path = local_mcp_state_path(tmp_path)
    write_schema_2_manifest(
        state_path,
        active_contract="sha256:active",
        client_contract="sha256:client",
    )

    with pytest.raises(McpWriteContractMismatchError):
        require_local_mcp_write_contract(
            LocalMcpWriteContractContext(
                runtime_state_path=state_path,
                runtime_dir=tmp_path,
                lease_id="client",
                expected_endpoint=DEFAULT_LOCAL_MCP_ENDPOINT,
            )
        )


def test_forge_accepts_the_live_cli_runtime_state_schema(tmp_path: Path) -> None:
    from contextunity.cli.local import mcp_brain_state

    from contextunity.forge.mcp.write_contract import (
        LocalMcpWriteContractContext,
        require_local_mcp_write_contract,
    )

    contract = "sha256:current"
    lease_id = "live-client"
    state_path = mcp_brain_state.runtime_state_path("127.0.0.1:50151", runtime_dir=tmp_path)
    state = schema_2_manifest(active_contract=contract, client_contract=contract)
    client_lease = state["leases"]["client"]
    client_lease["client_name"] = "schema-contract-test"
    client_lease["acquired_order"] = 1
    client_lease.pop("worker_contract")
    state["pid"] = os.getpid()
    state["process_identity"] = current_process_identity()
    state["leases"] = {lease_id: client_lease}
    state["lease_sequence"] = 1
    mcp_brain_state.write_state(
        state_path,
        state,
    )

    assert (
        require_local_mcp_write_contract(
            LocalMcpWriteContractContext(
                runtime_state_path=state_path,
                runtime_dir=tmp_path,
                lease_id=lease_id,
                expected_endpoint="127.0.0.1:50151",
            )
        )
        == contract
    )
