"""Runtime and source fingerprinting for CP-4 HMAC comparability."""

from __future__ import annotations

import hashlib
import importlib.metadata
import json
import os
import platform
import sqlite3
import subprocess
from collections.abc import Iterable, Mapping
from pathlib import Path

from contextunity.core.types import JsonDict, JsonValue

from scripts.phase4_validation_baseline import ROOT

CORE_SOURCE = Path("packages/core/src/contextunity/core")
JsonObject = JsonDict


def run_command(*argv: str) -> str:
    """Run a CP-4 source command in the canonical repository root."""
    completed = subprocess.run(argv, cwd=ROOT, check=True, capture_output=True, text=True)
    return completed.stdout.rstrip()


def hash_named_blobs(blobs: Iterable[tuple[str, bytes]]) -> str:
    """Hash a filename-qualified blob set without concatenation ambiguity."""
    digest = hashlib.sha256()
    for name, content in sorted(blobs):
        encoded_name = name.encode("utf-8")
        digest.update(len(encoded_name).to_bytes(8, "big"))
        digest.update(encoded_name)
        digest.update(len(content).to_bytes(8, "big"))
        digest.update(content)
    return digest.hexdigest()


def working_tree_hash(relative_root: Path = CORE_SOURCE) -> str:
    """Fingerprint current Core Python bytes below the bounded source root."""
    root = ROOT / relative_root
    return hash_named_blobs(
        (path.relative_to(ROOT).as_posix(), path.read_bytes()) for path in root.rglob("*.py") if path.is_file()
    )


def commit_tree_hash(commit: str, relative_root: Path = CORE_SOURCE) -> str:
    """Fingerprint the bounded Core source as recorded at one Git commit."""
    listing = run_command("git", "ls-tree", "-r", "--name-only", commit, "--", relative_root.as_posix())
    paths = [line for line in listing.splitlines() if line.endswith(".py")]
    if not paths:
        raise ValueError(f"no Core Python sources found at baseline commit {commit}")
    return hash_named_blobs(
        (path, subprocess.run(["git", "show", f"{commit}:{path}"], cwd=ROOT, check=True, capture_output=True).stdout)
        for path in paths
    )


def dependency_fingerprint() -> str:
    """Fingerprint installed distribution names and versions."""
    versions = sorted(
        (distribution.metadata["Name"], distribution.version)
        for distribution in importlib.metadata.distributions()
        if distribution.metadata["Name"]
    )
    return hashlib.sha256(json.dumps(versions, separators=(",", ":")).encode()).hexdigest()


def environment_dimensions() -> JsonObject:
    """Return the explicit runtime dimensions used for comparability."""
    return {
        "os": platform.platform(),
        "kernel": platform.release(),
        "machine": platform.machine(),
        "cpu_model": platform.processor(),
        "logical_cpu_count": os.cpu_count(),
        "memory_bytes": os.sysconf("SC_PAGE_SIZE") * os.sysconf("SC_PHYS_PAGES"),
        "sqlite": sqlite3.sqlite_version,
    }


def stable_hash(value: JsonValue) -> str:
    """Hash a JSON value using deterministic object serialization."""
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def compare_hmac(
    *,
    baseline_p95_ms: float,
    current_p95_ms: float,
    baseline_fingerprint: Mapping[str, str],
    current_fingerprint: Mapping[str, str],
) -> JsonObject:
    """Compare HMAC timings only when every identity dimension matches."""
    dimensions = sorted(set(baseline_fingerprint) | set(current_fingerprint))
    mismatched = [
        dimension
        for dimension in dimensions
        if baseline_fingerprint.get(dimension) != current_fingerprint.get(dimension)
    ]
    mismatch_values: list[JsonValue] = [dimension for dimension in mismatched]
    if mismatched:
        return {"status": "non-comparable", "mismatched_dimensions": mismatch_values}
    relative_change = round(((current_p95_ms / baseline_p95_ms) - 1.0) * 100.0, 6)
    return {
        "status": "pass" if relative_change <= 15.0 else "fail",
        "relative_change_percent": relative_change,
        "threshold_percent": 15.0,
        "mismatched_dimensions": list[JsonValue](),
    }
