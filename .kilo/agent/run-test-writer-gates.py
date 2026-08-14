#!/usr/bin/env python3
"""End-of-writer gates for a test-refactor cluster. Coordinator must not re-run these."""

from __future__ import annotations

import argparse
import ast
import json
import os
import subprocess
import sys
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[2]
UV_ENV = {**os.environ, "UV_CACHE_DIR": "/tmp/contextunity-uv-cache"}
PYTEST_OVERRIDE = "addopts=--import-mode=importlib --strict-markers"
TRUNCATION_MARKERS = (
    "truncated at ~",
    "[… truncated",
    "[... truncated",
    "use ctx_read with lines=",
    "lean-ctx] full source",
)


def run(cmd: list[str], *, cwd: Path = REPO_ROOT) -> subprocess.CompletedProcess[str]:
    return subprocess.run(cmd, cwd=cwd, env=UV_ENV, text=True, capture_output=True, check=False)


def fail(message: str, proc: subprocess.CompletedProcess[str] | None = None) -> int:
    sys.stderr.write(f"WRITER_GATES: FAIL\n{message}\n")
    if proc is not None:
        sys.stderr.write(proc.stdout)
        sys.stderr.write(proc.stderr)
    return 1


def parse_files(paths: list[Path]) -> str | None:
    for path in paths:
        try:
            ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        except SyntaxError as exc:
            return f"syntax error in {path}: {exc}"
    return None


def pyright_workaround_errors(paths: list[Path]) -> list[str]:
    """FAIL relocated private writes/calls that still type-check (0/0 is not enough)."""
    hits: list[str] = []
    for path in paths:
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        local_classes = {node.name for node in ast.walk(tree) if isinstance(node, ast.ClassDef)}
        hits.extend(_PyrightWorkaroundVisitor(path, local_classes).run(tree))
    return hits


class _PyrightWorkaroundVisitor(ast.NodeVisitor):
    def __init__(self, path: Path, local_classes: set[str]) -> None:
        self.path = path
        self.local_classes = local_classes
        self.hits: list[str] = []
        self._imported_subclass = False

    def run(self, tree: ast.AST) -> list[str]:
        self.visit(tree)
        return self.hits

    def _loc(self, node: ast.AST, message: str) -> None:
        self.hits.append(f"{self.path}:{node.lineno}: {message}")

    def visit_ClassDef(self, node: ast.ClassDef) -> None:
        imported = False
        for base in node.bases:
            if isinstance(base, ast.Name) and base.id not in self.local_classes:
                imported = True
            elif isinstance(base, ast.Attribute):
                imported = True
        previous = self._imported_subclass
        self._imported_subclass = imported
        self.generic_visit(node)
        self._imported_subclass = previous

    def visit_Call(self, node: ast.Call) -> None:
        name = ""
        if isinstance(node.func, ast.Name):
            name = node.func.id
        elif isinstance(node.func, ast.Attribute):
            name = node.func.attr
        if name in {"exec", "eval"}:
            self._loc(node, f"{name}() is a pyright workaround; use a public seam")
        if name in {"getattr", "setattr", "delattr"} and len(node.args) >= 2:
            key = node.args[1]
            if (
                isinstance(key, ast.Constant)
                and isinstance(key.value, str)
                and len(key.value) > 1
                and key.value.startswith("_")
                and key.value[1].isupper()
            ):
                self._loc(node, f"{name}(..., {key.value!r}) reaches a private name")
        self.generic_visit(node)

    def visit_Attribute(self, node: ast.Attribute) -> None:
        if (
            self._imported_subclass
            and isinstance(node.ctx, (ast.Store, ast.Load, ast.Del))
            and node.attr.startswith("_")
            and not node.attr.startswith("__")
        ):
            self._loc(
                node,
                f"imported subclass touches {node.attr!r}; seed through the public constructor/RPC",
            )
        self.generic_visit(node)


def load_ledger(path: Path) -> dict[str, Any] | str:
    text = path.read_text(encoding="utf-8")
    for marker in TRUNCATION_MARKERS:
        if marker in text:
            return (
                f"ledger {path} contains a truncated tool dump ({marker!r}); "
                "rewrite complete JSON with json.dumps / apply_patch, never paste ctx_read output"
            )
    try:
        payload = json.loads(text)
    except json.JSONDecodeError as exc:
        return f"ledger {path} is invalid JSON: {exc}"
    if not isinstance(payload, dict):
        return f"ledger {path} must be a JSON object"
    return payload


def map_rows(replacement_map: object) -> list[dict[str, str]]:
    rows: list[dict[str, str]] = []
    if isinstance(replacement_map, dict):
        for old, value in replacement_map.items():
            if isinstance(value, dict):
                rows.append(
                    {
                        "old": str(old),
                        "retained": str(value.get("retained") or value.get("new") or ""),
                        "dimensions": str(value.get("dimensions") or value.get("dimension") or ""),
                    }
                )
            else:
                rows.append({"old": str(old), "retained": str(value), "dimensions": ""})
        return rows
    if not isinstance(replacement_map, list):
        return rows
    for row in replacement_map:
        if isinstance(row, dict) and row.get("old"):
            dims = row.get("dimensions") or row.get("dimension") or row.get("preserved")
            rows.append(
                {
                    "old": str(row.get("old")),
                    "retained": str(row.get("retained") or row.get("new") or ""),
                    "dimensions": str(dims or ""),
                }
            )
    return rows


def map_olds(replacement_map: object) -> set[str]:
    return {row["old"] for row in map_rows(replacement_map) if row["old"]}


def map_retained(replacement_map: object) -> set[str]:
    return {row["retained"] for row in map_rows(replacement_map) if row["retained"]}


def added_ids(added: object) -> set[str]:
    found: set[str] = set()
    if isinstance(added, list):
        for item in added:
            if isinstance(item, str) and item.strip():
                found.add(item.strip())
            elif isinstance(item, dict):
                ident = str(item.get("id") or item.get("test") or item.get("nodeid") or "").strip()
                if ident:
                    found.add(ident)
    return found


def classified_ids(ledger: dict[str, object], *labels: str) -> list[str]:
    found: list[str] = []
    wanted = {label.lower() for label in labels}

    def matches(text: str) -> bool:
        token = text.split()[0].lower().replace("_", "-")
        return token in wanted or text.lower() in wanted

    for row in ledger.get("baseline_rows") or []:
        if isinstance(row, dict) and matches(str(row.get("classification", ""))):
            found.append(str(row.get("id") or ""))
    for row in ledger.get("tests") or []:
        if isinstance(row, dict) and matches(str(row.get("classification", ""))):
            found.append(str(row.get("id") or ""))
    for row in ledger.get("per_test_lineage") or []:
        if isinstance(row, dict) and matches(str(row.get("verdict", ""))):
            found.append(str(row.get("baseline_id") or row.get("id") or ""))
    inventory = ledger.get("inventory")
    if isinstance(inventory, dict):
        for label in labels:
            bucket = inventory.get(label)
            if isinstance(bucket, list):
                found.extend(str(item) for item in bucket)
    classifications = ledger.get("classifications")
    if isinstance(classifications, dict):
        for key, bucket in classifications.items():
            if matches(str(key)) and isinstance(bucket, list):
                found.extend(str(item) for item in bucket)
    return [item for item in found if item]


def covered(old: str, candidates: set[str]) -> bool:
    if old in candidates:
        return True
    short = old.split("::")[-1]
    for mapped in candidates:
        if old.endswith(mapped) or mapped.endswith(old) or mapped.split("::")[-1] == short:
            return True
    return False


def unique_ids(collect_text: str) -> set[str]:
    ids: set[str] = set()
    for line in collect_text.splitlines():
        line = line.strip()
        if "::" in line and not line.startswith("="):
            ids.add(line.split("[", 1)[0])
    return ids


def unique_count(collect_text: str) -> int:
    return len(unique_ids(collect_text))


def integration_matrix_errors(matrix: object) -> list[str]:
    if not isinstance(matrix, dict) or not matrix:
        return ["ledger missing integration_matrix"]
    errors: list[str] = []

    def inproc_key(path: str, lane: str) -> bool:
        blob = f"{path} {lane}".lower().replace("-", "_")
        return "inproc" in blob or "in_process" in blob

    def walk(obj: object, path: str) -> None:
        if isinstance(obj, str):
            status = obj.split()[0].lower()
            if status == "required":
                errors.append(f"{path}: required lane must be an object with covered_by, not a bare string")
            return
        if isinstance(obj, list):
            for index, item in enumerate(obj):
                walk(item, f"{path}[{index}]")
            return
        if not isinstance(obj, dict):
            return
        status = str(obj.get("status") or obj.get("verdict") or "").strip()
        status_token = status.split()[0].lower() if status else ""
        covered_by = obj.get("covered_by") or obj.get("covered-by") or ""
        note = str(obj.get("note") or "")
        lane = str(obj.get("lane") or "")
        note_l = note.lower()
        if status_token == "required":
            if not str(covered_by).strip():
                errors.append(f"{path}: required lane has no covered_by")
            if "mock" in note_l and "only" in note_l:
                errors.append(f"{path}: required lane admits mocks-only (recast N/A or add live/inproc proof)")
            if "skip" in note_l and ("not" in note_l or "unset" in note_l or "required" in note_l):
                errors.append(f"{path}: required lane admits skip is not proof")
            if inproc_key(path, lane):
                blob = f"{covered_by} {note}".lower()
                if "integration_inproc" not in blob and "grpc.aio" not in blob and "grpc.aio" not in str(covered_by):
                    errors.append(
                        f"{path}: inproc/in_process required but covered_by is not an integration_inproc / grpc.aio seam"
                    )
        for key, value in obj.items():
            if key in {"status", "verdict", "note", "covered_by", "covered-by", "lane"}:
                continue
            child = f"{path}.{key}" if path else str(key)
            if isinstance(value, str) and value.split()[0].lower() == "required":
                errors.append(f"{child}: required lane must be an object with covered_by, not a bare string")
                continue
            walk(value, child)

    walk(matrix, "")
    return errors


def silent_added_errors(
    collected: set[str],
    baseline: set[str],
    retained: set[str],
    added: set[str],
) -> list[str]:
    unexplained: list[str] = []
    lineage = baseline | retained | added
    for ident in sorted(collected):
        if covered(ident, lineage):
            continue
        unexplained.append(ident)
    if unexplained:
        return [
            "new unique IDs are not baseline lineage, replacement retained, or added rows:\n" + "\n".join(unexplained)
        ]
    return []


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--ledger", required=True, type=Path)
    parser.add_argument("--python-path", action="append", default=[], type=Path)
    parser.add_argument("--pytest-target", action="append", default=[], type=Path)
    parser.add_argument(
        "--owner-collect",
        type=Path,
        help="Optional owner suite path; coordinator collect-only vs --owner-before",
    )
    parser.add_argument("--owner-before", type=Path, help="Deparameterized unique IDs frozen at owner entry")
    args = parser.parse_args()

    python_paths = [(REPO_ROOT / path).resolve() if not path.is_absolute() else path for path in args.python_path]
    pytest_targets = [str(path) for path in args.pytest_target]
    ledger_path = args.ledger if args.ledger.is_absolute() else REPO_ROOT / args.ledger
    loaded = load_ledger(ledger_path)
    if isinstance(loaded, str):
        return fail(loaded)
    ledger = loaded

    syntax = parse_files(python_paths)
    if syntax:
        return fail(syntax)
    workarounds = pyright_workaround_errors(python_paths)
    if workarounds:
        return fail("pyright workaround:\n" + "\n".join(workarounds))

    pyright_receipt = "basedpyright: skipped (no --python-path)"
    if python_paths:
        fmt = run(["uv", "run", "ruff", "format", *[str(path) for path in python_paths]])
        if fmt.returncode != 0:
            return fail("ruff format failed", fmt)
        check = run(["uv", "run", "ruff", "format", "--check", *[str(path) for path in python_paths]])
        if check.returncode != 0:
            return fail("ruff format --check failed", check)
        lint = run(["uv", "run", "ruff", "check", *[str(path) for path in python_paths]])
        if lint.returncode != 0:
            return fail("ruff check failed", lint)
        pyright = run(
            [
                "uv",
                "run",
                "basedpyright",
                "--project",
                "pyrightconfig.json",
                "--warnings",
                "--outputjson",
                *[str(path) for path in python_paths],
            ]
        )
        pyright_text = pyright.stdout or pyright.stderr
        brace = pyright_text.find("{")
        analyzed, errors, warnings = 0, 0, 0
        if brace >= 0:
            try:
                summary = json.loads(pyright_text[brace:]).get("summary") or {}
                analyzed = int(summary.get("filesAnalyzed") or 0)
                errors = int(summary.get("errorCount") or 0)
                warnings = int(summary.get("warningCount") or 0)
            except json.JSONDecodeError:
                return fail("basedpyright JSON unreadable", pyright)
        if analyzed < 1:
            return fail(f"basedpyright analyzed {analyzed} files (vacuous)", pyright)
        if pyright.returncode != 0 or errors or warnings:
            return fail(f"basedpyright failed ({errors}/{warnings}, files={analyzed})", pyright)
        pyright_receipt = f"basedpyright: {errors}/{warnings} files={analyzed}"

    pytest_summary = "skipped (no --pytest-target)"
    unique_after: int | None = None
    collected: set[str] = set()
    if pytest_targets:
        pytest_run = run(
            [
                "uv",
                "run",
                "--all-packages",
                "pytest",
                *pytest_targets,
                "--tb=line",
                "--override-ini",
                PYTEST_OVERRIDE,
            ]
        )
        if pytest_run.returncode != 0:
            return fail("pytest failed", pytest_run)
        pytest_summary = (pytest_run.stdout + pytest_run.stderr).strip().splitlines()[-1]
        collect = run(
            [
                "uv",
                "run",
                "--all-packages",
                "pytest",
                *pytest_targets,
                "--collect-only",
                "-q",
                "--override-ini",
                PYTEST_OVERRIDE,
            ]
        )
        if collect.returncode != 0:
            return fail("pytest collect failed", collect)
        collect_text = collect.stdout + collect.stderr
        collected = unique_ids(collect_text)
        unique_after = len(collected)

    counts = ledger.get("counts") if isinstance(ledger.get("counts"), dict) else {}
    lineage = ledger.get("lineage") if isinstance(ledger.get("lineage"), dict) else {}
    before = counts.get("before_unique") or lineage.get("before_unique") or lineage.get("before_unique_count")
    after = counts.get("after_unique") or lineage.get("after_unique") or lineage.get("after_unique_count")
    added = counts.get("added") if isinstance(counts, dict) else []
    added_set = added_ids(added)
    if unique_after is not None and after is not None and int(unique_after) != int(after):
        return fail(f"ledger after_unique {after} != collected unique {unique_after}")
    if before is not None and after is not None and int(after) > int(before) and not added_set:
        return fail(f"unique rose {before} -> {after} without added rows naming new dimensions")

    replacement_map = ledger.get("replacement_map")
    rows = map_rows(replacement_map)
    olds = {row["old"] for row in rows}
    retained = {row["retained"] for row in rows if row["retained"]}
    incomplete_dims = [row["old"] for row in rows if row["old"] and not row["dimensions"].strip()]
    if incomplete_dims:
        return fail("replacement_map rows missing preserved dimensions:\n" + "\n".join(incomplete_dims))

    missing_remove = [item for item in classified_ids(ledger, "REMOVE") if not covered(item, olds)]
    if missing_remove:
        return fail("replacement_map missing REMOVE ids:\n" + "\n".join(missing_remove))
    missing_rewrite = [item for item in classified_ids(ledger, "REWRITE") if not covered(item, olds)]
    if missing_rewrite:
        return fail("replacement_map missing REWRITE ids:\n" + "\n".join(missing_rewrite))

    baseline = set(classified_ids(ledger, "KEEP", "REWRITE", "REMOVE", "UNCERTAIN"))
    if collected:
        silent = silent_added_errors(collected, baseline, retained, added_set)
        if silent:
            return fail(silent[0])

    matrix_errors = integration_matrix_errors(ledger.get("integration_matrix"))
    if matrix_errors:
        return fail("integration_matrix:\n" + "\n".join(matrix_errors))

    if str(ledger.get("status") or "").lower() == "closed" and classified_ids(ledger, "UNCERTAIN"):
        return fail("status=closed is illegal while UNCERTAIN rows remain")

    if args.owner_collect is not None:
        owner_target = str(args.owner_collect)
        owner_collect = run(
            [
                "uv",
                "run",
                "--all-packages",
                "pytest",
                owner_target,
                "--collect-only",
                "-q",
                "--override-ini",
                PYTEST_OVERRIDE,
            ]
        )
        if owner_collect.returncode != 0:
            return fail("owner collect failed", owner_collect)
        owner_unique = unique_count(owner_collect.stdout + owner_collect.stderr)
        if args.owner_before is not None:
            before_path = args.owner_before if args.owner_before.is_absolute() else REPO_ROOT / args.owner_before
            before_ids = {
                line.split("[", 1)[0].strip()
                for line in before_path.read_text(encoding="utf-8").splitlines()
                if "::" in line
            }
            if owner_unique > len(before_ids) and not added_set:
                return fail(
                    f"owner unique rose {len(before_ids)} -> {owner_unique} without added rows ({owner_target})"
                )

    diff = run(["git", "diff", "--check", "--", *[str(path) for path in python_paths]])
    if diff.returncode != 0:
        return fail("git diff --check failed", diff)

    sys.stdout.write(
        "WRITER_GATES: PASS\n"
        f"pytest: {pytest_summary}\n"
        f"unique: {before} -> {after} collected={unique_after}\n"
        "ruff: format+check pass\n"
        f"{pyright_receipt}\n"
        "ledger: valid JSON\n"
        "replacement_map: complete for REMOVE and REWRITE\n"
        "integration_matrix: required lanes have covered_by\n"
        "silent_added: none\n"
        "diff_check: pass\n"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
