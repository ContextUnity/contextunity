"""Canonical Forge MCP test marker boundary.

The parent collector marks this path with ``forge_mcp`` without reading test
source, so every module placed here belongs to the MCP lane by location.
"""

from __future__ import annotations

import pytest

_FORGE_RELEASE_TEST = "test_clean_current_checkout_code_map_stays_within_storage_budget"
_CONTRACT_MODULES = {
    "test_code_map_build_contracts",
    "test_code_map_query_contracts",
    "test_code_map_selector_validation",
    "test_config_capacity",
    "test_forge_mcp_tool_permissions",
    "test_mcp_write_contract",
    "test_workspace_mcp_schema",
}
_PROCESS_MODULES = {
    "test_ast_grep_mcp_fault_projection",
    "test_ast_grep_process_faults",
    "test_code_map_durable_crash_recovery",
    "test_code_map_persistence",
    "test_code_map_verification_process",
    "test_docs_cli",
    "test_docs_mcp",
    "test_forge_job_store_schema_contract",
    "test_forge_job_successor_lifecycle",
    "test_forge_mcp_admission_queue",
    "test_forge_mcp_capacity_stdio",
    "test_forge_mcp_error_projection_transports",
    "test_forge_mcp_http_cell_edges",
    "test_forge_mcp_http_requires_auth",
    "test_forge_mcp_tool_surface",
    "test_public_durable_job_admission",
    "test_session_checkpoint_receipts",
    "test_worker_authority_purge",
    "test_workspace_git_cancellation_review",
    "test_workspace_mcp_cancellation",
    "test_workspace_mcp_jobs",
    "test_workspace_mcp_lifecycle",
    "test_workspace_mcp_stdio_serialization",
    "test_worktree_snapshot_read_contract",
}
_CODE_MAP_PREFIXES = (
    "test_ast_grep_",
    "test_code_map_",
    "test_enclosing_symbol_",
    "test_removal_proof_",
)
_CONCURRENCY_TERMS = (
    "admission",
    "atomicity",
    "cancellation",
    "capacity",
    "crash",
    "deadline",
    "fencing",
    "lock",
    "race",
    "serialization",
)


def pytest_collection_modifyitems(items: list[pytest.Item]) -> None:
    """Assign each MCP module to one cost boundary plus optional concurrency."""
    for item in items:
        module = item.path.stem
        if module == "test_code_map_discovery" and item.name == _FORGE_RELEASE_TEST:
            continue
        if module in _CONTRACT_MODULES:
            item.add_marker(pytest.mark.forge_mcp_contract)
        elif module in _PROCESS_MODULES:
            item.add_marker(pytest.mark.forge_mcp_process)
        elif module.startswith(_CODE_MAP_PREFIXES):
            item.add_marker(pytest.mark.forge_mcp_code_map)
        else:
            item.add_marker(pytest.mark.forge_mcp_component)
        if any(term in module or term in item.name for term in _CONCURRENCY_TERMS):
            item.add_marker(pytest.mark.forge_mcp_concurrency)
