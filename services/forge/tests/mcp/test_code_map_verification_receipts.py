"""Code Map verification receipt integrity tests."""

from __future__ import annotations

import asyncio
import os
import sqlite3
import stat
from collections.abc import Callable
from contextlib import closing
from pathlib import Path

import pytest

from contextunity.forge.workspace import (
    code_map_currentness,
    code_map_verification,
    code_map_verification_receipts,
)
from contextunity.forge.workspace.code_map import index_builder
from contextunity.forge.workspace.code_map_request import QueryRequest
from contextunity.forge.workspace.code_map_verification_database import (
    RECEIPT_NAME,
    TEMP_RECEIPT_PREFIX,
    DatabaseGeneration,
    VerifiedGeneration,
    database_generation_for_workspace,
    open_cache_directory,
    open_database_file,
)
from contextunity.forge.workspace.code_map_verification_generation import (
    GenerationCapture,
    GenerationVerifier,
    verify,
)
from contextunity.forge.workspace.code_map_verification_receipts import MAX_RECEIPT_BYTES
from contextunity.forge.workspace.exceptions import LocalEvidenceUnavailableError
from contextunity.forge.workspace.identity import LocalWorkspace


def _write(root: Path, relative: str, content: str) -> None:
    path = root / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")


def _workspace(root: Path) -> LocalWorkspace:
    return LocalWorkspace(root, root, root / ".cache", "verification-receipt")


def _prepare(root: Path) -> tuple[LocalWorkspace, Path]:
    _write(root, "services/demo/worker.py", "def target() -> None: pass\n")
    workspace = _workspace(root)
    workspace.cache_dir.mkdir(mode=0o700)
    database = code_map_currentness.index_database(workspace)
    index_builder.build(root, database, force=True)
    return workspace, database


def test_opened_database_rejects_replacement_with_mismatched_expected_generation(
    tmp_path: Path,
) -> None:
    workspace, database = _prepare(tmp_path)
    expected = database_generation_for_workspace(workspace)
    replacement = workspace.cache_dir / "replacement.sqlite"
    index_builder.build(tmp_path, replacement, force=True)
    os.replace(replacement, database)

    directory = open_cache_directory(workspace)
    try:
        with pytest.raises(LocalEvidenceUnavailableError, match="generation changed"):
            open_database_file(directory, expected)
    finally:
        os.close(directory)


def test_receipt_rejects_source_drift_database_replacement_and_tamper(
    tmp_path: Path,
) -> None:
    workspace, database = _prepare(tmp_path)
    assert asyncio.run(code_map_verification.verify(workspace)).source_current
    _write(tmp_path, "services/demo/worker.py", "def changed() -> None: pass\n")
    drifted = code_map_currentness.source_revision(workspace.root, database)
    assert not code_map_verification.verify_snapshot(workspace, drifted).source_current

    _write(tmp_path, "services/demo/worker.py", "def target() -> None: pass\n")
    replacement = tmp_path / ".cache" / "replacement.sqlite"
    index_builder.build(tmp_path, replacement, force=True)
    os.replace(replacement, database)
    restored = code_map_currentness.source_revision(workspace.root, database)
    assert code_map_verification.verify_snapshot(workspace, restored).source_current

    with closing(sqlite3.connect(database)) as connection, connection:
        connection.execute("UPDATE metadata SET value = 'forged' WHERE key = 'schema_version'")
        connection.commit()
    with pytest.raises(LocalEvidenceUnavailableError):
        code_map_verification.verify_snapshot(workspace, restored)


@pytest.mark.parametrize("mutation", ["malformed", "mode", "symlink"])
def test_unsafe_receipt_forces_full_validation(tmp_path: Path, mutation: str) -> None:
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
    assert asyncio.run(code_map_verification.verify(workspace)).source_current


@pytest.mark.asyncio
@pytest.mark.parametrize("mutation", ["oversize", "wrong-key", "generation-mutation"])
async def test_receipt_parser_rejects_bounded_invalid_receipts_and_revalidates(
    tmp_path: Path,
    mutation: str,
) -> None:
    workspace, _database = _prepare(tmp_path)
    certificate = await code_map_verification.verify(workspace)
    receipt = workspace.cache_dir / "code-map-verification-receipt"
    published = receipt.read_bytes()
    if mutation == "oversize":
        receipt.write_bytes(published + b" " * (MAX_RECEIPT_BYTES + 1 - len(published)))
    elif mutation == "wrong-key":
        assert b'"commitments":' in published
        receipt.write_bytes(published.replace(b'"commitments":', b'"unexpected__":', 1))
    else:
        expected_prefix = f'"database":[{certificate.database_generation.device},'.encode()
        replacement_prefix = f'"database":[{certificate.database_generation.device + 1},'.encode()
        assert expected_prefix in published
        receipt.write_bytes(published.replace(expected_prefix, replacement_prefix, 1))

    validations = 0

    def count_full_validation(
        workspace: LocalWorkspace,
        revision: tuple[str, str],
        generation: DatabaseGeneration,
        *,
        check: Callable[[], None] | None = None,
        request: QueryRequest | None = None,
    ) -> VerifiedGeneration:
        nonlocal validations
        validations += 1
        return code_map_verification_receipts.verify_database(
            workspace, revision, generation, check=check, request=request
        )

    verifier: GenerationVerifier = count_full_validation
    current = await verify(workspace, verifier=verifier)

    assert validations == 1
    assert current.source_current


@pytest.mark.asyncio
async def test_tampered_published_receipt_forces_one_full_validation(
    tmp_path: Path,
) -> None:
    workspace, _database = _prepare(tmp_path)
    assert (await code_map_verification.verify(workspace)).source_current
    receipt = workspace.cache_dir / "code-map-verification-receipt"
    published = receipt.read_bytes()
    assert published
    tampered = bytearray(published)
    tampered[-1] ^= 1
    receipt.write_bytes(tampered)

    validations = 0

    def count_full_validation(
        workspace: LocalWorkspace,
        revision: tuple[str, str],
        generation: DatabaseGeneration,
        *,
        check: Callable[[], None] | None = None,
        request: QueryRequest | None = None,
    ) -> VerifiedGeneration:
        nonlocal validations
        validations += 1
        return code_map_verification_receipts.verify_database(
            workspace, revision, generation, check=check, request=request
        )

    verifier: GenerationVerifier = count_full_validation
    current = await verify(workspace, verifier=verifier)

    assert validations == 1
    assert current.source_current


@pytest.mark.asyncio
async def test_insecure_cache_and_database_never_fall_back_to_validation(
    tmp_path: Path,
) -> None:
    workspace, database = _prepare(tmp_path)

    def unexpected_verify(
        workspace: LocalWorkspace,
        revision: tuple[str, str],
        generation: DatabaseGeneration,
        *,
        check: Callable[[], None] | None = None,
        request: QueryRequest | None = None,
    ) -> VerifiedGeneration:
        del workspace, revision, generation, check, request
        pytest.fail("unsafe filesystem state must not reach full validation")

    verifier: GenerationVerifier = unexpected_verify
    cache_mode = stat.S_IMODE(workspace.cache_dir.stat().st_mode)
    workspace.cache_dir.chmod(0o777)
    try:
        with pytest.raises(LocalEvidenceUnavailableError, match="cache is unsafe"):
            await verify(workspace, verifier=verifier)
    finally:
        workspace.cache_dir.chmod(cache_mode)

    database_mode = stat.S_IMODE(database.stat().st_mode)
    database.chmod(0o666)
    try:
        with pytest.raises(LocalEvidenceUnavailableError, match="database is unsafe"):
            await verify(workspace, verifier=verifier)
    finally:
        database.chmod(database_mode)

    replacement = tmp_path / "replacement.sqlite"
    replacement.write_bytes(database.read_bytes())
    database.unlink()
    database.symlink_to(replacement)
    with pytest.raises(LocalEvidenceUnavailableError, match="database is unavailable"):
        await verify(workspace, verifier=verifier)


@pytest.mark.asyncio
async def test_verification_rejects_source_mutation_before_its_final_capture(
    tmp_path: Path,
) -> None:
    workspace, _database = _prepare(tmp_path)
    real_capture: GenerationCapture = code_map_verification_receipts.captured_generation
    captures = 0

    def mutate_before_final_capture(
        workspace: LocalWorkspace,
        *,
        check: Callable[[], None] | None = None,
    ) -> tuple[tuple[str, str], code_map_verification.DatabaseGeneration]:
        nonlocal captures
        captures += 1
        if captures == 3:
            _write(tmp_path, "services/demo/worker.py", "def changed() -> None: pass\n")
        return real_capture(workspace, check=check)

    capture: GenerationCapture = mutate_before_final_capture

    with pytest.raises(LocalEvidenceUnavailableError, match="changed during verification"):
        await verify(workspace, capture=capture)
    assert not (workspace.cache_dir / "code-map-verification-receipt").exists()


def test_publish_receipt_retries_short_writes_until_the_receipt_is_complete(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    workspace, _database = _prepare(tmp_path)
    generation = asyncio.run(code_map_verification.verify(workspace))
    real_write = os.write

    def write_one_byte(descriptor: int, content: bytes) -> int:
        return real_write(descriptor, content[:1])

    monkeypatch.setattr(code_map_verification_receipts.os, "write", write_one_byte)
    directory = open_cache_directory(workspace)
    try:
        code_map_verification_receipts.publish_receipt(directory, generation)
        reused = code_map_verification_receipts.reuse_receipt(
            workspace,
            directory,
            generation.source_revision,
            generation.database_generation,
        )
    finally:
        os.close(directory)

    assert reused == generation


@pytest.mark.parametrize("progress", [0, -1])
def test_publish_receipt_rejects_non_progress_and_preserves_the_prior_receipt(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, progress: int
) -> None:
    workspace, _database = _prepare(tmp_path)
    generation = asyncio.run(code_map_verification.verify(workspace))
    receipt = workspace.cache_dir / RECEIPT_NAME
    prior = receipt.read_bytes()

    def write_without_progress(_descriptor: int, _content: bytes) -> int:
        return progress

    monkeypatch.setattr(code_map_verification_receipts.os, "write", write_without_progress)
    directory = open_cache_directory(workspace)
    try:
        with pytest.raises(LocalEvidenceUnavailableError, match="Unable to publish"):
            code_map_verification_receipts.publish_receipt(directory, generation)
    finally:
        os.close(directory)

    assert receipt.read_bytes() == prior
    assert not list(workspace.cache_dir.glob(f"{TEMP_RECEIPT_PREFIX}*"))


def test_cleanup_receipt_temps_removes_regular_artifacts_but_keeps_matching_directories(
    tmp_path: Path,
) -> None:
    workspace, _database = _prepare(tmp_path)
    artifact = workspace.cache_dir / f"{TEMP_RECEIPT_PREFIX}artifact"
    artifact.write_bytes(b"partial")
    directory = workspace.cache_dir / f"{TEMP_RECEIPT_PREFIX}directory"
    directory.mkdir()

    descriptor = open_cache_directory(workspace)
    try:
        code_map_verification_receipts.cleanup_receipt_temps(descriptor)
    finally:
        os.close(descriptor)

    assert not artifact.exists()
    assert directory.is_dir()


def test_cleanup_receipt_temps_keeps_matching_symlink_and_target(
    tmp_path: Path,
) -> None:
    workspace, _database = _prepare(tmp_path)
    target = tmp_path / "receipt-target"
    target.write_bytes(b"target receipt")
    symlink = workspace.cache_dir / f"{TEMP_RECEIPT_PREFIX}symlink"
    symlink.symlink_to(target)

    descriptor = open_cache_directory(workspace)
    try:
        code_map_verification_receipts.cleanup_receipt_temps(descriptor)
    finally:
        os.close(descriptor)

    assert symlink.is_symlink()
    assert target.read_bytes() == b"target receipt"
