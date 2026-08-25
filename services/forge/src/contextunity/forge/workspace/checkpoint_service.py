# pyright: reportPrivateUsage=false
"""Session checkpoint orchestration over durable Forge maintenance jobs."""

from __future__ import annotations

from threading import RLock
from typing import Annotated, Literal
from uuid import uuid4

from pydantic import Field

from contextunity.forge.mcp.write_contract import require_local_mcp_write_contract

from .checkpoint_admission import (
    collect_checkpoint_selection,
    plan_checkpoint_documentation,
    queue_checkpoint_code_map,
    queue_checkpoint_documentation,
    validate_expected_paths,
)
from .checkpoint_support import (
    _checkpoint_terminal_state,
    _load_receipt,
    _receipt_path,
    _refresh_checkpoint_projection,
    _request_fingerprint,
    _store_receipt,
)
from .constants import (
    _MAX_CHECKPOINT_EXPECTED_PATHS,
    _MAX_CHECKPOINT_REPORTED_PATHS,
)
from .contracts import SessionCheckpointReceipt
from .identity import workspace_lock
from .runtime import _workspace

_CHECKPOINT_THREAD_LOCK = RLock()


def session_checkpoint(
    expected_paths: Annotated[
        list[str] | None,
        Field(
            max_length=_MAX_CHECKPOINT_EXPECTED_PATHS,
            description=(
                "Up to 256 changed paths to process; other changes are reported as unowned."
            ),
        ),
    ] = None,
    refresh_code_map: Annotated[
        Literal["auto", "force", "skip"],
        Field(description="Code Map refresh policy; default auto."),
    ] = "auto",
    refresh_docs: Annotated[
        Literal["auto", "skip"],
        Field(description="Whether to enqueue changed documentation metadata."),
    ] = "auto",
    include_untracked: Annotated[
        bool, Field(description="Include untracked files in the changed set; default true.")
    ] = True,
) -> SessionCheckpointReceipt:
    """Refresh local index and changed Forge documentation once per Git changed set."""
    require_local_mcp_write_contract()
    expected = validate_expected_paths(expected_paths)
    workspace = _workspace()
    selection = collect_checkpoint_selection(
        workspace,
        expected=expected,
        include_untracked=include_untracked,
    )
    request_fingerprint = _request_fingerprint(
        changed_set_fingerprint=selection.changed_set_fingerprint,
        expected_paths=expected,
        refresh_code_map=refresh_code_map,
        refresh_docs=refresh_docs,
        include_untracked=include_untracked,
    )
    # The fingerprint keeps observation associated with the durable request; the
    # fixed-width call nonce keeps each checkpoint invocation's cursor private.
    consumer_key = f"checkpoint:{request_fingerprint[:32]}:{uuid4().hex}"

    with _CHECKPOINT_THREAD_LOCK, workspace_lock(workspace):
        receipt_path = _receipt_path(workspace, request_fingerprint)
        if prior := _load_receipt(receipt_path):
            return _refresh_checkpoint_projection(
                prior,
                workspace,
                consumer_key=consumer_key,
            )

        code_map, code_jobs, code_blockers = queue_checkpoint_code_map(
            workspace,
            selected_paths=selection.selected_paths,
            refresh_code_map=refresh_code_map,
            consumer_key=consumer_key,
        )
        documentation_plan = plan_checkpoint_documentation(
            workspace,
            changed=selection.changed,
            selected_paths=selection.selected_paths,
        )
        documentation, doc_jobs, doc_blockers = queue_checkpoint_documentation(
            workspace,
            plan=documentation_plan,
            refresh_docs=refresh_docs,
            consumer_key=consumer_key,
        )
        jobs = [*code_jobs, *doc_jobs]
        blockers = [*code_blockers, *doc_blockers]
        receipt = SessionCheckpointReceipt(
            workspace_id=workspace.workspace_id,
            changed_set_fingerprint=selection.changed_set_fingerprint,
            reused=False,
            changed_paths=selection.selected_paths[:_MAX_CHECKPOINT_REPORTED_PATHS],
            changed_path_count=len(selection.selected_paths),
            changed_paths_truncated=(
                len(selection.selected_paths) > _MAX_CHECKPOINT_REPORTED_PATHS
            ),
            unowned_paths=selection.unowned_paths[:_MAX_CHECKPOINT_REPORTED_PATHS],
            unowned_path_count=len(selection.unowned_paths),
            unowned_paths_truncated=(len(selection.unowned_paths) > _MAX_CHECKPOINT_REPORTED_PATHS),
            code_map=code_map,
            documentation=documentation,
            jobs=jobs,
            terminal_state=_checkpoint_terminal_state(jobs, blockers),
            blockers=blockers,
        )
        if code_map.status != "blocked" and documentation.status != "blocked":
            _store_receipt(receipt_path, receipt)
        return receipt
