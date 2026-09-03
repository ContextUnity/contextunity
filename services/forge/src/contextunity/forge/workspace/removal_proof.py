"""Proof orchestration and public response construction for removal evidence."""

from __future__ import annotations

import os
from pathlib import Path

from .code_map.index_model import worktree_fingerprint as _worktree_fingerprint
from .code_map_response import budget_code_map_result
from .contracts import (
    RemovalDimension,
    RemovalFinding,
    RemovalForbidden,
    RemovalProofRequest,
    RemovalProofResponse,
    RemovalReplacement,
)
from .exceptions import LocalEvidenceInvariantError
from .identity import run_git
from .removal_proof_corpus import (
    CorpusBounds,
    CorpusInventory,
    contained,
    corpus_generation_fingerprint,
    read_admitted,
)
from .removal_proof_declarations import (
    candidate_evidence,
    declaration_candidates,
    replacement_candidates,
)
from .removal_proof_git import (
    baseline_declaration_candidates,
    baseline_files,
    baseline_module_candidates,
    git_removed_paths,
)
from .removal_proof_python import module_candidates, module_name, python_imports

_MAX_CORPUS_FILES = 10_000
_MAX_CORPUS_BYTES = 512 * 1024 * 1024
_MAX_CORPUS_ENTRIES = 20_000
_MAX_FINDINGS = 128
_MAX_BASELINE_ARCHIVE_BYTES = _MAX_CORPUS_BYTES + 16 * 1024 * 1024
_DIMENSIONS = ("graph", "residual", "git", "replacement")


def _bounds() -> CorpusBounds:
    return CorpusBounds(_MAX_CORPUS_FILES, _MAX_CORPUS_BYTES, _MAX_CORPUS_ENTRIES)


def worktree_fingerprint(root: Path) -> str:
    """Return the trusted checkout generation or reject unavailable evidence."""
    value = _worktree_fingerprint(root)
    if value is None:
        raise LocalEvidenceInvariantError("Removal proof worktree fingerprint is unavailable")
    return value


def removal_generation_fingerprints(root: Path, request: RemovalProofRequest) -> tuple[str, str]:
    """Return one complete declared-corpus generation or fail closed."""
    corpus = [contained(root, item) for item in request.corpus_paths]
    corpus_fingerprint, inventory = corpus_generation_fingerprint(root, corpus, _bounds())
    if inventory.excluded or inventory.generated or inventory.parse_failed or inventory.missing:
        raise LocalEvidenceInvariantError("Removal conformance corpus is incomplete")
    return worktree_fingerprint(root), corpus_fingerprint


def _at_finding_limit(findings: list[RemovalFinding], dimension: list[RemovalFinding]) -> bool:
    return len(findings) + len(dimension) >= _MAX_FINDINGS


def _replacement_preserves_module_identity(
    root: Path, corpus: list[Path], inventory: CorpusInventory, forbidden: RemovalForbidden
) -> bool:
    module = module_name(forbidden.value)
    kind, separator, replacement = forbidden.replacement_selector.partition(":")
    return bool(
        separator
        and kind == "module"
        and replacement == module
        and len(module_candidates(root, corpus, inventory, replacement, package=True)) == 1
    )


def _graph_findings(
    root: Path,
    corpus: list[Path],
    inventory: CorpusInventory,
    request: RemovalProofRequest,
    findings: list[RemovalFinding],
) -> tuple[list[RemovalFinding], bool]:
    dimension: list[RemovalFinding] = []
    truncated = False
    for path in inventory.files:
        if path.suffix.lower() not in {".py", ".pyi"}:
            continue
        imports, parsed = python_imports(path, inventory)
        if not parsed:
            continue
        for forbidden in request.forbidden:
            if forbidden.kind not in {"module_path", "import"}:
                continue
            module = module_name(forbidden.value)
            if _replacement_preserves_module_identity(root, corpus, inventory, forbidden):
                continue
            if module not in imports and not any(item.startswith(f"{module}.") for item in imports):
                continue
            if _at_finding_limit(findings, dimension):
                return dimension, True
            dimension.append(
                RemovalFinding(
                    dimension="graph",
                    kind=forbidden.kind,
                    value=forbidden.value,
                    path=path.relative_to(root).as_posix(),
                    evidence=module,
                )
            )
    for forbidden in request.forbidden:
        if forbidden.kind not in {"module_path", "symbol", "entrypoint", "config"}:
            continue
        for path in sorted(declaration_candidates(root, corpus, inventory, forbidden)):
            if _at_finding_limit(findings, dimension):
                return dimension, True
            dimension.append(
                RemovalFinding(
                    dimension="graph",
                    kind=forbidden.kind,
                    value=forbidden.value,
                    path=path,
                    evidence=path,
                )
            )
    return dimension, truncated


def _residual_findings(
    root: Path,
    inventory: CorpusInventory,
    request: RemovalProofRequest,
    findings: list[RemovalFinding],
) -> tuple[list[RemovalFinding], bool]:
    dimension: list[RemovalFinding] = []
    for path in inventory.files:
        data = read_admitted(inventory, path)
        if data is None:
            continue
        for forbidden in request.forbidden:
            needle = forbidden.value.encode()
            if needle not in data:
                continue
            if _at_finding_limit(findings, dimension):
                return dimension, True
            dimension.append(
                RemovalFinding(
                    dimension="residual",
                    kind=forbidden.kind,
                    value=forbidden.value,
                    path=path.relative_to(root).as_posix(),
                    line=data[: data.index(needle)].count(b"\n") + 1,
                    evidence=forbidden.value,
                )
            )
    return dimension, False


def _git_findings(
    root: Path,
    corpus: list[Path],
    inventory: CorpusInventory,
    request: RemovalProofRequest,
) -> tuple[list[RemovalFinding], int]:
    dimension: list[RemovalFinding] = []
    parse_failed = 0
    removed_paths = git_removed_paths(root, request, run_git)
    files = baseline_files(
        root,
        request,
        run_git,
        max_archive_bytes=_MAX_BASELINE_ARCHIVE_BYTES,
        max_entries=_MAX_CORPUS_ENTRIES,
        max_files=_MAX_CORPUS_FILES,
        max_bytes=_MAX_CORPUS_BYTES,
    )
    for forbidden in request.forbidden:
        if forbidden.kind == "module_path":
            candidates = baseline_module_candidates(
                root,
                request.corpus_paths,
                request.baseline_revision,
                module_name(forbidden.value),
                run_git,
            )
            if len(candidates) != 1 or not candidates <= removed_paths:
                dimension.append(
                    RemovalFinding(
                        dimension="git",
                        kind="deletion_unproven",
                        value=forbidden.value,
                        evidence=candidate_evidence(candidates),
                    )
                )
            continue
        if files is None:
            dimension.append(
                RemovalFinding(dimension="git", kind="baseline_unavailable", value=forbidden.value)
            )
            continue
        baseline, baseline_parse_failed = baseline_declaration_candidates(files, forbidden)
        current = declaration_candidates(root, corpus, inventory, forbidden)
        if baseline_parse_failed:
            parse_failed += 1
            dimension.append(
                RemovalFinding(dimension="git", kind="baseline_parse_failed", value=forbidden.value)
            )
        if len(baseline) != 1 or current:
            dimension.append(
                RemovalFinding(
                    dimension="git",
                    kind="deletion_unproven",
                    value=forbidden.value,
                    evidence=f"baseline={candidate_evidence(baseline)};current={candidate_evidence(current)}",
                )
            )
    return dimension, parse_failed


def _replacement_findings(
    root: Path, corpus: list[Path], inventory: CorpusInventory, request: RemovalProofRequest
) -> tuple[list[RemovalFinding], list[RemovalReplacement]]:
    dimension: list[RemovalFinding] = []
    replacements: list[RemovalReplacement] = []
    for forbidden in request.forbidden:
        candidates = replacement_candidates(root, corpus, inventory, forbidden.replacement_selector)
        status = "resolved" if len(candidates) == 1 else "ambiguous" if candidates else "unresolved"
        replacements.append(
            RemovalReplacement(selector=forbidden.replacement_selector, status=status)
        )
        if status != "resolved":
            dimension.append(
                RemovalFinding(
                    dimension="replacement",
                    kind="replacement",
                    value=forbidden.replacement_selector,
                    evidence=",".join(sorted(candidates)),
                )
            )
    return dimension, replacements


def prove_removal(root: Path, request: RemovalProofRequest) -> RemovalProofResponse:
    """Evaluate all frozen dimensions over one fingerprint-stable checkout generation."""
    root = Path(os.fspath(root))
    corpus = [contained(root, item) for item in request.corpus_paths]
    findings: list[RemovalFinding] = []
    dimensions: list[RemovalDimension] = []
    replacements: list[RemovalReplacement] = []
    excluded = generated = parse_failed = 0
    stable_fingerprint: str | None = None
    stable_corpus_fingerprint: str | None = None
    stable_inventory: CorpusInventory | None = None
    findings_truncated = False
    for name in _DIMENSIONS:
        before = worktree_fingerprint(root)
        before_corpus, observed = corpus_generation_fingerprint(root, corpus, _bounds())
        if stable_inventory is None:
            stable_inventory = observed
        inventory = stable_inventory
        stable_fingerprint = before if stable_fingerprint is None else stable_fingerprint
        stable_corpus_fingerprint = (
            before_corpus if stable_corpus_fingerprint is None else stable_corpus_fingerprint
        )
        if name == "graph":
            dimension, truncated = _graph_findings(root, corpus, inventory, request, findings)
        elif name == "residual":
            dimension, truncated = _residual_findings(root, inventory, request, findings)
        elif name == "git":
            dimension, git_parse_failed = _git_findings(root, corpus, inventory, request)
            parse_failed += git_parse_failed
            truncated = False
        else:
            dimension, replacements = _replacement_findings(root, corpus, inventory, request)
            truncated = False
        excluded = max(excluded, inventory.excluded)
        generated = max(generated, inventory.generated)
        parse_failed = max(parse_failed, inventory.parse_failed + inventory.missing)
        after = worktree_fingerprint(root)
        after_corpus, after_inventory = corpus_generation_fingerprint(root, corpus, _bounds())
        excluded = max(excluded, after_inventory.excluded)
        generated = max(generated, after_inventory.generated)
        parse_failed = max(parse_failed, after_inventory.parse_failed + after_inventory.missing)
        changed = (
            before != after
            or before != stable_fingerprint
            or before_corpus != stable_corpus_fingerprint
            or before_corpus != after_corpus
        )
        if len(findings) + len(dimension) > _MAX_FINDINGS:
            dimension = dimension[: _MAX_FINDINGS - len(findings)]
            truncated = True
        findings.extend(dimension)
        findings_truncated |= truncated
        dimensions.append(
            RemovalDimension(
                name=name,
                status="fingerprint_changed"
                if changed
                else "truncated"
                if truncated
                else "failed"
                if dimension
                else "passed",
                finding_count=len(dimension),
            )
        )
    return _build_response(
        request,
        dimensions,
        findings,
        replacements,
        stable_fingerprint,
        stable_corpus_fingerprint,
        excluded,
        generated,
        parse_failed,
        findings_truncated,
    )


def _build_response(
    request: RemovalProofRequest,
    dimensions: list[RemovalDimension],
    findings: list[RemovalFinding],
    replacements: list[RemovalReplacement],
    fingerprint: str | None,
    corpus_fingerprint: str | None,
    excluded: int,
    generated: int,
    parse_failed: int,
    findings_truncated: bool,
) -> RemovalProofResponse:
    corpus_incomplete = bool(excluded or generated or parse_failed)
    dimensions = [
        RemovalDimension(
            name=item.name,
            status="incomplete" if corpus_incomplete and item.name == "residual" else item.status,
            finding_count=sum(finding.dimension == item.name for finding in findings),
        )
        for item in dimensions
    ]
    fingerprint_changed = any(item.status == "fingerprint_changed" for item in dimensions)
    outcome = (
        "truncated"
        if findings_truncated
        else "incomplete_corpus"
        if corpus_incomplete
        else "unresolved"
        if fingerprint_changed
        else "replacement_unproven"
        if findings and any(item.status != "resolved" for item in replacements)
        else "unresolved"
        if findings
        else "static_absence_proven"
    )
    response = RemovalProofResponse(
        outcome=outcome,
        baseline_revision=request.baseline_revision,
        worktree_fingerprint=fingerprint or "0" * 64,
        corpus_fingerprint=corpus_fingerprint or "0" * 64,
        dimensions=dimensions,
        findings=findings,
        replacements=replacements,
        excluded_count=excluded,
        generated_count=generated,
        parse_failed_count=parse_failed,
        truncated=findings_truncated,
    )
    budgeted = budget_code_map_result(response.model_dump(mode="json"), item_limit=_MAX_FINDINGS)
    budgeted_findings = budgeted.get("findings")
    if not isinstance(budgeted_findings, list):
        raise LocalEvidenceInvariantError("Removal proof budget omitted findings")
    returned = [RemovalFinding.model_validate(item) for item in budgeted_findings]
    response_truncated = len(returned) != len(response.findings)
    counts = {name: sum(item.dimension == name for item in returned) for name in _DIMENSIONS}
    return RemovalProofResponse(
        outcome="truncated" if response_truncated else response.outcome,
        baseline_revision=response.baseline_revision,
        worktree_fingerprint=response.worktree_fingerprint,
        corpus_fingerprint=response.corpus_fingerprint,
        dimensions=[
            RemovalDimension(
                name=item.name,
                status="truncated" if response_truncated and counts[item.name] else item.status,
                finding_count=counts[item.name],
            )
            for item in response.dimensions
        ],
        findings=returned,
        replacements=response.replacements,
        excluded_count=response.excluded_count,
        generated_count=response.generated_count,
        parse_failed_count=response.parse_failed_count,
        truncated=response.truncated or response_truncated,
    )
