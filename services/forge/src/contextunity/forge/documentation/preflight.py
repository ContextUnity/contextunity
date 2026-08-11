"""Fail-closed source rediscovery and normalization for the W3 release cutover."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

from contextunity.core.exceptions import ConfigurationError

from contextunity.forge.config import ForgeConfig, get_config

from .normalization import normalize_document_records
from .sources import discover_docs, read_document_source_bytes


def _require_cutover_roots(config: ForgeConfig) -> tuple[Path, Path, tuple[str, ...]]:
    workspace = config.workspace_path.resolve()
    monorepo = config.monorepo_path.resolve()
    roots = config.librarian_roots
    if not roots:
        raise ConfigurationError(message="Canonical document cutover requires FORGE_DOC_ROOTS")
    for raw_root in roots:
        relative = Path(raw_root)
        if relative.is_absolute() or ".." in relative.parts:
            raise ConfigurationError(message="Canonical document cutover root is invalid")
        current = workspace
        for component in relative.parts:
            current /= component
            if current.is_symlink():
                raise ConfigurationError(message="Canonical document cutover root is a symlink")
        candidate = current.resolve()
        try:
            candidate.relative_to(workspace)
            candidate.relative_to(monorepo)
        except ValueError as error:
            raise ConfigurationError(
                message="Canonical document cutover root is outside the monorepo"
            ) from error
        if not candidate.exists():
            raise ConfigurationError(message="Canonical document cutover root is missing")
    return workspace, monorepo, roots


def run_document_cutover_preflight() -> tuple[int, int]:
    """Rediscover and normalize every configured source without calling Brain."""
    config = get_config()
    workspace, monorepo, roots = _require_cutover_roots(config)
    discovered = discover_docs(
        workspace_path=workspace,
        monorepo_path=monorepo,
        librarian_roots=roots,
    )
    if not discovered:
        raise ConfigurationError(message="Canonical document cutover discovered no sources")
    records_total = 0
    for document in discovered:
        source_path = document["rel_path"]
        raw = read_document_source_bytes(
            config.monorepo_path,
            source_path,
            max_file_bytes=config.librarian_max_file_bytes,
        )
        input_revision = hashlib.sha256(raw).hexdigest()
        records = normalize_document_records(
            source_path=source_path,
            raw=raw,
            input_revision=input_revision,
            document_key=f"forge:cutover-preflight:{source_path}",
        )
        if (
            read_document_source_bytes(
                config.monorepo_path,
                source_path,
                max_file_bytes=config.librarian_max_file_bytes,
            )
            != raw
        ):
            raise ConfigurationError(
                message="Canonical document cutover source changed during preflight"
            )
        records_total += len(records)
    return len(discovered), records_total


def main() -> None:
    """Run the preflight as a bounded one-shot process."""
    documents, records = run_document_cutover_preflight()
    print(
        json.dumps(
            {"documents": documents, "records": records, "status": "succeeded"},
            separators=(",", ":"),
            sort_keys=True,
        )
    )


if __name__ == "__main__":
    main()


__all__ = ["run_document_cutover_preflight"]
