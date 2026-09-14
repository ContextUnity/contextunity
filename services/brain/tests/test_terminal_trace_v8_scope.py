"""Authoritative v8 terminal project-root scope coverage."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pytest
from contextunity.core.search_cells import terminal_project_scope_path
from contextunity.core.types import JsonDict, is_json_dict
from pydantic import ValidationError
from services.brain.tests._payload_terminal_fixtures import (
    empty_control_evidence,
    terminal_trace_wire,
)

from contextunity.brain.core.exceptions import BrainValidationError
from contextunity.brain.payloads import LogTracePayload
from contextunity.brain.storage.sqlite import SqliteBrainStore


def _v8_trace() -> JsonDict:
    """Build the smallest v8 terminal wire with server-derivable scope."""
    trace = terminal_trace_wire()
    trace["schema_version"] = "contextunity.execution-trace/v8"
    trace["source_scope_path"] = terminal_project_scope_path(
        tenant_id="tenant-a",
        project_id="project-a",
    )
    trace["control_evidence"] = empty_control_evidence()
    return trace


def _redigest(trace: JsonDict) -> None:
    material = dict(trace)
    del material["digest"]
    trace["digest"] = hashlib.sha256(
        json.dumps(material, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode(
            "utf-8"
        )
    ).hexdigest()


def test_v8_requires_exact_server_derivable_project_root() -> None:
    """A terminal v8 scope cannot be omitted, widened, or caller-selected."""
    trace = _v8_trace()

    terminal = LogTracePayload.model_validate({"terminal_trace": trace}).terminal_trace

    assert terminal is not None
    assert terminal.source_scope_path == trace["source_scope_path"]
    for invalid_scope in (None, "tenant_X.project_Y"):
        invalid = dict(trace)
        if invalid_scope is None:
            del invalid["source_scope_path"]
        else:
            invalid["source_scope_path"] = invalid_scope
        with pytest.raises(ValidationError, match="terminal source scope"):
            LogTracePayload.model_validate({"terminal_trace": invalid})


@pytest.mark.asyncio
async def test_v8_storage_recomputes_and_persists_authoritative_scope(tmp_path: Path) -> None:
    """SQLite direct storage keeps only the recomputed v8 project root."""
    trace = _v8_trace()
    _redigest(trace)
    store = SqliteBrainStore(db_path=str(tmp_path / "terminal-v8.sqlite3"), vector_dim=8)

    receipt = await store.finalize_execution_trace(terminal_trace=trace)
    rows = await store.get_traces(tenant_id="tenant-a", user_id="user-a")

    assert receipt["outcome"] == "created"
    metadata = rows[0]["metadata"]
    assert is_json_dict(metadata)
    assert metadata["source_scope_path"] == trace["source_scope_path"]

    tampered = dict(trace)
    tampered["graph_run_id"] = "33333333-3333-4333-8333-333333333333"
    tampered["source_scope_path"] = "tenant_X.project_Y"
    _redigest(tampered)
    with pytest.raises(BrainValidationError, match="source scope mismatch"):
        await store.finalize_execution_trace(terminal_trace=tampered)
