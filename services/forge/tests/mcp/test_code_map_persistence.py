"""Behavioral tests for stdio-only local checkout evidence MCP tools."""

from __future__ import annotations

import hashlib
import os
import shutil
import signal
import sqlite3
import subprocess
import sys
from pathlib import Path

import pytest
from support.workspace_mcp_fixtures import (
    secure_cache_directory,
    workspace_config,
)

from contextunity.forge.workspace.exceptions import (
    LocalEvidenceInvalidArgumentError,
    LocalEvidenceUnavailableError,
)

pytest_plugins = ("support.workspace_mcp_fixtures",)


@pytest.mark.skipif(os.name != "posix", reason="requires a POSIX killable worker process")
def test_code_map_publication_keeps_prior_database_recoverable_when_worker_is_killed(
    workspace: Path,
) -> None:
    from contextunity.forge.workspace.code_map import index_builder

    source = workspace / "packages" / "core" / "example.py"
    source.parent.mkdir(parents=True)
    source.write_text("def example() -> str:\n    return 'old'\n", encoding="utf-8")
    cache = secure_cache_directory(workspace / ".cache")
    target = cache / "code-map.sqlite"
    old_result = index_builder.build(workspace, target, force=True)
    old_bytes = target.read_bytes()

    source.write_text("def example() -> str:\n    return 'new'\n", encoding="utf-8")
    worker = subprocess.Popen(
        [
            sys.executable,
            "-c",
            """
import asyncio
import os
import signal
import sys
from pathlib import Path

from contextunity.forge.jobs.contracts import CODE_MAP_REFRESH_KIND
from contextunity.forge.jobs.registry import ForgeJobRegistry
from contextunity.forge.jobs.repository import ForgeJobRepository
from contextunity.forge.jobs.runner import run_forge_job_once
from contextunity.forge.workspace.code_map.refresh_job import (
    desired_code_map_revision,
    register_code_map_refresh_job,
)
from contextunity.forge.workspace.identity import LocalWorkspace

root = Path(sys.argv[1])
cache = Path(sys.argv[2])
target = cache / "code-map.sqlite"
workspace = LocalWorkspace(root, root.parent, cache, "workspace-publication-kill")
repository = ForgeJobRepository(cache / "jobs.sqlite3")
repository.enqueue(
    workspace_id=workspace.workspace_id,
    kind=CODE_MAP_REFRESH_KIND,
    resource_key="code-map",
    revision=desired_code_map_revision(root),
    payload={},
)
original_replace = Path.replace

def kill_before_staged_publish(path, destination):
    if path.parent == cache and path.name.startswith(".code-map.") and Path(destination) == target:
        os.kill(os.getpid(), signal.SIGKILL)
    return original_replace(path, destination)

Path.replace = kill_before_staged_publish
registry = ForgeJobRegistry()
register_code_map_refresh_job(registry, repository, workspace)
asyncio.run(
    run_forge_job_once(
        repository,
        workspace.workspace_id,
        registry,
        owner="worker-publication-kill",
    )
)
""",
            str(workspace),
            str(cache),
        ],
        cwd=workspace,
    )
    try:
        worker.wait(timeout=15)
    except subprocess.TimeoutExpired:
        worker.kill()
        worker.wait()
        pytest.fail("Code Map worker did not reach the publication boundary")

    assert worker.returncode == -signal.SIGKILL
    assert target.read_bytes() == old_bytes
    assert list(cache.glob(".code-map.*.sqlite"))
    with sqlite3.connect(target) as connection:
        assert connection.execute("PRAGMA integrity_check").fetchone() == ("ok",)
        assert connection.execute(
            "SELECT value FROM metadata WHERE key = 'corpus_hash'"
        ).fetchone() == (old_result["corpus_hash"],)


def test_workspace_identity_changes_when_repository_is_replaced_at_same_path(
    workspace: Path,
) -> None:
    from contextunity.forge.workspace.identity import resolve_workspace

    first = resolve_workspace(workspace_config(workspace), cache_root=workspace.parent / ".cache")
    legacy_id = hashlib.sha256(
        f"{workspace.resolve()}\0{(workspace / '.git').resolve()}".encode()
    ).hexdigest()[:24]
    assert first.workspace_id == legacy_id
    shutil.rmtree(workspace / ".git")
    (workspace / ".git").mkdir()

    second = resolve_workspace(workspace_config(workspace), cache_root=workspace.parent / ".cache")

    assert second.workspace_id != first.workspace_id
    assert second.cache_dir != first.cache_dir


def test_source_snapshot_is_descriptor_bound_bounded_and_ephemeral(tmp_path: Path) -> None:
    from contextunity.forge.workspace.source_snapshot import source_snapshot

    root = tmp_path / "repo"
    cache = secure_cache_directory(tmp_path / "cache")
    source = root / "packages" / "core" / "example.py"
    source.parent.mkdir(parents=True)
    source.write_text("ok", encoding="utf-8")

    with source_snapshot(
        root,
        ["packages/core/example.py"],
        cache_dir=cache,
        max_files=1,
        max_file_bytes=2,
        max_total_bytes=2,
    ) as snapshot:
        copied = snapshot.root / "packages" / "core" / "example.py"
        assert copied.read_text(encoding="utf-8") == "ok"
        snapshot_root = snapshot.root
    assert not snapshot_root.exists()

    source.write_text("too large", encoding="utf-8")
    with pytest.raises(LocalEvidenceUnavailableError, match="byte bound"):
        with source_snapshot(
            root,
            ["packages/core/example.py"],
            cache_dir=cache,
            max_files=1,
            max_file_bytes=2,
            max_total_bytes=2,
        ):
            pass
    assert not list(cache.glob(".source-snapshot.*"))

    source.unlink()
    outside = tmp_path / "outside.py"
    outside.write_text("ok", encoding="utf-8")
    source.symlink_to(outside)
    with pytest.raises(LocalEvidenceInvalidArgumentError, match="symlink|regular"):
        with source_snapshot(
            root,
            ["packages/core/example.py"],
            cache_dir=cache,
            max_files=1,
            max_file_bytes=2,
            max_total_bytes=2,
        ):
            pass


def test_source_snapshot_captures_legacy_file_facts_and_corpus_framing(tmp_path: Path) -> None:
    """Descriptor copying preserves the canonical file facts and corpus framing."""
    from contextunity.forge.workspace.code_map.index_model import corpus_hash
    from contextunity.forge.workspace.source_snapshot import file_digest, source_snapshot

    root = tmp_path / "repo"
    cache = secure_cache_directory(tmp_path / "cache")
    contents = {
        "packages/core/empty.py": b"",
        "packages/core/line.py": b"first\nsecond\n",
        "services/demo/final.py": b"only line",
    }
    for relative, content in contents.items():
        path = root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(content)
    paths = tuple(root / relative for relative in contents)
    expected_facts = {relative: file_digest(root / relative) for relative in contents}

    with source_snapshot(
        root,
        contents,
        cache_dir=cache,
        max_files=len(contents),
        max_file_bytes=64,
        max_total_bytes=64,
    ) as snapshot:
        captured_facts = {
            relative: (info.digest, info.lines) for relative, info in snapshot.source_info.items()
        }
        assert captured_facts == expected_facts
        assert snapshot.corpus_hash == corpus_hash(root, paths)


def test_source_snapshot_rejects_replaced_cache_and_preserves_aba_replacement(
    tmp_path: Path,
) -> None:
    """A cache-path replacement cannot receive snapshot writes or cleanup."""
    from contextunity.forge.workspace.source_snapshot import source_snapshot

    root = tmp_path / "repo"
    cache = tmp_path / "cache"
    source = root / "packages" / "core" / "example.py"
    source.parent.mkdir(parents=True)
    source.write_text("ok", encoding="utf-8")
    cache.mkdir(mode=0o700)
    admitted_cache = tmp_path / "admitted-cache"
    callback_count = 0
    stage_name = ""

    def replace_cache_after_staging() -> None:
        nonlocal callback_count, stage_name
        callback_count += 1
        if callback_count != 3:
            return
        staged = next(cache.glob(".source-snapshot.*"))
        stage_name = staged.name
        cache.rename(admitted_cache)
        cache.mkdir(mode=0o700)
        replacement_stage = cache / stage_name
        replacement_stage.mkdir()
        (replacement_stage / "sentinel").write_text("replacement", encoding="utf-8")

    with pytest.raises(LocalEvidenceUnavailableError, match="cache.*replaced"):
        with source_snapshot(
            root,
            ["packages/core/example.py"],
            cache_dir=cache,
            max_files=1,
            max_file_bytes=2,
            max_total_bytes=2,
            check=replace_cache_after_staging,
        ):
            pass

    assert (cache / stage_name / "sentinel").read_text(encoding="utf-8") == "replacement"
    assert not list(admitted_cache.glob(".source-snapshot.*"))


@pytest.mark.parametrize(
    ("replacement", "message"),
    (
        ("root", "root.*replaced"),
        ("ancestor", "ancestor.*replaced"),
        ("file", "source.*replaced"),
    ),
)
def test_source_snapshot_rechecks_route_after_final_file_version(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    replacement: str,
    message: str,
) -> None:
    """A route replacement after the final version check must fail closed."""
    import contextunity.forge.workspace.source_snapshot as snapshot_module

    root = tmp_path / "repo"
    cache = secure_cache_directory(tmp_path / "cache")
    source = root / "packages" / "core" / "example.py"
    source.parent.mkdir(parents=True)
    source.write_text("ok", encoding="utf-8")
    original_same_file_version = snapshot_module.same_file_version
    version_checks = 0

    def replace_after_final_version(before: os.stat_result, after: os.stat_result) -> bool:
        nonlocal version_checks
        version_checks += 1
        if version_checks == 2:
            if replacement == "root":
                root.rename(tmp_path / "replaced-root")
                source.parent.mkdir(parents=True)
                source.write_text("replacement", encoding="utf-8")
            elif replacement == "ancestor":
                source.parent.rename(tmp_path / "replaced-ancestor")
                source.parent.mkdir(parents=True)
                source.write_text("replacement", encoding="utf-8")
            else:
                source.rename(tmp_path / "replaced-file.py")
                source.write_text("replacement", encoding="utf-8")
        return original_same_file_version(before, after)

    monkeypatch.setattr(snapshot_module, "same_file_version", replace_after_final_version)

    with pytest.raises(LocalEvidenceUnavailableError, match=message):
        with snapshot_module.source_snapshot(
            root,
            ["packages/core/example.py"],
            cache_dir=cache,
            max_files=1,
            max_file_bytes=64,
            max_total_bytes=64,
        ):
            pass

    assert version_checks == 2


def test_source_snapshot_rejects_an_unsafe_cache_directory(tmp_path: Path) -> None:
    """A pre-existing group-readable cache is unavailable local evidence."""
    from contextunity.forge.workspace.source_snapshot import source_snapshot

    root = tmp_path / "repo"
    cache = tmp_path / "cache"
    source = root / "packages" / "core" / "example.py"
    source.parent.mkdir(parents=True)
    source.write_text("ok", encoding="utf-8")
    cache.mkdir(mode=0o700)
    cache.chmod(0o755)

    with pytest.raises(LocalEvidenceUnavailableError, match="cache.*unsafe"):
        with source_snapshot(
            root,
            ["packages/core/example.py"],
            cache_dir=cache,
            max_files=1,
            max_file_bytes=2,
            max_total_bytes=2,
        ):
            pass


def test_workspace_rejects_symlinked_cache_root(
    workspace: Path,
    tmp_path: Path,
) -> None:
    from contextunity.core.exceptions import ConfigurationError

    from contextunity.forge.workspace.identity import resolve_workspace

    target = tmp_path / "cache-target"
    target.mkdir()
    cache_link = tmp_path / "cache-link"
    cache_link.symlink_to(target, target_is_directory=True)

    with pytest.raises(ConfigurationError, match="symlink"):
        resolve_workspace(workspace_config(workspace), cache_root=cache_link)
