"""Canonical CP-4 pre-change baseline identity and JSON validation."""

from __future__ import annotations

import hashlib
from pathlib import Path

from contextunity.core.narrowing import as_json_dict, as_str
from contextunity.core.parsing import json_loads
from contextunity.core.types import JsonDict

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_ARCHIVED = ROOT / "docs/audit/phase4-prechange-baseline.json"
FROZEN_ARTIFACT_SHA256 = "101372a414a747bd3ee75fb4ccd748de245d121decf47adfb127c868b90bc16b"
FROZEN_HARNESS_SHA256 = "7b0571b946e6fbad4d46b1c9e3c21f82eb0a47e9a9895178287fe1c8d4524d52"

JsonObject = JsonDict


def sha256_file(path: Path) -> str:
    """Return the digest of exactly the supplied file bytes."""
    return hashlib.sha256(path.read_bytes()).hexdigest()


def load_json(path: Path) -> JsonObject:
    """Read a non-empty JSON object from a trusted local file."""
    payload = as_json_dict(json_loads(path.read_text(encoding="utf-8")))
    if not payload:
        raise ValueError(f"{path} must contain a non-empty JSON object")
    return payload


def validate_archived_baseline(path: Path = DEFAULT_ARCHIVED) -> JsonObject:
    """Accept only the immutable canonical artifact with its frozen identity."""
    if path.resolve() != DEFAULT_ARCHIVED.resolve():
        raise ValueError("archived baseline must use the canonical path")
    artifact_sha256 = sha256_file(path)
    if artifact_sha256 != FROZEN_ARTIFACT_SHA256:
        raise ValueError("frozen baseline artifact SHA-256 does not match the CP-4 identity")
    payload = load_json(path)
    if payload.get("schema") != "contextunity.phase4-prechange-baseline.v1":
        raise ValueError("unsupported archived baseline schema")
    source = as_json_dict(payload.get("source"))
    if not source:
        raise ValueError("archived baseline source metadata is missing")
    harness_sha256 = as_str(source.get("harness_sha256"))
    if harness_sha256 != FROZEN_HARNESS_SHA256:
        raise ValueError("archived baseline harness SHA-256 is not the frozen dirty harness")
    if source.get("product_runtime_dirty_paths") != []:
        raise ValueError("archived Core source cannot be reconstructed from its commit")
    return {
        "artifact_sha256": artifact_sha256,
        "commit": as_str(source.get("commit")),
        "harness_sha256": harness_sha256,
        "legacy_trace_comparison": "non-comparable",
        "legacy_dlq_comparison": "non-comparable",
    }
