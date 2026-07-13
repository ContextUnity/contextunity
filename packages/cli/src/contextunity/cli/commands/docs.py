"""Documentation-as-memory CLI commands backed by canonical BrainCells."""

from __future__ import annotations

import asyncio
import hashlib
from dataclasses import dataclass
from pathlib import Path
from typing import Annotated

import typer
from contextunity.cli.client import CLIClient
from contextunity.core.dlq import LocalFileDlqWriter
from contextunity.core.documentation import (
    DocumentationCellSource,
    extract_doc_comment_cells,
    extract_proto_documentation_cells,
    extract_pydantic_config_cells,
    extract_yaml_config_cells,
)
from contextunity.core.faults import UPSTREAM_FAULT, fault_event
from contextunity.core.parsing import json_dumps
from contextunity.core.sdk.payload import get_str
from contextunity.core.types import ContextUnitPayload, JsonDict
from rich.console import Console

docs_app = typer.Typer(name="docs", help="Manage documentation BrainCells.", no_args_is_help=True)
console = Console()
_DOCS_DLQ_PATH = ".contextunity/dlq/docs_ingest.jsonl"


@dataclass(frozen=True)
class _Document:
    content: str
    source_path: str
    document_type: str
    source_hash: str
    symbol: str
    metadata: JsonDict


def _client(*, profile: str, url: str | None, token: str | None, tenant: str | None) -> CLIClient:
    return CLIClient(profile=profile, url=url, token=token, tenant=tenant)


def _document(source: DocumentationCellSource, *, file_hash: str) -> _Document:
    source_hash = hashlib.sha256(source.content.encode("utf-8")).hexdigest()
    return _Document(
        content=source.content.strip(),
        source_path=source.source_path,
        document_type=source.doc_type,
        source_hash=source_hash,
        symbol=source.symbol,
        metadata={**source.metadata, "file_hash": file_hash},
    )


def _source_documents(path: Path, document_type: str) -> list[_Document]:
    content = path.read_text(encoding="utf-8")
    if not content.strip():
        raise typer.BadParameter(f"source file is empty: {path}")
    source_path = str(path)
    if document_type == "proto":
        sources = extract_proto_documentation_cells(source_path, content)
    elif path.suffix.lower() in {".yaml", ".yml"}:
        sources = extract_yaml_config_cells(source_path, content)
    else:
        sources = extract_pydantic_config_cells(source_path, content)
    if not sources:
        raise typer.BadParameter(f"no documentation records found in {path}")
    file_hash = hashlib.sha256(content.encode("utf-8")).hexdigest()
    return [_document(source, file_hash=file_hash) for source in sources]


def _parse_document(path: Path) -> list[_Document]:
    try:
        sources = extract_doc_comment_cells(str(path), path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, ValueError) as exc:
        raise typer.BadParameter(f"invalid documentation markers in {path}: {exc}") from exc
    content = path.read_text(encoding="utf-8")
    file_hash = hashlib.sha256(content.encode("utf-8")).hexdigest()
    return [_document(source, file_hash=file_hash) for source in sources]


def _parse_paths(files: list[Path], source_dir: Path | None) -> list[_Document]:
    paths = list(files)
    if source_dir is not None:
        text_suffixes = {".py", ".pyi", ".proto", ".yaml", ".yml", ".toml", ".md"}
        paths.extend(path for path in source_dir.rglob("*") if path.is_file() and path.suffix.lower() in text_suffixes)
    if not paths:
        raise typer.BadParameter("provide --files or --source-dir")
    records: list[_Document] = []
    for path in sorted(set(paths)):
        records.extend(_parse_document(path))
    return records


async def _upsert_documents(
    records: list[_Document],
    *,
    tenant: str,
    profile: str,
    url: str | None,
    token: str | None,
) -> list[ContextUnitPayload]:
    if not records:
        raise typer.BadParameter("no documentation records found")
    client = _client(profile=profile, url=url, token=token, tenant=tenant)
    brain = client.brain()
    try:
        results: list[ContextUnitPayload] = []
        for record in records:
            metadata: JsonDict = {
                "document_type": record.document_type,
                "source_path": record.source_path,
                "symbol": record.symbol,
                "source_hash": record.source_hash,
                **record.metadata,
            }
            try:
                result = await brain.upsert_cell(
                    tenant_id=tenant,
                    cell_kind="documentation",
                    content=record.content,
                    source_type="documentation",
                    metadata=metadata,
                    content_hash=f"sha256:{record.source_hash}",
                    source_ref=f"{record.source_path}#{record.symbol}",
                    visibility="tenant",
                )
            except Exception as exc:
                await LocalFileDlqWriter(_DOCS_DLQ_PATH).write(
                    fault_event(
                        exc,
                        event_type="docs_ingest_failed",
                        error_code="docs.upsert_failed",
                        tenant_id=tenant,
                        content_hash=f"sha256:{record.source_hash}",
                        retryable=True,
                        fault_class=UPSTREAM_FAULT,
                        service="ContextCLI",
                        component="docs_ingest",
                        phase=3,
                        metadata={"source_path": record.source_path, "symbol": record.symbol},
                    )
                )
                raise
            results.append(result)
        return results
    finally:
        await brain.close()


def _print(value: object, *, as_json: bool) -> None:
    if as_json:
        console.print(json_dumps(value, indent=2))
    else:
        console.print(value)


@docs_app.command("generate")
def generate(
    from_proto: Annotated[Path | None, typer.Option("--from-proto", exists=True, dir_okay=False)] = None,
    from_config: Annotated[Path | None, typer.Option("--from-config", exists=True, dir_okay=False)] = None,
    tenant: Annotated[str, typer.Option("--tenant", "-t")] = "_doc",
    profile: Annotated[str, typer.Option("--profile")] = "default",
    url: Annotated[str | None, typer.Option("--url")] = None,
    token: Annotated[str | None, typer.Option("--token")] = None,
    as_json: Annotated[bool, typer.Option("--json")] = False,
) -> None:
    """Generate documentation BrainCells from a proto or config file."""
    if (from_proto is None) == (from_config is None):
        raise typer.BadParameter("provide exactly one of --from-proto or --from-config")
    source = from_proto or from_config
    assert source is not None
    document_type = "proto" if from_proto is not None else "config"
    records = _source_documents(source, document_type)
    results = asyncio.run(_upsert_documents(records, tenant=tenant, profile=profile, url=url, token=token))
    _print({"tenant": tenant, "count": len(results), "cells": results}, as_json=as_json)


@docs_app.command("parse")
def parse(
    files: Annotated[list[Path] | None, typer.Option("--files", exists=True, dir_okay=False)] = None,
    source_dir: Annotated[Path | None, typer.Option("--source-dir", exists=True, file_okay=False)] = None,
    tenant: Annotated[str, typer.Option("--tenant", "-t")] = "_doc",
    profile: Annotated[str, typer.Option("--profile")] = "default",
    url: Annotated[str | None, typer.Option("--url")] = None,
    token: Annotated[str | None, typer.Option("--token")] = None,
    as_json: Annotated[bool, typer.Option("--json")] = False,
) -> None:
    """Parse [DOC:type] comments into documentation BrainCells."""
    records = _parse_paths(files or [], source_dir)
    results = asyncio.run(_upsert_documents(records, tenant=tenant, profile=profile, url=url, token=token))
    _print({"tenant": tenant, "count": len(results), "cells": results}, as_json=as_json)


@docs_app.command("search")
def search(
    query: Annotated[str, typer.Argument()],
    tenant: Annotated[str, typer.Option("--tenant", "-t")] = "_doc",
    profile: Annotated[str, typer.Option("--profile")] = "default",
    url: Annotated[str | None, typer.Option("--url")] = None,
    token: Annotated[str | None, typer.Option("--token")] = None,
    limit: Annotated[int, typer.Option("--limit", min=1, max=100)] = 20,
    as_json: Annotated[bool, typer.Option("--json")] = False,
) -> None:
    """Search documentation BrainCells through Brain query_cells."""
    client = _client(profile=profile, url=url, token=token, tenant=tenant)

    async def run() -> list[ContextUnitPayload]:
        brain = client.brain()
        try:
            return await brain.query_cells(tenant_id=tenant, query_text=query, cell_kind="documentation", limit=limit)
        finally:
            await brain.close()

    results = asyncio.run(run())
    _print({"tenant": tenant, "query": query, "count": len(results), "cells": results}, as_json=as_json)


@docs_app.command("stats")
def stats(
    tenant: Annotated[str | None, typer.Option("--tenant", "-t")] = "_doc",
    profile: Annotated[str, typer.Option("--profile")] = "default",
    url: Annotated[str | None, typer.Option("--url")] = None,
    token: Annotated[str | None, typer.Option("--token")] = None,
    as_json: Annotated[bool, typer.Option("--json")] = False,
) -> None:
    """Show documentation and BrainCell counts from the admin RPC."""
    client = _client(profile=profile, url=url, token=token, tenant=tenant)

    async def run() -> JsonDict:
        brain = client.brain()
        try:
            return await brain.admin_get_memory_layer_stats(tenant_id=tenant)
        finally:
            await brain.close()

    _print({"tenant": tenant, "layer_stats": asyncio.run(run())}, as_json=as_json)


async def _embedding_report(
    *,
    tenant: str,
    connection_profile: str,
    url: str | None,
    token: str | None,
) -> dict[str, int]:
    client = _client(profile=connection_profile, url=url, token=token, tenant=tenant)
    brain = client.brain()
    try:
        cells = await brain.query_all_cells(tenant_id=tenant, cell_kind="documentation", max_items=10_000)
        report = {
            "total": len(cells),
            "ready": 0,
            "pending": 0,
            "processing": 0,
            "failed": 0,
            "skipped": 0,
            "missing": 0,
        }
        for cell in cells:
            cell_id = get_str(cell, "id")
            content_hash = get_str(cell, "content_hash")
            if not cell_id or not content_hash:
                report["missing"] += 1
                continue
            status = await brain.get_cell_embedding_status(
                tenant_id=tenant,
                cell_id=cell_id,
                content_hash=content_hash,
            )
            state = str(status.get("status", "missing"))
            report[state] = report.get(state, 0) + 1
        return report
    finally:
        await brain.close()


async def _enqueue_embeddings(
    *,
    tenant: str,
    connection_profile: str,
    url: str | None,
    token: str | None,
    source_path: str | None,
) -> dict[str, object]:
    """Enqueue documentation cells through the canonical Brain boundary."""
    client = _client(profile=connection_profile, url=url, token=token, tenant=tenant)
    brain = client.brain()
    try:
        metadata_filter: JsonDict = {}
        if source_path:
            metadata_filter["source_path"] = source_path
        cells = await brain.query_all_cells(
            tenant_id=tenant,
            cell_kind="documentation",
            metadata_filter=metadata_filter,
            max_items=10_000,
        )
        counts: dict[str, int] = {key: 0 for key in ("accepted", "already_pending", "ready", "skipped", "rejected")}
        jobs: list[str] = []
        for cell in cells:
            cell_id = get_str(cell, "id")
            content_hash = get_str(cell, "content_hash")
            if not cell_id or not content_hash:
                counts["rejected"] += 1
                continue
            status = await brain.get_cell_embedding_status(
                tenant_id=tenant,
                cell_id=cell_id,
                content_hash=content_hash,
            )
            current = str(status.get("status", "missing"))
            if current in {"ready", "skipped"}:
                counts[current] += 1
                continue
            result = await brain.enqueue_cell_embedding(
                tenant_id=tenant,
                cell_id=cell_id,
                content_hash=content_hash,
            )
            state = str(result.get("status", "rejected"))
            if state == "pending" and bool(result.get("accepted", False)):
                counts["accepted"] += 1
            elif state in {"pending", "processing"}:
                counts["already_pending"] += 1
            else:
                counts["rejected"] += 1
            job_id = result.get("job_id")
            if isinstance(job_id, str):
                jobs.append(job_id)
        return {"total": len(cells), "counts": counts, "job_ids": jobs}
    finally:
        await brain.close()


@docs_app.command("embed")
def embed(
    tenant: Annotated[str, typer.Option("--tenant", "-t")] = "_doc",
    profile: Annotated[str, typer.Option("--profile")] = "default",
    url: Annotated[str | None, typer.Option("--url")] = None,
    token: Annotated[str | None, typer.Option("--token")] = None,
    source_path: Annotated[
        str | None,
        typer.Option("--source-path", help="Only enqueue documentation from this source path."),
    ] = None,
    as_json: Annotated[bool, typer.Option("--json")] = False,
) -> None:
    """Enqueue documentation cells for Brain-owned embedding generation."""
    _print(
        {
            "tenant": tenant,
            "embedding": asyncio.run(
                _enqueue_embeddings(
                    tenant=tenant,
                    connection_profile=profile,
                    url=url,
                    token=token,
                    source_path=source_path,
                )
            ),
        },
        as_json=as_json,
    )


@docs_app.command("verify-embeddings")
def verify_embeddings(
    tenant: Annotated[str, typer.Option("--tenant", "-t")] = "_doc",
    profile: Annotated[str, typer.Option("--profile")] = "default",
    url: Annotated[str | None, typer.Option("--url")] = None,
    token: Annotated[str | None, typer.Option("--token")] = None,
    as_json: Annotated[bool, typer.Option("--json")] = False,
) -> None:
    """Verify embedding metadata for documentation BrainCells."""
    report = asyncio.run(
        _embedding_report(
            tenant=tenant,
            connection_profile=profile,
            url=url,
            token=token,
        )
    )
    invalid = report["missing"] + report["pending"] + report["processing"] + report["failed"]
    _print({"tenant": tenant, "embedding": report, "valid": invalid == 0}, as_json=as_json)
    if invalid:
        raise typer.Exit(1)


__all__ = ["docs_app"]
