"""Documentation-as-memory CLI commands backed by canonical BrainCells."""

from __future__ import annotations

import asyncio
import hashlib
from dataclasses import dataclass
from pathlib import Path
from typing import Annotated

import typer
from contextunity.cli.client import CLIClient
from contextunity.core import BrainClient
from contextunity.core.dlq import LocalFileDlqWriter
from contextunity.core.documentation import (
    DocumentationCellSource,
    deterministic_document_id,
    extract_doc_comment_cells,
    extract_proto_documentation_cells,
    extract_pydantic_config_cells,
    extract_yaml_config_cells,
)
from contextunity.core.faults import UPSTREAM_FAULT, fault_event
from contextunity.core.parsing import json_dumps
from contextunity.core.sdk.payload import get_str
from contextunity.core.tenant_policy import DOC_TENANT_ID
from contextunity.core.types import ContextUnitPayload, JsonDict, is_json_dict
from rich.console import Console

docs_app = typer.Typer(name="docs", help="Manage documentation BrainCells.", no_args_is_help=True)
console = Console()
_DOCS_DLQ_PATH = ".contextunity/dlq/docs_ingest.jsonl"
_DOCS_IDENTITY_LOOKUP_MAX_RESPONSE_BYTES = 64 * 1_024 * 1_024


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


def _canonical_repository_path(path: Path) -> tuple[Path, str]:
    """Resolve one source to a stable repository-relative POSIX identity."""
    try:
        resolved = path.resolve(strict=True)
    except OSError as exc:
        raise typer.BadParameter(f"documentation source is unavailable: {path}") from exc
    for candidate in (resolved.parent, *resolved.parents):
        if (candidate / ".git").exists():
            return resolved, resolved.relative_to(candidate).as_posix()
    raise typer.BadParameter("documentation source must be inside a Git repository")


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
    resolved, source_path = _canonical_repository_path(path)
    content = resolved.read_text(encoding="utf-8")
    if not content.strip():
        raise typer.BadParameter(f"source file is empty: {source_path}")
    if document_type == "proto":
        sources = extract_proto_documentation_cells(source_path, content)
    elif resolved.suffix.lower() in {".yaml", ".yml"}:
        sources = extract_yaml_config_cells(source_path, content)
    else:
        sources = extract_pydantic_config_cells(source_path, content)
    if not sources:
        raise typer.BadParameter(f"no documentation records found in {source_path}")
    file_hash = hashlib.sha256(content.encode("utf-8")).hexdigest()
    return [_document(source, file_hash=file_hash) for source in sources]


def _parse_document(path: Path) -> list[_Document]:
    resolved, source_path = _canonical_repository_path(path)
    try:
        content = resolved.read_text(encoding="utf-8")
        sources = extract_doc_comment_cells(source_path, content)
    except (OSError, UnicodeDecodeError, ValueError) as exc:
        raise typer.BadParameter(f"invalid documentation markers in {source_path}: {exc}") from exc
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
    for path in sorted({path.resolve(strict=True) for path in paths}):
        records.extend(_parse_document(path))
    return records


def _document_identity_key(record: ContextUnitPayload) -> tuple[str, str] | None:
    metadata = record.get("metadata")
    if not is_json_dict(metadata):
        return None
    symbol = get_str(metadata, "symbol")
    source_hash = get_str(metadata, "source_hash")
    if not source_hash:
        content_hash = get_str(record, "content_hash")
        source_hash = content_hash.removeprefix("sha256:")
    if not symbol or not source_hash:
        return None
    return symbol, source_hash


def _document_path_key(record: ContextUnitPayload) -> tuple[str, str] | None:
    metadata = record.get("metadata")
    if not is_json_dict(metadata):
        return None
    source_path = get_str(metadata, "source_path")
    symbol = get_str(metadata, "symbol")
    if not source_path or not symbol:
        return None
    return source_path, symbol


async def _existing_document_ids(
    brain: BrainClient,
) -> tuple[dict[tuple[str, str], str], dict[tuple[str, str], str]]:
    """Bound existing `_doc` records before assigning a canonical document ID.

    The identity/path maps let the CLI reuse IDs written by older versions
    before deterministic repository-relative IDs were introduced.
    """
    records = await brain.query_all_cells(
        tenant_id=DOC_TENANT_ID,
        cell_kind="documentation",
        source_type="documentation",
        max_items=10_001,
        max_response_bytes=_DOCS_IDENTITY_LOOKUP_MAX_RESPONSE_BYTES,
    )
    if len(records) > 10_000:
        raise ValueError("documentation identity lookup exceeds bounded record limit")
    identities: dict[tuple[str, str], str] = {}
    paths: dict[tuple[str, str], str] = {}
    for record in records:
        cell_id = get_str(record, "id")
        if not cell_id:
            continue
        identity = _document_identity_key(record)
        if identity and (identity not in identities or cell_id < identities[identity]):
            identities[identity] = cell_id
        path = _document_path_key(record)
        if path and (path not in paths or cell_id < paths[path]):
            paths[path] = cell_id
    return identities, paths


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
        existing_identity_ids, existing_path_ids = await _existing_document_ids(brain)
        for record in records:
            metadata: JsonDict = {
                "doc_type": record.document_type,
                "source_path": record.source_path,
                "symbol": record.symbol,
                "source_hash": record.source_hash,
                "documentation_visibility": "internal",
                **record.metadata,
            }
            cell_id = (
                existing_identity_ids.get((record.symbol, record.source_hash))
                or existing_path_ids.get((record.source_path, record.symbol))
                or deterministic_document_id(record.source_path, record.symbol)
            )
            try:
                result = await brain.upsert_cell(
                    tenant_id=tenant,
                    cell_id=cell_id,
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


def _require_documentation_tenant(tenant: str) -> None:
    """Reject documentation writes outside the canonical `_doc` tenant."""
    if tenant != DOC_TENANT_ID:
        raise typer.BadParameter("documentation operations require --tenant _doc")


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
    _require_documentation_tenant(tenant)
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
    _require_documentation_tenant(tenant)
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
    _require_documentation_tenant(tenant)
    client = _client(profile=profile, url=url, token=token, tenant=tenant)

    async def run() -> list[ContextUnitPayload]:
        brain = client.brain()
        try:
            return await brain.query_cells(
                tenant_id=tenant,
                query_text=query,
                cell_kind="documentation",
                source_type="documentation",
                limit=limit,
            )
        finally:
            await brain.close()

    results = asyncio.run(run())
    _print({"tenant": tenant, "query": query, "count": len(results), "cells": results}, as_json=as_json)


@docs_app.command("stats")
def stats(
    tenant: Annotated[str, typer.Option("--tenant", "-t")] = "_doc",
    profile: Annotated[str, typer.Option("--profile")] = "default",
    url: Annotated[str | None, typer.Option("--url")] = None,
    token: Annotated[str | None, typer.Option("--token")] = None,
    as_json: Annotated[bool, typer.Option("--json")] = False,
) -> None:
    """Show documentation and BrainCell counts from the admin RPC."""
    _require_documentation_tenant(tenant)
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
        cells = await brain.query_all_cells(
            tenant_id=tenant,
            cell_kind="documentation",
            source_type="documentation",
            max_items=10_000,
        )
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
            source_type="documentation",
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
    _require_documentation_tenant(tenant)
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
    _require_documentation_tenant(tenant)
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
