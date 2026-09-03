"""Public removal-proof regressions for bounded Git corpora."""

from __future__ import annotations

import os
from collections.abc import Iterator
from pathlib import Path

import pytest
from support.canonical_git import CanonicalGit

from contextunity.forge.config import ForgeConfig
from contextunity.forge.workspace import removal_proof, service
from contextunity.forge.workspace.contracts import RemovalProofResponse
from contextunity.forge.workspace.service import (
    RemovalConfigInput,
    RemovalEntrypointInput,
)


def _prepare_proof_workspace(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> tuple[Path, CanonicalGit]:
    root = tmp_path / "workspace"
    root.mkdir()
    monkeypatch.setattr(
        service,
        "get_config",
        lambda: ForgeConfig(
            monorepo_root=str(root),
            workspace_root=str(root.parent),
            local_evidence_cache_root=str(tmp_path / "cache"),
            mcp_runtime_dir=str(tmp_path / "runtime"),
        ),
    )
    return root, CanonicalGit.bind(root, monkeypatch)


@pytest.mark.parametrize(
    ("name", "baseline", "current"),
    [
        (
            "settings.yaml",
            '"legacy\\u002ekey": true\n',
            '"replacement\\u002ekey": true\n',
        ),
        (
            "settings.toml",
            '["legacy\\u002ekey"]\nenabled = true\n',
            '["replacement\\u002ekey"]\nenabled = true\n',
        ),
    ],
    ids=["yaml", "toml"],
)
def test_config_declarations_use_parsed_canonical_keys(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    name: str,
    baseline: str,
    current: str,
) -> None:
    """The public proof parses escaped configuration keys in both snapshots."""
    root, git = _prepare_proof_workspace(tmp_path, monkeypatch)
    source = root / "corpus" / name
    source.parent.mkdir()
    source.write_text(baseline, encoding="utf-8")
    git.setup("init")
    git.setup("add", "corpus")
    git.setup("commit", "-m", "baseline")
    source.write_text(current, encoding="utf-8")

    response = service.code_map_prove_removal(
        baseline_revision=git.head,
        corpus_paths=["corpus"],
        forbidden=[
            RemovalConfigInput(
                kind="config",
                value="legacy.key",
                replacement="replacement.key",
            )
        ],
    )

    assert isinstance(response, RemovalProofResponse)
    assert response.outcome == "static_absence_proven"
    assert response.parse_failed_count == 0


def test_admitted_regular_file_rejects_external_symlink_aba(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The public proof fails closed when an admitted file becomes an external symlink."""
    root, git = _prepare_proof_workspace(tmp_path, monkeypatch)
    corpus = root / "corpus"
    corpus.mkdir()
    source = corpus / "settings.txt"
    source.write_text("legacy\n", encoding="utf-8")
    git.setup("init")
    git.setup("add", "corpus")
    git.setup("commit", "-m", "baseline")
    source.write_text("replacement\n", encoding="utf-8")
    outside = tmp_path / "outside.txt"
    outside.write_text("clean\n", encoding="utf-8")
    real_scandir = removal_proof.os.scandir
    swapped = False

    def swap_before_scan(path: int) -> Iterator[os.DirEntry[str]]:
        nonlocal swapped
        if not swapped:
            swapped = True
            source.unlink()
            source.symlink_to(outside)
        return real_scandir(path)

    monkeypatch.setattr(removal_proof.os, "scandir", swap_before_scan)

    response = service.code_map_prove_removal(
        baseline_revision=git.head,
        corpus_paths=["corpus"],
        forbidden=[
            RemovalEntrypointInput(
                kind="entrypoint",
                value="legacy",
                replacement="replacement",
            )
        ],
    )

    assert isinstance(response, RemovalProofResponse)
    assert response.outcome == "incomplete_corpus"
    assert response.parse_failed_count > 0


def test_proof_rejects_declared_directory_swapped_to_external_symlink(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The public proof does not traverse a declared corpus replaced by an external link."""
    root, git = _prepare_proof_workspace(tmp_path, monkeypatch)
    corpus = root / "corpus"
    corpus.mkdir()
    (corpus / "inside.py").write_text("replacement = 1\n", encoding="utf-8")
    git.setup("init")
    git.setup("add", "corpus")
    git.setup("commit", "-m", "baseline")
    external = tmp_path / "external"
    external.mkdir()
    (external / "outside.py").write_text("legacy\n", encoding="utf-8")
    real_scandir = removal_proof.os.scandir
    swapped = False

    def swap_before_scan(path: int) -> Iterator[os.DirEntry[str]]:
        nonlocal swapped
        if not swapped:
            swapped = True
            corpus.rename(root / "original-corpus")
            corpus.symlink_to(external, target_is_directory=True)
        return real_scandir(path)

    monkeypatch.setattr(removal_proof.os, "scandir", swap_before_scan)

    response = service.code_map_prove_removal(
        baseline_revision=git.head,
        corpus_paths=["corpus"],
        forbidden=[
            RemovalEntrypointInput(
                kind="entrypoint",
                value="legacy",
                replacement="replacement",
            )
        ],
    )

    assert isinstance(response, RemovalProofResponse)
    assert response.outcome == "incomplete_corpus"
    assert response.parse_failed_count > 0
    assert all(finding.path != "corpus/outside.py" for finding in response.findings)


@pytest.mark.parametrize("malformed_side", ["current", "baseline"])
def test_proof_reports_setup_cfg_interpolation_as_incomplete_corpus(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    malformed_side: str,
) -> None:
    """The public proof reports ConfigParser interpolation failures from either snapshot."""
    root, git = _prepare_proof_workspace(tmp_path, monkeypatch)
    corpus = root / "corpus"
    corpus.mkdir()
    valid = "[options.entry_points]\nconsole_scripts =\n    legacy = original:main\n"
    malformed = "[options.entry_points]\nconsole_scripts =\n    legacy = %(missing)s\n"
    source = corpus / "setup.cfg"
    source.write_text(malformed if malformed_side == "baseline" else valid, encoding="utf-8")
    git.setup("init")
    git.setup("add", "corpus")
    git.setup("commit", "-m", "baseline")
    source.write_text(malformed if malformed_side == "current" else valid, encoding="utf-8")

    response = service.code_map_prove_removal(
        baseline_revision=git.head,
        corpus_paths=["corpus"],
        forbidden=[
            RemovalEntrypointInput(
                kind="entrypoint",
                value="legacy",
                replacement="replacement",
            )
        ],
    )

    assert isinstance(response, RemovalProofResponse)
    assert response.outcome == "incomplete_corpus"
    assert response.parse_failed_count > 0
    if malformed_side == "baseline":
        assert any(finding.kind == "baseline_parse_failed" for finding in response.findings)
