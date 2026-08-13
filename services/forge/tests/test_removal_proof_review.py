"""Mutation regressions for removal-proof review findings."""

from __future__ import annotations

import json
import os
import stat
from collections.abc import Iterator
from pathlib import Path
from types import SimpleNamespace
from typing import cast

import pytest

from contextunity.forge.workspace import (
    removal_acceptance_cli,
    removal_proof,
    removal_proof_cli,
)
from contextunity.forge.workspace.contracts import (
    RemovalForbidden,
    RemovalProofRequest,
    RemovalProofResponse,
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


def test_cli_rejects_acceptance_artifact_parent_symlink(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Kill publication that follows a checkout-local parent symlink externally."""
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    artifacts = workspace / ".acdd" / "artifacts"
    artifacts.parent.mkdir()
    external = tmp_path / "external"
    external.mkdir()
    artifacts.symlink_to(external, target_is_directory=True)
    monkeypatch.chdir(workspace)
    expected_argv = removal_proof_cli.STATIC_PRODUCER_ARGV

    def manifest() -> object:
        return object()

    def prove(_root: Path, _request: object) -> SimpleNamespace:
        def model_dump(**_kwargs: object) -> dict[str, str]:
            return {"outcome": "static_absence_proven"}

        return SimpleNamespace(model_dump=model_dump)

    monkeypatch.setattr(
        removal_proof_cli,
        "pinned_manifest",
        manifest,
    )
    monkeypatch.setattr(removal_proof_cli, "prove_removal", prove)

    assert removal_proof_cli.main(expected_argv[5:]) == 1
    assert not (external / "cu488.static-removal.json").exists()


def test_cli_rejects_replaced_temporary_artifact_and_preserves_prior_bytes(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Kill publication that trusts a replaced temporary directory entry."""
    workspace = tmp_path / "workspace"
    output = workspace / ".acdd" / "artifacts" / "cu488.static-removal.json"
    output.parent.mkdir(parents=True)
    prior = b'{"prior":true}\n'
    output.write_bytes(prior)
    monkeypatch.chdir(workspace)
    expected_argv = removal_proof_cli.STATIC_PRODUCER_ARGV
    real_replace = os.replace

    def manifest() -> object:
        return object()

    def prove(_root: Path, _request: object) -> SimpleNamespace:
        def model_dump(**_kwargs: object) -> dict[str, str]:
            return {"outcome": "static_absence_proven"}

        return SimpleNamespace(model_dump=model_dump)

    def replace(
        source: str,
        target: str,
        *,
        src_dir_fd: int | None = None,
        dst_dir_fd: int | None = None,
    ) -> None:
        if source.startswith(".cu488.static-removal.json.") and ".previous" not in source:
            source_directory = cast(int, src_dir_fd)
            os.unlink(source, dir_fd=source_directory)
            forged = os.open(
                source,
                os.O_WRONLY | os.O_CREAT | os.O_EXCL,
                0o600,
                dir_fd=source_directory,
            )
            try:
                os.write(forged, b'{"forged":true}\n')
            finally:
                os.close(forged)
        real_replace(source, target, src_dir_fd=src_dir_fd, dst_dir_fd=dst_dir_fd)

    monkeypatch.setattr(removal_proof_cli, "pinned_manifest", manifest)
    monkeypatch.setattr(removal_proof_cli, "prove_removal", prove)
    monkeypatch.setattr(os, "replace", replace)

    assert removal_proof_cli.main(expected_argv[5:]) == 1
    assert output.read_bytes() == prior


def test_cli_restores_prior_artifact_when_final_directory_sync_fails(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Kill failure handling that leaves an overwritten artifact after directory sync."""
    workspace = tmp_path / "workspace"
    output = workspace / ".acdd" / "artifacts" / "cu488.static-removal.json"
    output.parent.mkdir(parents=True)
    prior = b'{"prior":true}\n'
    output.write_bytes(prior)
    monkeypatch.chdir(workspace)
    expected_argv = removal_proof_cli.STATIC_PRODUCER_ARGV
    real_fsync = os.fsync
    failed = False

    def manifest() -> object:
        return object()

    def prove(_root: Path, _request: object) -> SimpleNamespace:
        def model_dump(**_kwargs: object) -> dict[str, str]:
            return {"outcome": "static_absence_proven"}

        return SimpleNamespace(model_dump=model_dump)

    def fsync(descriptor: int) -> None:
        nonlocal failed
        if not failed and stat.S_ISDIR(os.fstat(descriptor).st_mode):
            failed = True
            raise OSError("directory sync failed")
        real_fsync(descriptor)

    monkeypatch.setattr(removal_proof_cli, "pinned_manifest", manifest)
    monkeypatch.setattr(removal_proof_cli, "prove_removal", prove)
    monkeypatch.setattr(os, "fsync", fsync)

    assert removal_proof_cli.main(expected_argv[5:]) == 1
    assert failed
    assert output.read_bytes() == prior


def _acceptance_fixture(workspace: Path) -> tuple[Path, Path, Path]:
    artifacts = workspace / ".acdd" / "artifacts"
    artifacts.mkdir(parents=True)
    manifest_sha256 = removal_proof_cli.declaration_sha256()
    response = RemovalProofResponse(
        outcome="static_absence_proven",
        baseline_revision="b822abc632818a43412a29aedb4d0e1682d51b2a",
        worktree_fingerprint="b" * 64,
        corpus_fingerprint="c" * 64,
        dimensions=[
            {"name": name, "status": "passed", "finding_count": 0}
            for name in ("graph", "residual", "git", "replacement")
        ],
        findings=[],
        replacements=[],
        excluded_count=0,
        generated_count=0,
        parse_failed_count=0,
        truncated=False,
    ).model_dump(mode="json")
    response["schema"] = "contextunity.removal-proof/v1"
    static = artifacts / "cu488.static-removal.json"
    static.write_text(
        json.dumps(
            {
                "schema": "contextunity.removal-proof-artifact/v1",
                "producer_check_id": "build/v1.cu488-static-removal",
                "producer_argv_sha256": removal_proof_cli.argv_sha256(
                    removal_proof_cli.STATIC_PRODUCER_ARGV
                ),
                "manifest_sha256": manifest_sha256,
                "result": response,
            }
        ),
        encoding="utf-8",
    )
    conformance = artifacts / "cu488.conformance.jsonl"
    conformance.write_text(
        json.dumps(
            {
                "schema": "contextunity.test-receipt/v1",
                "producer_check_id": "build/v1.cu488-conformance",
                "producer_argv_sha256": removal_proof_cli.argv_sha256(
                    removal_acceptance_cli._CONFORMANCE_PRODUCER_ARGV
                ),
                "manifest_sha256": manifest_sha256,
                "worktree_fingerprint": "b" * 64,
                "corpus_fingerprint": "c" * 64,
                "exit_code": 0,
                "passed_test_ids": removal_acceptance_cli._CONFORMANCE_TEST_IDS,
                "recorded_at": "2026-08-12T00:00:00Z",
            }
        ),
        encoding="utf-8",
    )
    return static, conformance, artifacts / "cu488.removal-acceptance.jsonl"


def test_removal_acceptance_composes_same_fingerprint_pinned_receipts(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    _static, _conformance, output = _acceptance_fixture(workspace)
    monkeypatch.chdir(workspace)

    assert removal_acceptance_cli.main(removal_acceptance_cli._COMPOSER_ARGV[5:]) == 0

    receipt = json.loads(output.read_text(encoding="utf-8"))
    assert receipt["schema"] == "contextunity.removal-acceptance/v1"
    assert receipt["verdict"] == "proven_absent"
    assert receipt["worktree_fingerprint"] == "b" * 64
    assert receipt["corpus_fingerprint"] == "c" * 64
    assert receipt["passed_test_ids"] == removal_acceptance_cli._CONFORMANCE_TEST_IDS


@pytest.mark.parametrize("mutation", ["malformed", "fingerprint", "manifest", "argv"])
def test_removal_acceptance_fails_closed_and_preserves_prior_artifact(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    mutation: str,
) -> None:
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    static, conformance, output = _acceptance_fixture(workspace)
    prior = b'{"prior":true}\n'
    output.write_bytes(prior)
    if mutation == "malformed":
        static.write_text("{", encoding="utf-8")
    else:
        payload = json.loads(conformance.read_text(encoding="utf-8"))
        if mutation == "fingerprint":
            payload["corpus_fingerprint"] = "d" * 64
        elif mutation == "manifest":
            payload["manifest_sha256"] = "sha256:" + "e" * 64
        else:
            payload["producer_argv_sha256"] = "sha256:" + "f" * 64
        conformance.write_text(json.dumps(payload), encoding="utf-8")
    monkeypatch.chdir(workspace)

    assert removal_acceptance_cli.main(removal_acceptance_cli._COMPOSER_ARGV[5:]) == 1
    assert output.read_bytes() == prior


def test_removal_acceptance_rejects_invocation_argv_substitution(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    _acceptance_fixture(workspace)
    monkeypatch.chdir(workspace)
    raw = list(removal_acceptance_cli._COMPOSER_ARGV[5:])
    raw[-1] = ".acdd/artifacts/substituted.jsonl"

    assert removal_acceptance_cli.main(raw) == 1
    assert not (workspace / raw[-1]).exists()


def test_conformance_receipt_uses_direct_pinned_argv_and_fences_generation(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    _static, _conformance, output = _acceptance_fixture(workspace)
    calls: list[tuple[list[str], bool]] = []

    def run(argv: list[str], **kwargs: object) -> SimpleNamespace:
        calls.append((argv, cast(bool, kwargs["shell"])))
        return SimpleNamespace(returncode=0)

    monkeypatch.chdir(workspace)
    monkeypatch.setattr(
        removal_acceptance_cli,
        "_generation",
        lambda _root: (
            "b" * 64,
            "c" * 64,
            removal_proof_cli.declaration_sha256(),
        ),
    )
    monkeypatch.setattr(removal_acceptance_cli.subprocess, "run", run)

    assert removal_acceptance_cli.main(removal_acceptance_cli._CONFORMANCE_PRODUCER_ARGV[5:]) == 0
    receipt = json.loads(output.with_name("cu488.conformance.jsonl").read_text(encoding="utf-8"))
    assert calls == [(removal_acceptance_cli._CONFORMANCE_TEST_ARGV, False)]
    assert receipt["exit_code"] == 0
    assert receipt["passed_test_ids"] == removal_acceptance_cli._CONFORMANCE_TEST_IDS
