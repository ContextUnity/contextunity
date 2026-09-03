from __future__ import annotations

import os
from collections.abc import Iterator
from pathlib import Path

import pytest
from support.code_map_logical_relations import write_test_file

from contextunity.forge.workspace import removal_proof
from contextunity.forge.workspace.contracts import RemovalProofRequest
from contextunity.forge.workspace.exceptions import LocalEvidenceInvalidArgumentError


def stable_worktree_fingerprint(_root: Path) -> str:
    """Provide the stable generation required by corpus-boundary tests."""
    return "f" * 64


def removal_request(
    *,
    baseline_revision: str,
    corpus_paths: list[str],
    forbidden: list[dict[str, str]],
) -> RemovalProofRequest:
    """Validate JSON-shaped removal-request fixtures at the public boundary."""
    return RemovalProofRequest.model_validate(
        {
            "baseline_revision": baseline_revision,
            "corpus_paths": corpus_paths,
            "forbidden": forbidden,
        }
    )


def test_removal_corpus_scans_previously_omitted_files(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(removal_proof, "worktree_fingerprint", stable_worktree_fingerprint)
    write_test_file(tmp_path, "extensions/commerce/src/replacement/module/__init__.py", "")
    for relative in (
        "extensions/commerce/node_modules/residual.txt",
        "extensions/commerce/generated/client.py",
        "extensions/commerce/package-lock.json",
    ):
        write_test_file(tmp_path, relative, "legacy.module.py\n")
    request = removal_request(
        baseline_revision="a" * 40,
        corpus_paths=["extensions/commerce"],
        forbidden=[
            {
                "kind": "module_path",
                "value": "legacy.module.py",
                "replacement_selector": "module:replacement.module",
            }
        ],
    )

    result = removal_proof.prove_removal(tmp_path, request)

    residual_paths = {item.path for item in result.findings if item.dimension == "residual"}
    assert residual_paths == {
        "extensions/commerce/generated/client.py",
        "extensions/commerce/node_modules/residual.txt",
        "extensions/commerce/package-lock.json",
    }
    assert result.outcome == "unresolved"


def test_removal_corpus_rejects_symlink_escape(tmp_path: Path) -> None:
    outside = tmp_path.parent / "outside-corpus"
    outside.mkdir(exist_ok=True)
    (tmp_path / "escape").symlink_to(outside, target_is_directory=True)
    request = removal_request(
        baseline_revision="a" * 40,
        corpus_paths=["escape"],
        forbidden=[
            {
                "kind": "module_path",
                "value": "legacy.module",
                "replacement_selector": "module:replacement.module",
            }
        ],
    )
    with pytest.raises(LocalEvidenceInvalidArgumentError):
        removal_proof.prove_removal(tmp_path, request)


def test_removal_missing_declared_corpus_is_incomplete(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(removal_proof, "worktree_fingerprint", stable_worktree_fingerprint)
    write_test_file(tmp_path, "extensions/commerce/src/replacement/module/__init__.py", "")
    request = removal_request(
        baseline_revision="a" * 40,
        corpus_paths=["extensions/commerce", "services/missing"],
        forbidden=[
            {
                "kind": "module_path",
                "value": "legacy.module.py",
                "replacement_selector": "module:replacement.module",
            }
        ],
    )
    result = removal_proof.prove_removal(tmp_path, request)
    assert result.outcome == "incomplete_corpus"
    assert result.parse_failed_count > 0


@pytest.mark.parametrize(
    ("entry_limit", "file_limit", "byte_limit", "file_count", "contents"),
    [
        pytest.param(2, 10, 1024, 3, "x", id="directory-entries"),
        pytest.param(10, 2, 1024, 3, "x", id="eligible-files"),
        pytest.param(10, 10, 4, 1, "oversized-file", id="corpus-bytes"),
    ],
)
def test_removal_corpus_traversal_stops_at_declared_capacity(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    entry_limit: int,
    file_limit: int,
    byte_limit: int,
    file_count: int,
    contents: str,
) -> None:
    monkeypatch.setattr(removal_proof, "worktree_fingerprint", stable_worktree_fingerprint)
    monkeypatch.setattr(removal_proof, "_MAX_CORPUS_ENTRIES", entry_limit)
    monkeypatch.setattr(removal_proof, "_MAX_CORPUS_FILES", file_limit)
    monkeypatch.setattr(removal_proof, "_MAX_CORPUS_BYTES", byte_limit)

    def rglob_must_not_run(_path: Path, _pattern: str) -> Iterator[Path]:
        pytest.fail("removal traversal must not materialize rglob")

    monkeypatch.setattr(Path, "rglob", rglob_must_not_run)
    for index in range(file_count):
        write_test_file(tmp_path, f"extensions/commerce/large/{index}.txt", contents)
    request = removal_request(
        baseline_revision="a" * 40,
        corpus_paths=["extensions/commerce"],
        forbidden=[
            {
                "kind": "module_path",
                "value": "legacy.module.py",
                "replacement_selector": "module:replacement.module",
            }
        ],
    )

    result = removal_proof.prove_removal(tmp_path, request)

    assert result.outcome == "incomplete_corpus"
    assert [item.name for item in result.dimensions] == [
        "graph",
        "residual",
        "git",
        "replacement",
    ]
    residual = next(item for item in result.dimensions if item.name == "residual")
    assert residual.status == "incomplete"
    assert residual.finding_count == 0
    assert result.excluded_count >= 1


@pytest.mark.parametrize(
    ("bound", "limit", "exact_count", "overflow_count"),
    [
        pytest.param("entries", 2, 2, 3, id="entries"),
        pytest.param("files", 2, 2, 3, id="files"),
        pytest.param("bytes", 2, 2, 3, id="bytes"),
    ],
)
def test_removal_corpus_capacity_accepts_exactly_and_rejects_plus_one(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    bound: str,
    limit: int,
    exact_count: int,
    overflow_count: int,
) -> None:
    root = tmp_path / "corpus"
    root.mkdir()
    monkeypatch.setattr(removal_proof, "worktree_fingerprint", stable_worktree_fingerprint)
    monkeypatch.setattr(removal_proof, "_MAX_CORPUS_ENTRIES", 100)
    monkeypatch.setattr(removal_proof, "_MAX_CORPUS_FILES", 100)
    monkeypatch.setattr(removal_proof, "_MAX_CORPUS_BYTES", 100)
    monkeypatch.setattr(removal_proof, f"_MAX_CORPUS_{bound.upper()}", limit)

    for index in range(exact_count):
        write_test_file(root, f"{index}.txt", "x")
    request = removal_request(
        baseline_revision="a" * 40,
        corpus_paths=["corpus"],
        forbidden=[
            {
                "kind": "module_path",
                "value": "legacy.module.py",
                "replacement_selector": "module:replacement.module",
            }
        ],
    )
    assert removal_proof.prove_removal(tmp_path, request).outcome == "replacement_unproven"

    for index in range(exact_count, overflow_count):
        write_test_file(root, f"{index}.txt", "x")
    overflow = removal_proof.prove_removal(tmp_path, request)
    assert overflow.outcome == "incomplete_corpus"
    assert overflow.excluded_count == 1


def test_removal_corpus_accepts_an_empty_declared_directory(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(removal_proof, "worktree_fingerprint", stable_worktree_fingerprint)
    (tmp_path / "extensions/commerce").mkdir(parents=True)
    request = removal_request(
        baseline_revision="a" * 40,
        corpus_paths=["extensions/commerce"],
        forbidden=[
            {
                "kind": "module_path",
                "value": "legacy.module.py",
                "replacement_selector": "module:replacement.module",
            }
        ],
    )

    result = removal_proof.prove_removal(tmp_path, request)

    assert result.outcome == "replacement_unproven"
    assert result.excluded_count == result.parse_failed_count == 0
    assert all(item.name != "corpus" for item in result.dimensions)


def test_removal_corpus_scans_dot_nested_and_large_ignored_generated_trees(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(removal_proof, "worktree_fingerprint", stable_worktree_fingerprint)
    monkeypatch.setattr(removal_proof, "_MAX_CORPUS_ENTRIES", 100)
    monkeypatch.setattr(removal_proof, "_MAX_CORPUS_BYTES", 1024)
    for index in range(3):
        write_test_file(
            tmp_path,
            f".dot/nested/node_modules/generated/{index}.txt",
            "legacy.module.py\n" if index == 2 else "clean\n",
        )
    write_test_file(tmp_path, ".dot/nested/replacement/module/__init__.py", "")
    monkeypatch.setattr(removal_proof, "_MAX_CORPUS_FILES", 2)
    request = removal_request(
        baseline_revision="a" * 40,
        corpus_paths=["."],
        forbidden=[
            {
                "kind": "module_path",
                "value": "legacy.module.py",
                "replacement_selector": "module:replacement.module",
            }
        ],
    )

    result = removal_proof.prove_removal(tmp_path, request)

    assert result.outcome == "incomplete_corpus"
    assert result.excluded_count >= 1
    assert not any(item.path and item.path.endswith("2.txt") for item in result.findings)


def test_removal_corpus_marks_internal_directory_symlink_incomplete(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(removal_proof, "worktree_fingerprint", stable_worktree_fingerprint)
    write_test_file(tmp_path, "hidden/residual.txt", "legacy.module.py\n")
    write_test_file(tmp_path, "extensions/commerce/replacement/module/__init__.py", "")
    (tmp_path / "extensions/commerce/linked").symlink_to(
        tmp_path / "hidden", target_is_directory=True
    )
    request = removal_request(
        baseline_revision="a" * 40,
        corpus_paths=["extensions/commerce"],
        forbidden=[
            {
                "kind": "module_path",
                "value": "legacy.module.py",
                "replacement_selector": "module:replacement.module",
            }
        ],
    )

    result = removal_proof.prove_removal(tmp_path, request)

    assert result.outcome == "incomplete_corpus"
    assert result.excluded_count >= 1
    assert not any(item.dimension in {"graph", "residual"} for item in result.findings)


@pytest.mark.parametrize("contents", ["def broken(:\n", "clean = True\n"])
def test_removal_corpus_parse_and_read_failures_block_static_absence(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    contents: str,
) -> None:
    monkeypatch.setattr(removal_proof, "worktree_fingerprint", stable_worktree_fingerprint)
    write_test_file(tmp_path, "extensions/commerce/source.py", contents)
    write_test_file(tmp_path, "extensions/commerce/replacement/module/__init__.py", "")
    if contents == "clean = True\n":
        original_open = removal_proof.os.open

        def unreadable(
            path: str | bytes | os.PathLike[str] | os.PathLike[bytes],
            flags: int,
            mode: int = 0o777,
            *,
            dir_fd: int | None = None,
        ) -> int:
            path_value = os.fspath(path)
            if (
                path_value.endswith(b"source.py")
                if isinstance(path_value, bytes)
                else path_value.endswith("source.py")
            ):
                raise PermissionError("unreadable source")
            if dir_fd is None:
                return original_open(path, flags, mode)
            return original_open(path, flags, mode, dir_fd=dir_fd)

        monkeypatch.setattr(removal_proof.os, "open", unreadable)
    request = removal_request(
        baseline_revision="a" * 40,
        corpus_paths=["extensions/commerce"],
        forbidden=[
            {
                "kind": "module_path",
                "value": "legacy.module.py",
                "replacement_selector": "module:replacement.module",
            }
        ],
    )

    result = removal_proof.prove_removal(tmp_path, request)

    assert result.outcome == "incomplete_corpus"
    assert result.parse_failed_count >= 1


@pytest.mark.parametrize(
    ("residual_name", "expected_finding"),
    [
        pytest.param("00-residual.txt", True, id="residual-before-overflow"),
        pytest.param("10-residual.txt", False, id="residual-after-overflow"),
    ],
)
def test_removal_corpus_overflow_never_proves_residual_absence(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    residual_name: str,
    expected_finding: bool,
) -> None:
    monkeypatch.setattr(removal_proof, "worktree_fingerprint", stable_worktree_fingerprint)
    monkeypatch.setattr(removal_proof, "_MAX_CORPUS_FILES", 1)
    clean_name = "10-clean.txt" if residual_name == "00-residual.txt" else "00-clean.txt"
    write_test_file(tmp_path, f"extensions/commerce/{clean_name}", "clean\n")
    write_test_file(tmp_path, f"extensions/commerce/{residual_name}", "legacy.module.py\n")
    request = removal_request(
        baseline_revision="a" * 40,
        corpus_paths=["extensions/commerce"],
        forbidden=[
            {
                "kind": "module_path",
                "value": "legacy.module.py",
                "replacement_selector": "module:replacement.module",
            }
        ],
    )

    result = removal_proof.prove_removal(tmp_path, request)

    assert result.outcome == "incomplete_corpus"
    assert any(item.dimension == "residual" for item in result.findings) is expected_finding


def test_removal_finding_collection_is_bounded_before_serialization(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(removal_proof, "worktree_fingerprint", stable_worktree_fingerprint)
    for index in range(160):
        write_test_file(
            tmp_path,
            f"extensions/commerce/src/consumer_{index}.py",
            "import legacy.module\n",
        )
    write_test_file(tmp_path, "extensions/commerce/src/replacement/module/__init__.py", "")
    request = removal_request(
        baseline_revision="a" * 40,
        corpus_paths=["extensions/commerce"],
        forbidden=[
            {
                "kind": "module_path",
                "value": "legacy.module.py",
                "replacement_selector": "module:replacement.module",
            }
        ],
    )
    result = removal_proof.prove_removal(tmp_path, request)
    assert result.outcome == "truncated"
    assert result.truncated is True
    assert len(result.model_dump_json().encode()) < 512 * 1024
