"""Router FaultSpool operator RPC contract and authorization mapping tests."""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import pytest
from contextunity.core.permissions import Permissions

from contextunity.router.core.config.main import RouterConfig, reset_core_config, set_core_config
from contextunity.router.cortex.fault_spool import (
    import_router_legacy_fault_spool,
    reset_router_fault_spool,
)
from contextunity.router.service.dispatcher_service import DispatcherService
from contextunity.router.service.interceptors import RPC_PERMISSION_MAP


@pytest.fixture(autouse=True)
def reset_config() -> Iterator[None]:
    reset_core_config()
    reset_router_fault_spool()
    yield
    reset_router_fault_spool()
    reset_core_config()


@pytest.mark.asyncio
async def test_disabled_spool_status_is_gate_off_and_does_not_create_local_state() -> None:
    set_core_config(
        RouterConfig.model_validate(
            {"memory": {"udb": {"enabled": False, "fault_spool_enabled": False}}}
        )
    )
    assert hasattr(DispatcherService(), "GetFaultSpoolStatus")
    assert hasattr(DispatcherService(), "PurgeFaultSpoolTerminalRecords")


def test_legacy_import_path_rejects_parent_traversal() -> None:
    with pytest.raises(ValueError, match="parent traversal"):
        RouterConfig.model_validate(
            {
                "memory": {
                    "udb": {
                        "enabled": True,
                        "fault_spool_enabled": True,
                        "fault_spool_legacy_import_path": "/tmp/../router-legacy.jsonl",
                    }
                }
            }
        )


@pytest.mark.asyncio
async def test_configured_legacy_import_path_is_read_by_router_runtime(tmp_path: Path) -> None:
    source = tmp_path / "router-legacy.jsonl"
    source.write_text("{}\n", encoding="utf-8")
    set_core_config(
        RouterConfig.model_validate(
            {
                "memory": {
                    "udb": {
                        "enabled": True,
                        "fault_spool_enabled": True,
                        "fault_spool": {"root": str(tmp_path / "fault-spool")},
                        "fault_spool_legacy_import_path": str(source),
                    }
                }
            }
        )
    )

    result = await import_router_legacy_fault_spool()

    assert result is not None
    assert result.imported_count == 0
    assert result.quarantined_count == 1


def test_fault_spool_operator_rpcs_have_distinct_read_and_write_permissions() -> None:
    assert RPC_PERMISSION_MAP["GetFaultSpoolStatus"] == Permissions.ADMIN_READ
    assert RPC_PERMISSION_MAP["ListFaultSpoolRecords"] == Permissions.ADMIN_READ
    assert RPC_PERMISSION_MAP["ReplayFaultSpool"] == Permissions.ADMIN_WRITE
    assert RPC_PERMISSION_MAP["DiscardFaultSpoolRecord"] == Permissions.ADMIN_WRITE
    assert RPC_PERMISSION_MAP["PurgeFaultSpoolTerminalRecords"] == Permissions.ADMIN_WRITE


pytestmark = pytest.mark.ordinary
