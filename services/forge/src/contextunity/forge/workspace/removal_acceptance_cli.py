"""Pinned CU-488 conformance receipt and strict removal-acceptance composer."""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Literal, cast

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from contextunity.forge.workspace.contracts import RemovalProofResponse
from contextunity.forge.workspace.exceptions import LocalEvidenceError
from contextunity.forge.workspace.removal_proof import removal_generation_fingerprints
from contextunity.forge.workspace.removal_proof_cli import (
    STATIC_PRODUCER_ARGV,
    argv_sha256,
    atomic_json,
    checkout_output_path,
    declaration_sha256,
    file_sha256,
    pinned_manifest,
)

_CONFORMANCE_TEST_IDS = [
    "extensions/commerce/tests/test_django_imports.py",
    "services/forge/tests/test_code_map_logical_relations.py",
]
_CONFORMANCE_TEST_ARGV = [
    "uv",
    "run",
    "--all-packages",
    "pytest",
    *_CONFORMANCE_TEST_IDS,
    "-q",
    "--tb=line",
]
_CONFORMANCE_PRODUCER_ARGV = [
    "uv",
    "run",
    "python",
    "-m",
    "contextunity.forge.workspace.removal_acceptance_cli",
    "conformance",
    "--workspace-root",
    ".",
    "--output",
    ".acdd/artifacts/cu488.conformance.jsonl",
]
_COMPOSER_ARGV = [
    "uv",
    "run",
    "python",
    "-m",
    "contextunity.forge.workspace.removal_acceptance_cli",
    "compose",
    "--workspace-root",
    ".",
    "--static-result",
    ".acdd/artifacts/cu488.static-removal.json",
    "--conformance-receipt",
    ".acdd/artifacts/cu488.conformance.jsonl",
    "--output",
    ".acdd/artifacts/cu488.removal-acceptance.jsonl",
]


class RemovalAcceptanceError(RuntimeError):
    """A pinned producer input or acceptance invariant is invalid."""


class _StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class _StaticArtifact(_StrictModel):
    schema_name: Literal["contextunity.removal-proof-artifact/v1"] = Field(alias="schema")
    producer_check_id: Literal["build/v1.cu488-static-removal"]
    producer_argv_sha256: str = Field(pattern=r"^sha256:[0-9a-f]{64}$")
    manifest_sha256: str = Field(pattern=r"^sha256:[0-9a-f]{64}$")
    result: dict[str, Any]


class _ConformanceReceipt(_StrictModel):
    schema_name: Literal["contextunity.test-receipt/v1"] = Field(alias="schema")
    producer_check_id: Literal["build/v1.cu488-conformance"]
    producer_argv_sha256: str = Field(pattern=r"^sha256:[0-9a-f]{64}$")
    manifest_sha256: str = Field(pattern=r"^sha256:[0-9a-f]{64}$")
    worktree_fingerprint: str = Field(pattern=r"^[0-9a-f]{64}$")
    corpus_fingerprint: str = Field(pattern=r"^[0-9a-f]{64}$")
    exit_code: Literal[0]
    passed_test_ids: list[str] = Field(min_length=1)
    recorded_at: datetime


def _reject_duplicate_keys(pairs: list[tuple[str, object]]) -> dict[str, object]:
    result: dict[str, object] = {}
    for key, value in pairs:
        if key in result:
            raise RemovalAcceptanceError("receipt contains duplicate JSON keys")
        result[key] = value
    return result


def _load_stable_json(path: Path) -> tuple[dict[str, object], str]:
    before = file_sha256(path)
    try:
        payload = cast(
            object,
            json.loads(
                path.read_text(encoding="utf-8"),
                object_pairs_hook=_reject_duplicate_keys,
            ),
        )
    except (OSError, UnicodeError, json.JSONDecodeError) as error:
        raise RemovalAcceptanceError("receipt is unreadable or malformed") from error
    if not isinstance(payload, dict) or file_sha256(path) != before:
        raise RemovalAcceptanceError("receipt changed while being validated")
    return cast(dict[str, object], payload), before


def _generation(root: Path) -> tuple[str, str, str]:
    manifest_sha256 = declaration_sha256()
    request = pinned_manifest()
    worktree, corpus_fingerprint = removal_generation_fingerprints(root, request)
    return worktree, corpus_fingerprint, manifest_sha256


def _conformance(args: argparse.Namespace, invoked: list[str]) -> None:
    if invoked != _CONFORMANCE_PRODUCER_ARGV:
        raise RemovalAcceptanceError("invoked argv differs from pinned conformance argv")
    root = args.workspace_root.resolve(strict=True)
    checkout_output_path(root, args.output)
    before = _generation(root)
    result = subprocess.run(
        _CONFORMANCE_TEST_ARGV,
        cwd=root,
        check=False,
        shell=False,
        timeout=900,
    )
    after = _generation(root)
    if result.returncode != 0:
        raise RemovalAcceptanceError("conformance tests failed")
    if before != after:
        raise RemovalAcceptanceError("conformance generation changed during tests")
    worktree, corpus, manifest_sha256 = before
    atomic_json(
        root,
        args.output,
        {
            "schema": "contextunity.test-receipt/v1",
            "producer_check_id": "build/v1.cu488-conformance",
            "producer_argv_sha256": argv_sha256(_CONFORMANCE_PRODUCER_ARGV),
            "manifest_sha256": manifest_sha256,
            "worktree_fingerprint": worktree,
            "corpus_fingerprint": corpus,
            "exit_code": 0,
            "passed_test_ids": _CONFORMANCE_TEST_IDS,
            "recorded_at": datetime.now(UTC).isoformat(),
        },
    )


def _compose(args: argparse.Namespace, invoked: list[str]) -> None:
    if invoked != _COMPOSER_ARGV:
        raise RemovalAcceptanceError("invoked argv differs from pinned composer argv")
    root = args.workspace_root.resolve(strict=True)
    checkout_output_path(root, args.output)
    static_payload, static_sha256 = _load_stable_json(args.static_result)
    conformance_payload, conformance_sha256 = _load_stable_json(args.conformance_receipt)
    try:
        static = _StaticArtifact.model_validate(static_payload)
        conformance = _ConformanceReceipt.model_validate(conformance_payload)
        proof_payload = dict(static.result)
        if proof_payload.pop("schema", None) != "contextunity.removal-proof/v1":
            raise RemovalAcceptanceError("static result schema is invalid")
        proof = RemovalProofResponse.model_validate(proof_payload)
    except ValidationError as error:
        raise RemovalAcceptanceError("producer receipt is malformed or weakened") from error
    manifest_sha256 = declaration_sha256()
    if static.producer_argv_sha256 != argv_sha256(STATIC_PRODUCER_ARGV):
        raise RemovalAcceptanceError("static producer argv digest is not pinned")
    if conformance.producer_argv_sha256 != argv_sha256(_CONFORMANCE_PRODUCER_ARGV):
        raise RemovalAcceptanceError("conformance producer argv digest is not pinned")
    if static.manifest_sha256 != manifest_sha256 or conformance.manifest_sha256 != manifest_sha256:
        raise RemovalAcceptanceError("producer manifest digest does not match pinned manifest")
    if proof.outcome != "static_absence_proven":
        raise RemovalAcceptanceError("static removal proof is not clean")
    if conformance.passed_test_ids != _CONFORMANCE_TEST_IDS:
        raise RemovalAcceptanceError("conformance test IDs are not pinned")
    if (
        proof.worktree_fingerprint != conformance.worktree_fingerprint
        or proof.corpus_fingerprint != conformance.corpus_fingerprint
    ):
        raise RemovalAcceptanceError("producer fingerprints do not match")
    atomic_json(
        root,
        args.output,
        {
            "schema": "contextunity.removal-acceptance/v1",
            "producer_check_id": "build/v1.removal-acceptance",
            "composer_argv_sha256": argv_sha256(_COMPOSER_ARGV),
            "static_input_sha256": static_sha256,
            "conformance_input_sha256": conformance_sha256,
            "static_producer_argv_sha256": static.producer_argv_sha256,
            "conformance_producer_argv_sha256": conformance.producer_argv_sha256,
            "manifest_sha256": manifest_sha256,
            "worktree_fingerprint": proof.worktree_fingerprint,
            "corpus_fingerprint": proof.corpus_fingerprint,
            "passed_test_ids": conformance.passed_test_ids,
            "verdict": "proven_absent",
            "recorded_at": datetime.now(UTC).isoformat(),
        },
    )


def main(cli_argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="CU-488 removal acceptance")
    subparsers = parser.add_subparsers(dest="command", required=True)
    conformance = subparsers.add_parser("conformance")
    conformance.add_argument("--workspace-root", required=True, type=Path)
    conformance.add_argument("--output", required=True, type=Path)
    compose = subparsers.add_parser("compose")
    compose.add_argument("--workspace-root", required=True, type=Path)
    compose.add_argument("--static-result", required=True, type=Path)
    compose.add_argument("--conformance-receipt", required=True, type=Path)
    compose.add_argument("--output", required=True, type=Path)
    raw = list(cli_argv) if cli_argv is not None else sys.argv[1:]
    args = parser.parse_args(raw)
    invoked = ["uv", "run", "python", "-m", __spec__.name if __spec__ else __name__, *raw]
    try:
        if args.command == "conformance":
            _conformance(args, invoked)
        else:
            _compose(args, invoked)
        return 0
    except (
        OSError,
        LocalEvidenceError,
        subprocess.SubprocessError,
        RemovalAcceptanceError,
    ) as error:
        print(f"removal_acceptance_cli: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
