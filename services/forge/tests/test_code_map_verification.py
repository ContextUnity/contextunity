"""Cross-process Code Map verification receipt tests."""

from __future__ import annotations

import asyncio
import fcntl
import json
import multiprocessing
import os
import signal
import sqlite3
import threading
import time
from collections.abc import Callable
from pathlib import Path
from typing import cast

import pytest

from contextunity.forge.workspace import code_map_currentness, code_map_verification
from contextunity.forge.workspace.code_map import index_builder
from contextunity.forge.workspace.exceptions import LocalEvidenceUnavailableError
from contextunity.forge.workspace.identity import LocalWorkspace


def _write(root: Path, relative: str, content: str) -> None:
    path = root / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")


def _workspace(root: Path, workspace_id: str = "verification-receipt") -> LocalWorkspace:
    cache = root / ".cache"
    return LocalWorkspace(root, root, cache, workspace_id)


def _prepare(root: Path) -> tuple[LocalWorkspace, Path]:
    _write(root, "services/demo/worker.py", "def target() -> None: pass\n")
    workspace = _workspace(root)
    database = code_map_currentness.index_database(workspace)
    index_builder.build(root, database, force=True)
    return workspace, database


def _verify_in_process(root: str, workspace_id: str, counter: str) -> None:
    """Count complete validators from forked processes without sharing Python state."""
    workspace = _workspace(Path(root), workspace_id)
    original_verify = cast(
        Callable[
            [LocalWorkspace, tuple[str, str], code_map_verification.DatabaseGeneration],
            code_map_verification.VerifiedGeneration,
        ],
        getattr(code_map_verification, "_verify"),
    )

    def counted_verify(
        verified_workspace: LocalWorkspace,
        revision: tuple[str, str],
        generation: code_map_verification.DatabaseGeneration,
    ) -> code_map_verification.VerifiedGeneration:
        descriptor = os.open(counter, os.O_WRONLY | os.O_APPEND | os.O_CREAT, 0o600)
        try:
            os.write(descriptor, b"1")
        finally:
            os.close(descriptor)
        return original_verify(verified_workspace, revision, generation)

    code_map_verification._verify = counted_verify  # type: ignore[assignment]
    verified = asyncio.run(code_map_verification.verify(workspace))
    assert verified.source_current


def _crash_with_verification_lock(lock_path: str) -> None:
    descriptor = os.open(lock_path, os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW, 0o600)
    os.fchmod(descriptor, 0o600)
    fcntl.flock(descriptor, fcntl.LOCK_EX)
    os._exit(0)


def _stop_with_verification_lock(lock_path: str, held_path: str) -> None:
    descriptor = os.open(lock_path, os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW, 0o600)
    os.fchmod(descriptor, 0o600)
    fcntl.flock(descriptor, fcntl.LOCK_EX)
    Path(held_path).write_text("held", encoding="utf-8")
    os.kill(os.getpid(), signal.SIGSTOP)


@pytest.mark.parametrize("process_count", [2, 5, 25])
def test_processes_coalesce_full_validation_for_one_exact_generation(
    tmp_path: Path, process_count: int
) -> None:
    workspace, _database = _prepare(tmp_path)
    counter = tmp_path / "validator-count"
    context = multiprocessing.get_context("fork")
    processes = [
        context.Process(
            target=_verify_in_process,
            args=(str(tmp_path), workspace.workspace_id, str(counter)),
        )
        for _ in range(process_count)
    ]
    for process in processes:
        process.start()
    for process in processes:
        process.join(timeout=10)
        assert process.exitcode == 0

    assert counter.read_bytes() == b"1"


def test_process_restart_reuses_the_exact_receipt(tmp_path: Path) -> None:
    workspace, _database = _prepare(tmp_path)
    counter = tmp_path / "validator-count"
    context = multiprocessing.get_context("fork")
    for _ in range(2):
        process = context.Process(
            target=_verify_in_process,
            args=(str(tmp_path), workspace.workspace_id, str(counter)),
        )
        process.start()
        process.join(timeout=10)
        assert process.exitcode == 0

    assert counter.read_bytes() == b"1"


def test_receipt_rejects_source_drift_database_replacement_and_tamper(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    workspace, database = _prepare(tmp_path)
    assert asyncio.run(code_map_verification.verify(workspace)).source_current
    original_verify = cast(
        Callable[
            [LocalWorkspace, tuple[str, str], code_map_verification.DatabaseGeneration],
            code_map_verification.VerifiedGeneration,
        ],
        getattr(code_map_verification, "_verify"),
    )
    calls = 0

    def counted_verify(
        verified_workspace: LocalWorkspace,
        captured_revision: tuple[str, str],
        generation: code_map_verification.DatabaseGeneration,
    ) -> code_map_verification.VerifiedGeneration:
        nonlocal calls
        calls += 1
        return original_verify(verified_workspace, captured_revision, generation)

    monkeypatch.setattr(code_map_verification, "_verify", counted_verify)
    _write(tmp_path, "services/demo/worker.py", "def changed() -> None: pass\n")
    drifted = code_map_currentness.source_revision(workspace.root, database)
    assert not code_map_verification.verify_snapshot(workspace, drifted).source_current
    assert calls == 1

    _write(tmp_path, "services/demo/worker.py", "def target() -> None: pass\n")
    replacement = tmp_path / ".cache" / "replacement.sqlite"
    index_builder.build(tmp_path, replacement, force=True)
    os.replace(replacement, database)
    restored = code_map_currentness.source_revision(workspace.root, database)
    assert code_map_verification.verify_snapshot(workspace, restored).source_current
    assert calls == 2

    with sqlite3.connect(database) as connection:
        connection.execute("UPDATE metadata SET value = 'forged' WHERE key = 'schema_version'")
        connection.commit()
    with pytest.raises(LocalEvidenceUnavailableError):
        code_map_verification.verify_snapshot(workspace, restored)
    assert calls == 3


@pytest.mark.parametrize("mutation", ["malformed", "mode", "symlink"])
def test_unsafe_receipt_forces_full_validation(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, mutation: str
) -> None:
    workspace, _database = _prepare(tmp_path)
    assert asyncio.run(code_map_verification.verify(workspace)).source_current
    receipt = workspace.cache_dir / "code-map-verification-receipt"
    if mutation == "malformed":
        receipt.write_bytes(b"not-json")
    elif mutation == "mode":
        receipt.chmod(0o644)
    else:
        receipt.unlink()
        receipt.symlink_to(tmp_path / "forged-receipt")
    original_verify = cast(
        Callable[
            [LocalWorkspace, tuple[str, str], code_map_verification.DatabaseGeneration],
            code_map_verification.VerifiedGeneration,
        ],
        getattr(code_map_verification, "_verify"),
    )
    calls = 0

    def counted_verify(
        verified_workspace: LocalWorkspace,
        captured_revision: tuple[str, str],
        generation: code_map_verification.DatabaseGeneration,
    ) -> code_map_verification.VerifiedGeneration:
        nonlocal calls
        calls += 1
        return original_verify(verified_workspace, captured_revision, generation)

    monkeypatch.setattr(code_map_verification, "_verify", counted_verify)
    assert asyncio.run(code_map_verification.verify(workspace)).source_current
    assert calls == 1


def test_crashed_lock_holder_releases_cross_process_verifier(tmp_path: Path) -> None:
    workspace, _database = _prepare(tmp_path)
    lock_path = workspace.cache_dir / "code-map-verification-lock"
    process = multiprocessing.get_context("fork").Process(
        target=_crash_with_verification_lock, args=(str(lock_path),)
    )
    process.start()
    process.join(timeout=10)
    assert process.exitcode == 0

    assert asyncio.run(code_map_verification.verify(workspace)).source_current


@pytest.mark.asyncio
async def test_sigstop_lock_holder_fails_within_the_bounded_wait(tmp_path: Path) -> None:
    workspace, _database = _prepare(tmp_path)
    lock_path = workspace.cache_dir / "code-map-verification-lock"
    held_path = tmp_path / "lock-held"
    process = multiprocessing.get_context("fork").Process(
        target=_stop_with_verification_lock, args=(str(lock_path), str(held_path))
    )
    process.start()
    deadline = time.monotonic() + 5
    while not held_path.exists() and time.monotonic() < deadline:
        await asyncio.sleep(0.01)
    assert held_path.exists()
    try:
        started = time.monotonic()
        with pytest.raises(LocalEvidenceUnavailableError, match="lock is unavailable"):
            await code_map_verification.verify(workspace)
        assert time.monotonic() - started < 3
    finally:
        assert process.pid is not None
        os.kill(process.pid, signal.SIGCONT)
        process.join(timeout=10)
        assert process.exitcode == 0


@pytest.mark.asyncio
async def test_structured_receipt_forgery_forces_full_validation(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    workspace, _database = _prepare(tmp_path)
    assert (await code_map_verification.verify(workspace)).source_current
    receipt = workspace.cache_dir / "code-map-verification-receipt"
    content = json.loads(receipt.read_text(encoding="utf-8"))
    content["commitments"]["corpus_hash"] = "0" * 64
    receipt.write_text(json.dumps(content), encoding="utf-8")
    original_verify = cast(
        Callable[
            [LocalWorkspace, tuple[str, str], code_map_verification.DatabaseGeneration],
            code_map_verification.VerifiedGeneration,
        ],
        getattr(code_map_verification, "_verify"),
    )
    calls = 0

    def counted_verify(
        verified_workspace: LocalWorkspace,
        revision: tuple[str, str],
        generation: code_map_verification.DatabaseGeneration,
    ) -> code_map_verification.VerifiedGeneration:
        nonlocal calls
        calls += 1
        return original_verify(verified_workspace, revision, generation)

    monkeypatch.setattr(code_map_verification, "_verify", counted_verify)
    assert (await code_map_verification.verify(workspace)).source_current
    assert calls == 1


@pytest.mark.asyncio
async def test_insecure_cache_and_database_never_fall_back_to_validation(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    workspace, database = _prepare(tmp_path)

    def unexpected_verify(
        _workspace: LocalWorkspace,
        _revision: tuple[str, str],
        _generation: code_map_verification.DatabaseGeneration,
    ) -> code_map_verification.VerifiedGeneration:
        pytest.fail("unsafe filesystem state must not reach full validation")

    monkeypatch.setattr(code_map_verification, "_verify", unexpected_verify)
    workspace.cache_dir.chmod(0o777)
    with pytest.raises(LocalEvidenceUnavailableError, match="cache is unsafe"):
        await code_map_verification.verify(workspace)
    workspace.cache_dir.chmod(0o755)

    database.chmod(0o666)
    with pytest.raises(LocalEvidenceUnavailableError, match="database is unsafe"):
        await code_map_verification.verify(workspace)
    database.chmod(0o644)

    replacement = tmp_path / "replacement.sqlite"
    replacement.write_bytes(database.read_bytes())
    database.unlink()
    database.symlink_to(replacement)
    with pytest.raises(LocalEvidenceUnavailableError, match="database is unavailable"):
        await code_map_verification.verify(workspace)


@pytest.mark.asyncio
async def test_secure_lock_cleans_bounded_crash_left_receipt_artifacts(tmp_path: Path) -> None:
    workspace, _database = _prepare(tmp_path)
    for number in range(20):
        (workspace.cache_dir / f".code-map-verification-receipt.{number:02d}").write_text(
            "partial", encoding="utf-8"
        )

    assert (await code_map_verification.verify(workspace)).source_current
    leftovers = list(workspace.cache_dir.glob(".code-map-verification-receipt.*"))
    assert len(leftovers) <= 4


@pytest.mark.asyncio
async def test_verification_rejects_source_mutation_before_its_final_capture(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    workspace, _database = _prepare(tmp_path)
    real_capture = cast(
        Callable[
            [LocalWorkspace], tuple[tuple[str, str], code_map_verification.DatabaseGeneration]
        ],
        getattr(code_map_verification, "_captured_generation"),
    )
    captures = 0

    def mutate_before_final_capture(
        captured_workspace: LocalWorkspace,
    ) -> tuple[tuple[str, str], code_map_verification.DatabaseGeneration]:
        nonlocal captures
        captures += 1
        if captures == 3:
            _write(tmp_path, "services/demo/worker.py", "def changed() -> None: pass\n")
        return real_capture(captured_workspace)

    monkeypatch.setattr(
        code_map_verification, "_captured_generation", mutate_before_final_capture
    )

    with pytest.raises(LocalEvidenceUnavailableError, match="changed during verification"):
        await code_map_verification.verify(workspace)
    assert not (workspace.cache_dir / "code-map-verification-receipt").exists()


@pytest.mark.asyncio
async def test_cancelled_leader_finishes_and_a_later_request_reuses_receipt(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    workspace, _database = _prepare(tmp_path)
    entered = threading.Event()
    release = threading.Event()
    original_verify = cast(
        Callable[
            [LocalWorkspace, tuple[str, str], code_map_verification.DatabaseGeneration],
            code_map_verification.VerifiedGeneration,
        ],
        getattr(code_map_verification, "_verify"),
    )

    def blocked_verify(
        verified_workspace: LocalWorkspace,
        captured_revision: tuple[str, str],
        generation: code_map_verification.DatabaseGeneration,
    ) -> code_map_verification.VerifiedGeneration:
        entered.set()
        assert release.wait(timeout=5)
        return original_verify(verified_workspace, captured_revision, generation)

    monkeypatch.setattr(code_map_verification, "_verify", blocked_verify)
    task = asyncio.create_task(code_map_verification.verify(workspace))
    assert await asyncio.to_thread(entered.wait, 5)
    task.cancel()
    release.set()
    with pytest.raises(asyncio.CancelledError):
        await task

    def unexpected_verify(
        _workspace: LocalWorkspace,
        _revision: tuple[str, str],
        _generation: code_map_verification.DatabaseGeneration,
    ) -> code_map_verification.VerifiedGeneration:
        pytest.fail("receipt should survive leader cancellation")

    monkeypatch.setattr(code_map_verification, "_verify", unexpected_verify)
    assert (await code_map_verification.verify(workspace)).source_current
