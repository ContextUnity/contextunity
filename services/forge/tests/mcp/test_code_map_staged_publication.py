from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

import pytest
from support.code_map_logical_relations import write_test_file
from support.workspace_mcp_fixtures import secure_cache_directory

from contextunity.forge import config as forge_config
from contextunity.forge.jobs.errors import ForgeJobConflictError, ForgeJobHandlerError
from contextunity.forge.workspace.code_map import index_builder
from contextunity.forge.workspace.code_map.code_map_publication import (
    build_validate_and_publish_code_map,
)
from contextunity.forge.workspace.code_map.index_types import JsonObject

PublicationFailureMode = Literal["integrity", "foreign-key", "build-failure", "stale-claim"]


@dataclass(frozen=True)
class _CodeMapCacheConfigFake:
    code_map_cache_reuse_enabled: bool


@dataclass(frozen=True)
class _PublicationFailureCase:
    name: str
    mode: PublicationFailureMode


_PUBLICATION_FAILURE_CASES = (
    _PublicationFailureCase("integrity", "integrity"),
    _PublicationFailureCase("foreign-key", "foreign-key"),
    _PublicationFailureCase("build-failure", "build-failure"),
    _PublicationFailureCase("stale-claim", "stale-claim"),
)


@pytest.mark.parametrize("failure_case", _PUBLICATION_FAILURE_CASES, ids=lambda case: case.name)
def test_refresh_job_never_replaces_prior_database_on_invalid_or_unfenced_build(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    failure_case: _PublicationFailureCase,
) -> None:
    root = tmp_path / "workspace"
    cache = secure_cache_directory(root / ".cache")
    write_test_file(root, "services/demo/worker.py", "def target() -> None: pass\n")
    target = cache / "code-map.sqlite"
    temporary = cache / ".code-map.red.sqlite"
    target.write_bytes(b"prior-valid-database")
    monkeypatch.setattr(
        forge_config,
        "get_config",
        lambda: _CodeMapCacheConfigFake(code_map_cache_reuse_enabled=True),
    )

    def adversarial_build(
        _root: Path, database: Path, *, force: bool, reuse_database: Path | None = None
    ) -> JsonObject:
        assert force is True
        assert reuse_database == target
        if failure_case.mode == "build-failure":
            raise RuntimeError("build failed")
        if failure_case.mode == "integrity":
            database.write_bytes(b"not-a-sqlite-database")
        elif failure_case.mode == "foreign-key":
            with sqlite3.connect(database) as connection:
                connection.executescript(
                    "CREATE TABLE nodes(node_id INTEGER PRIMARY KEY);"
                    "CREATE TABLE edges(src_node_id INTEGER REFERENCES nodes(node_id));"
                    "INSERT INTO edges(src_node_id) VALUES (999);"
                )
        else:
            index_builder.build(_root, database, force=True)
        return {"status": "rebuilt"}

    def claim_guard() -> None:
        if failure_case.mode == "stale-claim":
            raise ForgeJobConflictError("stale claim")

    with pytest.raises((RuntimeError, ForgeJobConflictError, ForgeJobHandlerError)):
        build_validate_and_publish_code_map(
            root,
            temporary,
            target,
            build=adversarial_build,
            claim_guard=claim_guard,
        )

    assert target.read_bytes() == b"prior-valid-database"
    assert not temporary.exists()
