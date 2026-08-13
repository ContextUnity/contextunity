"""Mutation regressions for removal-proof review findings."""

from __future__ import annotations

import os
from collections.abc import Iterator
from pathlib import Path

import pytest

from contextunity.forge.workspace import removal_proof
from contextunity.forge.workspace.contracts import (
    RemovalForbidden,
    RemovalProofRequest,
)


@pytest.mark.parametrize(
    ("name", "contents"),
    [
        ("settings.yaml", '"legacy\\u002ekey": true\n'),
        ("settings.toml", '["legacy\\u002ekey"]\nenabled = true\n'),
    ],
)
def test_config_declarations_use_parsed_canonical_keys(
    tmp_path: Path,
    name: str,
    contents: str,
) -> None:
    """Kill the raw-text matcher mutation for escaped YAML and TOML keys."""
    source = tmp_path / "corpus" / name
    source.parent.mkdir()
    source.write_text(contents, encoding="utf-8")
    forbidden = RemovalForbidden(
        kind="config",
        value="legacy.key",
        replacement_selector="config:replacement.key",
    )

    scan_files = getattr(removal_proof, "_scan_files")
    config_candidates = getattr(removal_proof, "_config_candidates")
    baseline_candidates = getattr(removal_proof, "_baseline_declaration_candidates")
    inventory = scan_files(tmp_path, [source.parent])
    current = config_candidates(tmp_path, inventory, forbidden.value)
    baseline, parse_failed = baseline_candidates({f"corpus/{name}": contents.encode()}, forbidden)

    assert "legacy.key" not in contents
    assert current == {f"corpus/{name}"}
    assert baseline == {f"corpus/{name}"}
    assert not parse_failed


def test_admitted_regular_file_rejects_external_symlink_aba(tmp_path: Path) -> None:
    """Kill the post-inventory replacement of a regular corpus file by a symlink."""
    source = tmp_path / "corpus" / "settings.txt"
    source.parent.mkdir()
    source.write_text("legacy_key\n", encoding="utf-8")
    outside = tmp_path / "outside.txt"
    outside.write_text("clean_key!\n", encoding="utf-8")
    scan_files = getattr(removal_proof, "_scan_files")
    read_admitted = getattr(removal_proof, "_read_admitted")
    inventory = scan_files(tmp_path, [source.parent])

    source.unlink()
    source.symlink_to(outside)

    assert read_admitted(inventory, source) is None
    assert inventory.parse_failed == 1


def test_proof_rejects_declared_directory_swapped_to_external_symlink(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Kill traversal that follows a corpus directory replaced after containment."""
    corpus = tmp_path / "corpus"
    corpus.mkdir()
    (corpus / "inside.py").write_text("replacement = 1\n", encoding="utf-8")
    external = tmp_path / "external"
    external.mkdir()
    (external / "outside.py").write_text("legacy\n", encoding="utf-8")
    request = RemovalProofRequest(
        baseline_revision="0" * 40,
        corpus_paths=["corpus"],
        forbidden=[
            RemovalForbidden(
                kind="entrypoint",
                value="legacy",
                replacement_selector="entrypoint:replacement",
            )
        ],
    )
    real_scandir = removal_proof.os.scandir
    swapped = False

    def swap_before_scan(path: int) -> Iterator[os.DirEntry[str]]:
        nonlocal swapped
        if not swapped:
            swapped = True
            corpus.rename(tmp_path / "original-corpus")
            corpus.symlink_to(external, target_is_directory=True)
        return real_scandir(path)

    def stable_fingerprint(_root: Path) -> str:
        return "a" * 64

    def baseline_files(_root: Path, _request: RemovalProofRequest) -> dict[str, bytes]:
        return {"corpus/setup.cfg": b"[options.entry_points]\n"}

    monkeypatch.setattr(removal_proof, "worktree_fingerprint", stable_fingerprint)
    monkeypatch.setattr(
        removal_proof,
        "_baseline_files",
        baseline_files,
    )
    monkeypatch.setattr(removal_proof.os, "scandir", swap_before_scan)

    response = removal_proof.prove_removal(tmp_path, request)

    assert response.outcome == "incomplete_corpus"
    assert response.parse_failed_count > 0
    assert all(finding.path != "corpus/outside.py" for finding in response.findings)


@pytest.mark.parametrize("malformed_side", ["current", "baseline"])
def test_proof_reports_setup_cfg_interpolation_as_incomplete_corpus(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    malformed_side: str,
) -> None:
    """Kill untyped ConfigParser interpolation failures in both declaration snapshots."""
    corpus = tmp_path / "corpus"
    corpus.mkdir()
    valid = b"[options.entry_points]\nconsole_scripts =\n    legacy = original:main\n"
    malformed = b"[options.entry_points]\nconsole_scripts =\n    legacy = %(missing)s\n"
    (corpus / "setup.cfg").write_bytes(malformed if malformed_side == "current" else valid)
    request = RemovalProofRequest(
        baseline_revision="0" * 40,
        corpus_paths=["corpus"],
        forbidden=[
            RemovalForbidden(
                kind="entrypoint",
                value="legacy",
                replacement_selector="entrypoint:replacement",
            )
        ],
    )
    baseline = malformed if malformed_side == "baseline" else valid

    def stable_fingerprint(_root: Path) -> str:
        return "a" * 64

    def baseline_files(_root: Path, _request: RemovalProofRequest) -> dict[str, bytes]:
        return {"corpus/setup.cfg": baseline}

    monkeypatch.setattr(removal_proof, "worktree_fingerprint", stable_fingerprint)
    monkeypatch.setattr(
        removal_proof,
        "_baseline_files",
        baseline_files,
    )

    response = removal_proof.prove_removal(tmp_path, request)

    assert response.outcome == "incomplete_corpus"
    assert response.parse_failed_count > 0
    if malformed_side == "baseline":
        assert any(finding.kind == "baseline_parse_failed" for finding in response.findings)
