"""Start a fresh Forge HTTP MCP server for tool-catalog regression tests."""

from __future__ import annotations

import asyncio
import json
import os
from pathlib import Path
from uuid import UUID

from contextunity.core.cell_edges import (
    CellEdgeReviewInput,
    CellGraphEdge,
    CellGraphNode,
    CellGraphTraversal,
    CellRelation,
    TraverseCellGraphInput,
)
from contextunity.core.permissions import Permissions
from contextunity.core.tokens import ContextToken

from contextunity.forge.auth import mcp as mcp_auth
from contextunity.forge.documentation.contracts import DocJobResult
from contextunity.forge.lab.mcp.tools import cell_edges, doc_job_tools
from contextunity.forge.mcp.server import run


def _configure_test_boundaries() -> None:
    """Install unavailable external boundaries behind production HTTP dispatch."""
    queue_name = os.environ.get("CU_TEST_MCP_DOC_QUEUE")
    receipt_name = os.environ.get("CU_TEST_MCP_CELL_EDGE_RECEIPT")
    if queue_name is None and receipt_name is None:
        return
    queue_path = Path(queue_name) if queue_name is not None else None
    receipt_path = Path(receipt_name) if receipt_name is not None else None
    started_name = os.environ.get("CU_TEST_MCP_CELL_EDGE_HOLD_STARTED")
    release_name = os.environ.get("CU_TEST_MCP_CELL_EDGE_HOLD_RELEASE")
    started_path = Path(started_name) if started_name is not None else None
    release_path = Path(release_name) if release_name is not None else None

    def verify_test_bearer(bearer: str | None) -> ContextToken | None:
        if bearer == "admin-write-token":
            return ContextToken(
                token_id="admin-write",
                permissions=(Permissions.ADMIN_READ, Permissions.ADMIN_WRITE),
            )
        if bearer == "admin-read-token":
            return ContextToken(token_id="admin-read", permissions=(Permissions.ADMIN_READ,))
        return None

    def enqueue_doc_refresh(
        *,
        service: str | None = None,
        force: bool = False,
        paths: list[str] | None = None,
        deleted_source_paths: list[str] | None = None,
        workspace: object | None = None,
    ) -> DocJobResult:
        assert queue_path is not None
        assert service is None
        assert not force
        assert deleted_source_paths is None
        assert workspace is None
        result: DocJobResult = {
            "job_id": "00000000-0000-0000-0000-000000000001",
            "status": "queued",
            "sequence": 1,
            "revision": "docs-test-revision",
        }
        queue_path.write_text(json.dumps([{"paths": paths, "result": result}]), encoding="utf-8")
        return result

    class TraversalBrain:
        def __init__(self) -> None:
            self.close_count = 0
            self.request: TraverseCellGraphInput | None = None

        async def close(self) -> None:
            self.close_count += 1
            assert receipt_path is not None
            request = self.request
            assert request is not None
            receipt_path.write_text(
                json.dumps(
                    {
                        "close_count": self.close_count,
                        "request": request.model_dump(mode="json"),
                    }
                ),
                encoding="utf-8",
            )

        async def traverse_cell_graph(self, request: TraverseCellGraphInput) -> CellGraphTraversal:
            self.request = request
            if started_path is not None and release_path is not None:
                started_path.touch()
                while not release_path.exists():
                    await asyncio.sleep(0.01)
            entrypoint = UUID("11111111-1111-1111-1111-111111111111")
            neighbor = UUID("22222222-2222-2222-2222-222222222222")
            return CellGraphTraversal(
                nodes=(
                    CellGraphNode(
                        cell_id=entrypoint,
                        cell_kind="concept",
                        scope_path="portable.test",
                        source_type="test",
                        visibility="tenant",
                        display_label="entry",
                    ),
                    CellGraphNode(
                        cell_id=neighbor,
                        cell_kind="concept",
                        scope_path="portable.test",
                        source_type="test",
                        visibility="tenant",
                        display_label="neighbor",
                    ),
                ),
                edges=(
                    CellGraphEdge(
                        edge_id=UUID("33333333-3333-3333-3333-333333333333"),
                        revision_id=UUID("44444444-4444-4444-4444-444444444444"),
                        content_hash="a" * 64,
                        source_cell_id=entrypoint,
                        target_cell_id=neighbor,
                        relation=CellRelation.SUPPORTS,
                        weight=0.75,
                        depth=1,
                        evidence_refs=(),
                        review=CellEdgeReviewInput(review_state="not_required"),
                        origin="api",
                    ),
                ),
                truncated=False,
            )

    def open_traversal_brain(*, label: str) -> TraversalBrain:
        assert label == "cell-edges"
        return TraversalBrain()

    if queue_path is not None:
        mcp_auth.verify_mcp_bearer = verify_test_bearer
        doc_job_tools.enqueue_doc_refresh_job = enqueue_doc_refresh
    if receipt_path is not None:
        cell_edges.brain_client_from_operator_bearer = open_traversal_brain


if __name__ == "__main__":
    _configure_test_boundaries()
    run("http", host="127.0.0.1", port=int(os.environ["CU_TEST_MCP_PORT"]))
