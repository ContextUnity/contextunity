"""Canonical immutable dependency receipts for curated Engrams."""

from __future__ import annotations

import hashlib
import json

from contextunity.core.cell_source import CellSourceVisibility
from contextunity.core.engram_cache import EngramRedactionStatus, EngramSourceType
from contextunity.core.engrams import (
    EngramDependencyReceipt,
    EngramEvidenceOwnerReceipt,
    EngramEvidenceRef,
    EngramProvenanceReceipt,
    engram_evidence_identity,
    requires_engram_owner_receipt,
)
from contextunity.core.search_cells import CellVisibility, SearchScope


def provenance_from_dependencies(
    dependencies: tuple[EngramDependencyReceipt, ...],
    evidence_refs: tuple[EngramEvidenceRef, ...] = (),
    owner_receipts: tuple[EngramEvidenceOwnerReceipt, ...] = (),
) -> EngramProvenanceReceipt:
    """Return the sole canonical receipt and derived read policy for dependencies."""
    canonical = tuple(
        sorted(
            {receipt.cell_id: receipt for receipt in dependencies}.values(),
            key=lambda item: str(item.cell_id),
        )
    )
    if len(canonical) != len(dependencies):
        raise ValueError("Engram dependencies must not contain conflicting duplicate Cells")
    dependency_encoded = json.dumps(
        [receipt.model_dump(mode="json") for receipt in canonical],
        sort_keys=True,
        separators=(",", ":"),
    ).encode()
    dependency_hash = hashlib.sha256(dependency_encoded).hexdigest()
    canonical_refs = _canonical_refs(evidence_refs)
    canonical_owner_receipts = _canonical_owner_receipts(owner_receipts)
    _require_exact_owner_receipts(evidence_refs, canonical_owner_receipts)
    source_visibility: CellSourceVisibility = (
        "user"
        if any(item.source_visibility == "user" for item in canonical)
        or any(item.source_visibility == "user" for item in canonical_owner_receipts)
        else "tenant"
    )
    if any(item.redaction_status != "not_redacted" for item in canonical):
        raise ValueError("Engram dependencies must have one supported redaction status")
    redaction_status: EngramRedactionStatus = "not_redacted"
    if any(item.source_type != "manual" for item in canonical):
        raise ValueError("Engram dependencies must have one supported source type")
    source_type: EngramSourceType = "manual"
    source_hash = hashlib.sha256(
        json.dumps(
            {
                "dependencies": json.loads(dependency_encoded),
                "evidence_refs": canonical_refs,
                "owner_receipts": [
                    receipt.model_dump(mode="json") for receipt in canonical_owner_receipts
                ],
            },
            sort_keys=True,
            separators=(",", ":"),
        ).encode()
    ).hexdigest()
    return EngramProvenanceReceipt(
        source_hash=source_hash,
        dependency_hash=dependency_hash,
        dependency_ids=tuple(str(receipt.cell_id) for receipt in canonical),
        dependencies=canonical,
        owner_receipts=canonical_owner_receipts,
        scope=_scope_from_dependencies(canonical, canonical_owner_receipts),
        visibility=_visibility_from_dependencies(canonical, canonical_owner_receipts),
        source_visibility=source_visibility,
        redaction_status=redaction_status,
        source_type=source_type,
    )


def _canonical_refs(evidence_refs: tuple[EngramEvidenceRef, ...]) -> tuple[tuple[str, ...], ...]:
    identities = tuple(engram_evidence_identity(reference) for reference in evidence_refs)
    if len(set(identities)) != len(identities):
        raise ValueError("Engram evidence references must not contain duplicate identities")
    return tuple(sorted(identities))


def _canonical_owner_receipts(
    owner_receipts: tuple[EngramEvidenceOwnerReceipt, ...],
) -> tuple[EngramEvidenceOwnerReceipt, ...]:
    ordered = tuple(
        sorted(owner_receipts, key=lambda receipt: engram_evidence_identity(receipt.evidence_ref))
    )
    identities = tuple(engram_evidence_identity(receipt.evidence_ref) for receipt in ordered)
    if len(set(identities)) != len(identities):
        raise ValueError("Engram owner receipts must not contain duplicate identities")
    return ordered


def _require_exact_owner_receipts(
    evidence_refs: tuple[EngramEvidenceRef, ...],
    owner_receipts: tuple[EngramEvidenceOwnerReceipt, ...],
) -> None:
    expected = tuple(
        sorted(
            engram_evidence_identity(reference)
            for reference in evidence_refs
            if requires_engram_owner_receipt(reference)
        )
    )
    actual = tuple(engram_evidence_identity(receipt.evidence_ref) for receipt in owner_receipts)
    if actual != expected:
        raise ValueError("Engram owner receipts must exactly match non-Cell evidence")


def scope_allows_dependencies(scope: SearchScope, provenance: EngramProvenanceReceipt) -> bool:
    """Return whether a caller scope matches the derived effective scope."""
    return scope_allows_provenance(scope, provenance)


def scope_allows_provenance(scope: SearchScope, provenance: EngramProvenanceReceipt) -> bool:
    """Match a read scope against the persisted canonical effective scope."""
    return _scope_allows(scope, provenance.scope.path)


def scope_allows_scope_path(scope: SearchScope, scope_path: str | None) -> bool:
    """Apply the canonical read scope to one already-authoritative effective path."""
    return _scope_allows(scope, scope_path)


def replacement_is_nonexpanding(
    previous: EngramProvenanceReceipt, candidate: EngramProvenanceReceipt
) -> bool:
    """Preserve the previous artifact's scope and visibility ceiling on replacement."""
    visibility_allowed = (
        candidate.visibility == previous.visibility
        or candidate.visibility == "private"
        or previous.visibility == "public"
    )
    return visibility_allowed and _scope_contains_scope(previous.scope, candidate.scope)


def _scope_from_dependencies(
    dependencies: tuple[EngramDependencyReceipt, ...],
    owner_receipts: tuple[EngramEvidenceOwnerReceipt, ...] = (),
) -> SearchScope:
    paths = [receipt.scope_path for receipt in dependencies if receipt.scope_path is not None]
    for receipt in owner_receipts:
        scope = receipt.source_scope
        if scope.mode == "tenant":
            continue
        if scope.mode != "exact" or scope.path is None or scope.max_depth is not None:
            raise ValueError("Engram owner receipts must have tenant or exact source scope")
        paths.append(scope.path)
    if not paths:
        return SearchScope(mode="tenant")
    narrowest = max(paths, key=lambda path: len(path.split(".")))
    if all(narrowest == path or narrowest.startswith(f"{path}.") for path in paths):
        return SearchScope(mode="exact", path=narrowest)
    raise ValueError("Engram dependencies must have compatible scope paths")


def _visibility_from_dependencies(
    dependencies: tuple[EngramDependencyReceipt, ...],
    owner_receipts: tuple[EngramEvidenceOwnerReceipt, ...] = (),
) -> CellVisibility:
    ranks: dict[CellVisibility, int] = {"private": 0, "tenant": 1, "public": 2}
    values: list[CellVisibility] = [receipt.visibility for receipt in dependencies]
    values.extend(receipt.visibility for receipt in owner_receipts)
    values.extend(
        "private" if receipt.source_visibility == "user" else "tenant" for receipt in dependencies
    )
    values.extend(
        "private" if receipt.source_visibility == "user" else "tenant" for receipt in owner_receipts
    )
    return min(values, key=ranks.__getitem__)


def _scope_allows(scope: SearchScope, path: str | None) -> bool:
    if scope.mode == "tenant":
        return True
    if path is None or scope.path is None:
        return False
    if scope.mode == "exact":
        return path == scope.path
    return path == scope.path or (
        path.startswith(f"{scope.path}.")
        and scope.max_depth is not None
        and len(path.split(".")) - len(scope.path.split(".")) <= scope.max_depth
    )


def _scope_contains_scope(container: SearchScope, candidate: SearchScope) -> bool:
    """Contain a successor scope without reusing caller exact-match semantics."""
    if container.mode == "tenant":
        return True
    if candidate.mode == "tenant" or container.path is None or candidate.path is None:
        return False
    if candidate.path == container.path:
        return True
    if not candidate.path.startswith(f"{container.path}."):
        return False
    if container.mode == "exact":
        return True
    if container.max_depth is None:
        return False
    return len(candidate.path.split(".")) - len(container.path.split(".")) <= container.max_depth


__all__ = (
    "provenance_from_dependencies",
    "replacement_is_nonexpanding",
    "scope_allows_dependencies",
    "scope_allows_scope_path",
    "scope_allows_provenance",
)
