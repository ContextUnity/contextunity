"""Run registered documentation reads over real stdio with only Brain faked."""

from __future__ import annotations

import asyncio
import hashlib
import os
import uuid
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Literal, override

from contextunity.brain.storage.sqlite.store import SqliteBrainStore
from contextunity.core import BrainClient
from contextunity.core.cell_source import CellSourceCommand, CellSourceResult
from contextunity.core.search_cells import (
    CellKind,
    RetrievalStrategy,
    SearchCell,
    SearchCellsMetadataFilter,
    SearchCellsResult,
    SearchCellsSummary,
    SearchScope,
)
from contextunity.core.tenant_policy import DOC_TENANT_ID
from contextunity.core.types import ContextUnitPayload, JsonDict, is_json_dict

from contextunity.forge.config import ForgeConfig, get_config, set_config
from contextunity.forge.documentation.refresh import ingest_discovered_document
from contextunity.forge.documentation.sources import DiscoveredDoc
from contextunity.forge.workspace.runtime import workspace_for_config

_Scenario = Literal[
    "semantic",
    "timeout",
    "lexical",
    "late-degradation",
    "pagination",
    "mixed-revision",
    "utf8-bound",
    "oversized-unicode",
    "sqlite",
]
_SCENARIOS: dict[str, _Scenario] = {
    "semantic": "semantic",
    "timeout": "timeout",
    "lexical": "lexical",
    "late-degradation": "late-degradation",
    "pagination": "pagination",
    "mixed-revision": "mixed-revision",
    "utf8-bound": "utf8-bound",
    "oversized-unicode": "oversized-unicode",
    "sqlite": "sqlite",
}
_store: SqliteBrainStore | None = None


def _scenario() -> _Scenario:
    """Read one closed docs-reader scenario from the disposable test process."""
    try:
        return _SCENARIOS[os.environ["CU_TEST_DOCS_SCENARIO"]]
    except KeyError as error:
        raise RuntimeError("unknown docs stdio scenario") from error


def _scope() -> str:
    """Resolve the real local workspace identity that the public tool must use."""
    return "workspace." + workspace_for_config(get_config()).workspace_id.replace("-", "_")


def _metadata(
    *, source_path: str, record_key: str, revision: str = "revision-1", ordinal: int = 0
) -> JsonDict:
    """Build one canonical Brain documentation metadata payload."""
    return {
        "kind": "documentation",
        "source_path": source_path,
        "symbol": "Section",
        "doc_type": "markdown",
        "source_family": "documentation",
        "source_key": source_path,
        "source_id": "source-id",
        "source_revision_id": revision,
        "source_record_key": record_key,
        "source_record_ordinal": ordinal,
        "normalization_profile_id": "documentation-symbols",
        "normalization_profile_version": "1.0.0",
    }


def _record(
    *,
    source_path: str,
    record_key: str,
    content: str,
    revision: str = "revision-1",
    ordinal: int = 0,
) -> ContextUnitPayload:
    """Build one typed canonical documentation row returned by the Brain boundary."""
    return {
        "cell_kind": "documentation",
        "source_type": "documentation",
        "content": content,
        "metadata": _metadata(
            source_path=source_path,
            record_key=record_key,
            revision=revision,
            ordinal=ordinal,
        ),
    }


def _sqlite_store() -> SqliteBrainStore:
    """Return the subprocess-local canonical SQLite store after seeded ingestion."""
    if _store is None:
        raise RuntimeError("SQLite documentation scenario was not initialized")
    return _store


class _DocsBrain(BrainClient):
    """Typed external Brain fake behind the production registered MCP boundary."""

    @override
    async def close(self) -> None:
        observation = os.environ.get("CU_TEST_DOCS_CLOSE_OBSERVATION")
        if observation is not None:
            Path(observation).write_text("closed", encoding="utf-8")
        await super().close()

    @override
    async def get_embedding_capability(self, *, tenant_id: str) -> ContextUnitPayload:
        assert tenant_id == DOC_TENANT_ID
        scenario = _scenario()
        if scenario == "timeout":
            raise TimeoutError("dependency-private-detail")
        if scenario in {"lexical", "sqlite"}:
            reason = (
                "embedding_runtime_unavailable" if scenario == "lexical" else "embedding_disabled"
            )
            return {"status": "unavailable", "reason_code": reason}
        return {"status": "ready"}

    @override
    async def search_cells(
        self,
        *,
        tenant_id: str,
        query_text: str,
        scope: SearchScope,
        cell_kinds: tuple[CellKind, ...] = (),
        source_types: tuple[str, ...] = (),
        metadata_filter: SearchCellsMetadataFilter | None = None,
        limit: int = 10,
        retrieval_strategy: RetrievalStrategy = "semantic",
    ) -> SearchCellsResult:
        assert tenant_id == DOC_TENANT_ID
        assert query_text == "canonical"
        assert scope == SearchScope(mode="exact", path=_scope())
        assert cell_kinds == ("documentation",)
        assert source_types == ("documentation",)
        assert metadata_filter == SearchCellsMetadataFilter()
        assert limit == 10
        assert retrieval_strategy == "semantic"
        current = SearchCell(
            id="cell-current",
            tenant_id=DOC_TENANT_ID,
            cell_kind="documentation",
            content="Current canonical content",
            score=0.0 if _scenario() == "late-degradation" else 0.9,
            source_type="documentation",
            metadata=_metadata(source_path="docs/current.md", record_key="markdown:1"),
        )
        summary = SearchCellsSummary(
            decision="applied",
            effective_scope=SearchScope(mode="exact", path=_scope()),
        )
        if _scenario() == "late-degradation":
            summary = SearchCellsSummary(
                decision="applied",
                effective_scope=SearchScope(mode="exact", path=_scope()),
                ranking_mode="lexical",
                degraded_reason="embedding_provider_unavailable",
            )
        return SearchCellsResult(cells=(current,), summary=summary)

    @override
    async def query_cells(
        self,
        *,
        tenant_id: str | None = None,
        query_text: str | None = None,
        cell_kind: str | None = None,
        source_type: str | None = None,
        scope_path: str | None = None,
        metadata_filter: JsonDict | None = None,
        limit: int = 10,
        offset: int = 0,
        user_id: str | None = None,
    ) -> list[ContextUnitPayload]:
        assert tenant_id == DOC_TENANT_ID
        assert cell_kind == "documentation"
        assert source_type == "documentation"
        assert scope_path == _scope()
        assert user_id is None
        scenario = _scenario()
        if scenario == "timeout":
            raise TimeoutError("dependency-private-detail")
        if scenario == "lexical":
            assert query_text == "needle"
            assert metadata_filter is None
            assert offset == 0
            assert limit == 11
            return [
                _record(
                    source_path=f"docs/{index}.md",
                    record_key=f"markdown:{index}",
                    content="needle",
                )
                for index in range(11)
            ]
        if scenario == "pagination":
            assert query_text is None
            assert metadata_filter == {"source_key": "docs/current.md"}
            assert offset == 0
            assert limit == 3
            return [
                _record(
                    source_path="docs/current.md",
                    record_key=f"markdown:{index}",
                    content=f"Record {index}",
                    ordinal=index - 1,
                )
                for index in range(1, 4)
            ]
        if scenario == "mixed-revision":
            assert metadata_filter == {"source_key": "docs/current.md"}
            return [
                _record(source_path="docs/current.md", record_key="markdown:1", content="First"),
                _record(
                    source_path="docs/current.md",
                    record_key="markdown:2",
                    content="Second",
                    revision="revision-2",
                    ordinal=1,
                ),
            ]
        if scenario == "utf8-bound":
            assert metadata_filter == {"source_key": "docs/current.md"}
            assert limit == 4
            return [
                _record(
                    source_path="docs/current.md",
                    record_key=f"markdown:{index}",
                    content=f"Record {index}: " + ("é" * 28_000),
                    ordinal=index,
                )
                for index in range(3)
            ]
        if scenario == "oversized-unicode":
            assert metadata_filter == {"source_key": "docs/current.md"}
            assert limit == 2
            return [
                _record(
                    source_path="docs/current.md",
                    record_key="markdown:0",
                    content="🦀" * (32 * 1024),
                )
            ]
        if scenario == "sqlite":
            rows = await _sqlite_store().query_cells(
                tenant_id=tenant_id,
                query_text=query_text,
                cell_kind=cell_kind,
                source_type=source_type,
                scope_path=scope_path,
                metadata_filter=metadata_filter,
                limit=limit,
                offset=offset,
                user_id=user_id,
            )
            payloads: list[ContextUnitPayload] = []
            for row in rows:
                if not is_json_dict(row):
                    raise RuntimeError("SQLite store returned an invalid row")
                payload: ContextUnitPayload = {}
                for key, value in row.items():
                    payload[key] = value
                payloads.append(payload)
            return payloads
        raise AssertionError("unexpected query_cells scenario")

    @override
    async def ingest_document(
        self, *, command: CellSourceCommand | ContextUnitPayload
    ) -> CellSourceResult:
        if not isinstance(command, CellSourceCommand):
            raise AssertionError("documentation ingestion must use its typed command")
        return await _sqlite_store().apply_cell_source_command(
            command=command,
            producer_source_type="documentation",
        )


@asynccontextmanager
async def _open_brain() -> AsyncGenerator[BrainClient, None]:
    """Provide the single external fake while retaining production client cleanup ownership."""
    brain = _DocsBrain()
    try:
        yield brain
    finally:
        await brain.close()


def _configure() -> None:
    """Resolve one real Git workspace before registered local-MCP construction."""
    config = ForgeConfig(
        monorepo_root=os.environ["MONOREPO_ROOT"],
        workspace_root=os.environ["FORGE_WORKSPACE_ROOT"],
        local_evidence_cache_root=os.environ["FORGE_WORKSPACE_CACHE_ROOT"],
        mcp_runtime_dir=os.environ["CU_FORGE_MCP_RUNTIME_DIR"],
        mcp_capacity_global=int(os.environ["CU_FORGE_MCP_CAPACITY_GLOBAL"]),
        mcp_capacity_heavy=int(os.environ["CU_FORGE_MCP_CAPACITY_HEAVY"]),
        mcp_capacity_long_poll=int(os.environ["CU_FORGE_MCP_CAPACITY_LONG_POLL"]),
    )
    set_config(config)
    workspace_for_config(config)


async def _seed_sqlite_document() -> None:
    """Use production normalization and source lifecycle before serving the real read tools."""
    global _store
    workspace = workspace_for_config(get_config())
    source_path = "docs/guide.md"
    source = workspace.root / source_path
    raw = source.read_bytes()
    _store = SqliteBrainStore(db_path=str(workspace.root / "brain.sqlite3"))
    document: DiscoveredDoc = {
        "service": "contextunity",
        "source_group": "contextunity.docs",
        "rel_path": source_path,
        "path": str(source),
    }
    await ingest_discovered_document(
        doc=document,
        brain=_DocsBrain(),
        tenant=DOC_TENANT_ID,
        workspace_id=workspace.workspace_id,
        workspace_root=workspace.root,
        max_file_bytes=1024,
        input_revision=hashlib.sha256(raw).hexdigest(),
        operation_id=uuid.UUID("33333333-3333-4333-8333-333333333333"),
        expected_revision_id=None,
        reactivate_deleted=False,
    )


if __name__ == "__main__":
    _configure()
    if _scenario() == "sqlite":
        asyncio.run(_seed_sqlite_document())
    from contextunity.forge.lab.mcp.tools import docs
    from contextunity.forge.mcp.server import create_local_mcp

    docs.open_brain_for_docs_read = _open_brain
    create_local_mcp().run("stdio", show_banner=False)
