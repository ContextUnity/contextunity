#!/usr/bin/env python3
"""Fail when a mechanical Python split rewrites existing source evidence."""

from __future__ import annotations

import ast
from collections import Counter

from split_parity.split_parity_cli import parse_arguments
from split_parity.split_parity_evidence import (
    approved_function_contract,
    composition_invariants,
    describe_missing,
    function_contract,
    normalized_function_dump,
    qualified_assignments,
    qualified_functions,
    removed_approved_ignore_count,
    typed_signature_contract,
    valid_qualified_name,
    validate_decorator_literal_approvals,
)
from split_parity.split_parity_sources import (
    ast_evidence,
    collect_available_symbols,
    comments,
    comments_in_node,
    git_source,
    module_symbols,
    nested_functions,
    public_symbols,
    resolve_target_paths,
    revision_target_sources,
    top_level_functions,
)


def main() -> int:
    args = parse_arguments(__doc__ or "")
    root = args.root.resolve()
    old_source = git_source(root, args.before, args.source)
    if args.target_revision:
        revision_targets = revision_target_sources(
            root,
            args.target_revision,
            args.target,
        )
        target_paths = [path for path, _ in revision_targets]
        new_sources = [source for _, source in revision_targets]
    else:
        target_paths = resolve_target_paths(root, args.target)
        new_sources = [path.read_text(encoding="utf-8") for path in target_paths]

    old_qualified_functions = qualified_functions(old_source)
    new_qualified_functions: dict[str, list[ast.FunctionDef | ast.AsyncFunctionDef]] = {}
    new_function_sources: dict[str, list[str]] = {}
    for source in new_sources:
        for name, nodes in qualified_functions(source).items():
            new_qualified_functions.setdefault(name, []).extend(nodes)
            new_function_sources.setdefault(name, []).extend(source for _ in nodes)

    approved_decorator_literals, approved_decorator_failures = validate_decorator_literal_approvals(
        args.approved_decorator_literal,
        old_qualified_functions,
        new_qualified_functions,
    )

    approved_signature_failures: list[str] = []
    approved_signatures: set[str] = set()
    for name in args.approved_signature:
        if not valid_qualified_name(name):
            approved_signature_failures.append(f"approved signature name must be an exact dotted identifier: {name}")
            continue
        if name in approved_signatures:
            approved_signature_failures.append(f"approved signature may be declared only once: {name}")
            continue
        approved_signatures.add(name)
        old_candidates = old_qualified_functions.get(name, [])
        candidates = new_qualified_functions.get(name, [])
        if len(old_candidates) != 1 or len(candidates) != 1:
            approved_signature_failures.append(
                f"approved signature must exist exactly once before and after: "
                f"{name} ({len(old_candidates)} before, {len(candidates)} after)"
            )
            continue
        old_node = old_candidates[0]
        new_node = candidates[0]
        if typed_signature_contract(old_node) != typed_signature_contract(new_node):
            approved_signature_failures.append(f"approved signature changed pinned callable contract: {name}")
            continue
        new_source = new_function_sources[name][0]
        if normalized_function_dump(old_source, name) != normalized_function_dump(new_source, name):
            approved_signature_failures.append(f"approved signature changed function body or pinned syntax: {name}")
            continue
        if ast.dump(old_node.args, include_attributes=False) == ast.dump(new_node.args, include_attributes=False):
            approved_signature_failures.append(f"approved signature did not change parameter typing/defaults: {name}")

    valid_approved_signatures = approved_signatures - {
        name
        for failure in approved_signature_failures
        for name in approved_signatures
        if failure.endswith(name) or f"{name} (" in failure
    }
    old_bodies, old_assignments, old_docstrings = ast_evidence(old_source, valid_approved_signatures)
    old_comments = comments(old_source)
    new_bodies: Counter[str] = Counter()
    new_assignments: Counter[str] = Counter()
    new_docstrings: Counter[str] = Counter()
    new_comments: Counter[str] = Counter()
    available_symbols: set[str] = set()
    new_top_level_functions: dict[str, list[ast.FunctionDef | ast.AsyncFunctionDef]] = {}
    new_qualified_assignments: dict[str, list[ast.Assign | ast.AnnAssign]] = {}
    for source in new_sources:
        bodies, assignments, docstrings = ast_evidence(source, valid_approved_signatures)
        new_bodies.update(bodies)
        new_assignments.update(assignments)
        new_docstrings.update(docstrings)
        new_comments.update(comments(source))
        available_symbols.update(collect_available_symbols(source))
        for name, node in top_level_functions(source).items():
            new_top_level_functions.setdefault(name, []).append(node)
        for name, nodes in qualified_assignments(source).items():
            new_qualified_assignments.setdefault(name, []).extend(nodes)

    marker = "# type: ignore[arg-type]"
    for name in valid_approved_signatures:
        old_node = old_qualified_functions[name][0]
        new_node = new_qualified_functions[name][0]
        new_source = new_function_sources[name][0]
        old_count = comments_in_node(old_source, old_node)[marker]
        new_count = comments_in_node(new_source, new_node)[marker]
        removed = old_count - new_count
        if removed <= 0:
            continue
        tied = removed_approved_ignore_count(old_source, old_node, new_source, new_node)
        if tied != removed:
            approved_signature_failures.append(
                f"approved signature removed type-ignore outside an annotated call: {name}"
            )
            continue
        old_comments[marker] -= removed
        if old_comments[marker] == 0:
            del old_comments[marker]

    old_top_level_functions = top_level_functions(old_source)
    composition_failures: list[str] = []
    for name in args.composition_wrapper:
        old_node = old_top_level_functions.get(name)
        if old_node is None:
            composition_failures.append(f"composition wrapper absent from old source: {name}")
            continue
        candidates = new_top_level_functions.get(name, [])
        if len(candidates) != 1:
            composition_failures.append(
                f"composition wrapper must exist exactly once in targets: {name} ({len(candidates)} found)"
            )
            continue
        if function_contract(old_node) != function_contract(candidates[0]):
            composition_failures.append(f"composition wrapper signature/decorators/return/docstring changed: {name}")
            continue
        missing_invariants = composition_invariants(old_node) - composition_invariants(candidates[0])
        if missing_invariants:
            composition_failures.append(
                f"composition wrapper direct behavioral statements changed: {name} "
                f"({sum(missing_invariants.values())} missing)"
            )
            continue
        old_bodies[ast.dump(old_node, include_attributes=False)] -= 1
        if old_bodies[ast.dump(old_node, include_attributes=False)] == 0:
            del old_bodies[ast.dump(old_node, include_attributes=False)]

    for name in args.nested_composition_wrapper:
        old_candidates = old_qualified_functions.get(name, [])
        if len(old_candidates) != 1:
            composition_failures.append(
                f"nested composition wrapper must exist exactly once in old source: "
                f"{name} ({len(old_candidates)} found)"
            )
            continue
        candidates = new_qualified_functions.get(name, [])
        if len(candidates) != 1:
            composition_failures.append(
                f"nested composition wrapper must exist exactly once in targets: {name} ({len(candidates)} found)"
            )
            continue
        old_node = old_candidates[0]
        if function_contract(old_node) != function_contract(candidates[0]):
            composition_failures.append(
                f"nested composition wrapper signature/decorators/return/docstring changed: {name}"
            )
            continue
        old_dump = ast.dump(old_node, include_attributes=False)
        old_bodies[old_dump] -= 1
        if old_bodies[old_dump] == 0:
            del old_bodies[old_dump]

    approved_rewrite_failures: list[str] = []
    old_qualified_assignments = qualified_assignments(old_source)
    approved_rename_failures: list[str] = []
    renamed_module_symbols: set[str] = set()
    seen_renames: set[tuple[str, str]] = set()
    for specification in args.approved_rename:
        kind, separator, names = specification.partition(":")
        old_name, rename_separator, new_name = names.partition("=")
        if separator != ":" or kind != "assignment" or rename_separator != "=":
            approved_rename_failures.append(f"approved rename must use assignment:OLD=NEW: {specification}")
            continue
        if not valid_qualified_name(old_name) or not valid_qualified_name(new_name):
            approved_rename_failures.append(f"approved rename names must be exact dotted identifiers: {names}")
            continue
        if old_name == new_name:
            approved_rename_failures.append(f"approved rename old and new names must differ: {old_name}")
            continue
        rename = (old_name, new_name)
        if rename in seen_renames:
            approved_rename_failures.append(f"approved rename may be declared only once: {specification}")
            continue
        seen_renames.add(rename)
        old_before = old_qualified_assignments.get(old_name, [])
        old_after = new_qualified_assignments.get(old_name, [])
        new_before = old_qualified_assignments.get(new_name, [])
        new_after = new_qualified_assignments.get(new_name, [])
        if len(old_before) != 1 or old_after or new_before or len(new_after) != 1:
            approved_rename_failures.append(
                "approved assignment rename requires old exactly once only before and "
                f"new exactly once only after: {old_name}={new_name} "
                f"({len(old_before)}, {len(old_after)}, {len(new_before)}, {len(new_after)})"
            )
            continue
        old_node = old_before[0]
        if ast.dump(old_node, include_attributes=False) == ast.dump(new_after[0], include_attributes=False):
            approved_rename_failures.append(f"approved assignment rename did not change AST: {old_name}={new_name}")
            continue
        old_dump = ast.dump(old_node, include_attributes=False)
        old_assignments[old_dump] -= 1
        if old_assignments[old_dump] == 0:
            del old_assignments[old_dump]
        old_comments.subtract(comments_in_node(old_source, old_node))
        if "." not in old_name:
            renamed_module_symbols.add(old_name)

    seen_rewrites: set[tuple[str, str]] = set()
    for specification in args.approved_rewrite:
        kind, separator, name = specification.partition(":")
        if separator != ":" or kind not in {"function", "assignment"}:
            approved_rewrite_failures.append(
                f"approved rewrite must use function:NAME or assignment:NAME: {specification}"
            )
            continue
        if not valid_qualified_name(name):
            approved_rewrite_failures.append(f"approved rewrite name must be an exact dotted identifier: {name}")
            continue
        rewrite_key = (kind, name)
        if rewrite_key in seen_rewrites:
            approved_rewrite_failures.append(f"approved rewrite may be declared only once: {specification}")
            continue
        seen_rewrites.add(rewrite_key)
        if kind == "function":
            old_candidates = old_qualified_functions.get(name, [])
            candidates = new_qualified_functions.get(name, [])
            if len(old_candidates) != 1 or len(candidates) != 1:
                approved_rewrite_failures.append(
                    f"approved function rewrite must exist exactly once before and after: "
                    f"{name} ({len(old_candidates)} before, {len(candidates)} after)"
                )
                continue
            old_node = old_candidates[0]
            old_contract = approved_function_contract(old_node, name, approved_decorator_literals)
            if old_contract != function_contract(candidates[0]):
                approved_rewrite_failures.append(f"approved function rewrite changed callable contract: {name}")
                continue
            if ast.dump(old_node, include_attributes=False) == ast.dump(candidates[0], include_attributes=False):
                approved_rewrite_failures.append(f"approved function rewrite did not change: {name}")
                continue
            nested = nested_functions(old_node)
            if nested:
                approved_rewrite_failures.append(
                    f"approved function rewrite must name the innermost changed symbol: "
                    f"{name} contains {len(nested)} nested function(s)"
                )
                continue
            old_dump = ast.dump(old_node, include_attributes=False)
            old_bodies[old_dump] -= 1
            if old_bodies[old_dump] == 0:
                del old_bodies[old_dump]
            for child in ast.walk(old_node):
                if isinstance(child, (ast.Assign, ast.AnnAssign)):
                    child_dump = ast.dump(child, include_attributes=False)
                    old_assignments[child_dump] -= 1
                    if old_assignments[child_dump] == 0:
                        del old_assignments[child_dump]
            old_comments.subtract(comments_in_node(old_source, old_node))
        else:
            old_candidates = old_qualified_assignments.get(name, [])
            candidates = new_qualified_assignments.get(name, [])
            if len(old_candidates) != 1 or len(candidates) != 1:
                approved_rewrite_failures.append(
                    f"approved assignment rewrite must exist exactly once before and after: "
                    f"{name} ({len(old_candidates)} before, {len(candidates)} after)"
                )
                continue
            if ast.dump(old_candidates[0], include_attributes=False) == ast.dump(
                candidates[0], include_attributes=False
            ):
                approved_rewrite_failures.append(f"approved assignment rewrite did not change: {name}")
                continue
            old_dump = ast.dump(old_candidates[0], include_attributes=False)
            old_assignments[old_dump] -= 1
            if old_assignments[old_dump] == 0:
                del old_assignments[old_dump]
            old_comments.subtract(comments_in_node(old_source, old_candidates[0]))

    failures = [
        *composition_failures,
        *approved_signature_failures,
        *approved_decorator_failures,
        *approved_rename_failures,
        *approved_rewrite_failures,
        *describe_missing("function/method AST", old_bodies - new_bodies),
        *describe_missing("assignment AST", old_assignments - new_assignments),
        *describe_missing("docstring", old_docstrings - new_docstrings),
        *describe_missing("comment", old_comments - new_comments),
    ]
    composition_enabled = (
        args.composition_wrapper
        or args.nested_composition_wrapper
        or args.approved_rewrite
        or args.approved_decorator_literal
        or args.approved_rename
        or args.approved_signature
    )
    required_symbols = module_symbols(old_source) if composition_enabled else public_symbols(old_source)
    required_symbols -= renamed_module_symbols
    missing_symbols = sorted(required_symbols - available_symbols)
    if missing_symbols:
        failures.append(f"public symbols missing: {', '.join(missing_symbols)}")
    if failures:
        print(f"split parity FAILED: {args.source} -> {len(target_paths)} target(s)")
        for failure in failures:
            print(f"- {failure}")
        return 1
    print(
        f"split parity OK: {args.source} -> {len(target_paths)} target(s); "
        f"preserved {sum(old_bodies.values())} bodies, "
        f"{sum(old_assignments.values())} assignments, "
        f"{sum(old_docstrings.values())} docstrings, and "
        f"{sum(old_comments.values())} comments"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
