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
from typing import TypeGuard

REPO_ROOT = Path(__file__).resolve().parents[1]
EVIDENCE_ROOT_ENV = "ACDD_TEST_REFACTOR_EVIDENCE_ROOT"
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


def is_object_dict(value: object) -> TypeGuard[dict[str, object]]:
    return isinstance(value, dict)


def is_object_list(value: object) -> TypeGuard[list[object]]:
    return isinstance(value, list)


def is_within(path: Path, root: Path) -> bool:
    """Return whether a resolved path is equal to or below a resolved root."""
    try:
        path.relative_to(root)
    except ValueError:
        return False
    return True


def external_evidence_root() -> Path | str:
    """Resolve the admitted external evidence root without exposing its value."""
    configured = os.environ.get(EVIDENCE_ROOT_ENV)
    if not configured:
        return f"{EVIDENCE_ROOT_ENV} must name the admitted external evidence root"
    try:
        candidate = Path(configured).expanduser()
    except RuntimeError:
        return f"{EVIDENCE_ROOT_ENV} must be an absolute path outside the repository"
    if not candidate.is_absolute():
        return f"{EVIDENCE_ROOT_ENV} must be an absolute path outside the repository"
    try:
        root = candidate.resolve(strict=True)
    except OSError:
        return f"{EVIDENCE_ROOT_ENV} must name an existing directory outside the repository"
    if not root.is_dir():
        return f"{EVIDENCE_ROOT_ENV} must name a directory outside the repository"
    repo_root = REPO_ROOT.resolve()
    if is_within(root, repo_root) or is_within(repo_root, root):
        return f"{EVIDENCE_ROOT_ENV} must name a directory external to the repository"
    return root


def external_ledger_path(ledger: Path, root: Path) -> Path | str:
    """Require an absolute ledger located under the admitted evidence root."""
    if not ledger.is_absolute():
        return "--ledger must be an absolute path below the admitted external evidence root"
    resolved = ledger.resolve(strict=False)
    if is_within(resolved, REPO_ROOT.resolve()):
        return "--ledger must be external to the repository"
    try:
        resolved.relative_to(root)
    except ValueError:
        return "--ledger must be located below the admitted external evidence root"
    return resolved


def external_owner_before_path(owner_before: Path, root: Path) -> Path | str:
    """Require an existing absolute owner baseline below the evidence root."""
    if not owner_before.is_absolute():
        return "--owner-before must be an existing absolute file below the admitted external evidence root"
    try:
        resolved = owner_before.resolve(strict=True)
    except OSError:
        return "--owner-before must be an existing readable file below the admitted external evidence root"
    if not resolved.is_file():
        return "--owner-before must be an existing readable file below the admitted external evidence root"
    if is_within(resolved, REPO_ROOT.resolve()):
        return "--owner-before must be external to the repository"
    try:
        resolved.relative_to(root)
    except ValueError:
        return "--owner-before must be located below the admitted external evidence root"
    return resolved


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


def _is_private_name(name: str) -> bool:
    """Recognize single-underscore names while excluding dunder names."""
    return name.startswith("_") and not name.startswith("__")


def _is_private_module_path(module: str) -> bool:
    """Recognize literal module paths containing a non-dunder private segment."""
    return any(_is_private_name(segment) for segment in module.split("."))


class _PyrightWorkaroundVisitor(ast.NodeVisitor):
    def __init__(self, path: Path, local_classes: set[str]) -> None:
        self.path = path
        self.local_classes = local_classes
        self.hits: list[str] = []
        self._imported_subclass = False
        self._importlib_names: set[str] = {"importlib"}
        self._import_module_names: set[str] = set()

    def run(self, tree: ast.AST) -> list[str]:
        for candidate in ast.walk(tree):
            if isinstance(candidate, ast.Import):
                for alias in candidate.names:
                    if alias.name == "importlib":
                        self._importlib_names.add(alias.asname or alias.name)
            elif isinstance(candidate, ast.ImportFrom) and candidate.module == "importlib":
                for alias in candidate.names:
                    if alias.name == "import_module":
                        self._import_module_names.add(alias.asname or alias.name)
        self.visit(tree)
        return self.hits

    def _is_import_module_call(self, node: ast.Call) -> bool:
        function = node.func
        if isinstance(function, ast.Name):
            return function.id in self._import_module_names
        return (
            isinstance(function, ast.Attribute)
            and function.attr == "import_module"
            and isinstance(function.value, ast.Name)
            and function.value.id in self._importlib_names
        )

    def _loc(self, node: ast.AST, message: str) -> None:
        self.hits.append(f"{self.path}:{getattr(node, 'lineno', 0)}: {message}")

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
            if isinstance(key, ast.Constant) and isinstance(key.value, str) and _is_private_name(key.value):
                self._loc(node, f"{name}(..., {key.value!r}) reaches a private name")
        if self._is_import_module_call(node) and node.args:
            module = node.args[0]
            if (
                isinstance(module, ast.Constant)
                and isinstance(module.value, str)
                and _is_private_module_path(module.value)
            ):
                self._loc(node, f"import_module({module.value!r}) reaches a private module")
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


def load_ledger(path: Path) -> dict[str, object] | str:
    try:
        text = path.read_text(encoding="utf-8")
    except OSError:
        return "ledger is unreadable under the admitted external evidence root"
    for marker in TRUNCATION_MARKERS:
        if marker in text:
            return (
                f"ledger contains a truncated tool dump ({marker!r}); "
                "rewrite complete JSON with json.dumps / apply_patch, never paste ctx_read output"
            )
    try:
        payload = json.loads(text)
    except json.JSONDecodeError:
        return "ledger is invalid JSON"
    if not is_object_dict(payload):
        return "ledger must be a JSON object"
    return payload


def map_rows(replacement_map: object) -> list[dict[str, str]]:
    rows: list[dict[str, str]] = []
    if is_object_dict(replacement_map):
        for old, value in replacement_map.items():
            if is_object_dict(value):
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
    if not is_object_list(replacement_map):
        return rows
    for row in replacement_map:
        if is_object_dict(row):
            dims = row.get("dimensions") or row.get("dimension") or row.get("preserved")
            rows.append(
                {
                    "old": str(row.get("old")),
                    "retained": str(row.get("retained") or row.get("new") or ""),
                    "dimensions": str(dims or ""),
                }
            )
    return rows


def is_full_nodeid(ident: str) -> bool:
    path, separator, test_name = ident.partition("::")
    return bool(separator and path.endswith(".py") and test_name and "::" not in path)


def added_count_errors(before: int, after: int, added: object) -> list[str]:
    if not is_object_list(added):
        return ["counts.added must be a list of rows"]
    errors: list[str] = []
    named_dimensions = 0
    for index, row in enumerate(added, start=1):
        if not is_object_dict(row):
            errors.append(f"added row {index} must be an object")
            continue
        ident = str(row.get("id") or row.get("test") or row.get("nodeid") or "").strip()
        dimensions = str(row.get("dimensions") or row.get("dimension") or "").strip()
        if not is_full_nodeid(ident):
            errors.append(f"added row {index} id is not a full nodeid: {ident!r}")
        if not dimensions:
            errors.append(f"added row {index} missing named dimensions")
        if is_full_nodeid(ident) and dimensions:
            named_dimensions += 1
    if after > before and after - before > named_dimensions:
        errors.append(f"unique rose {before} -> {after} but only {named_dimensions} added rows name unique dimensions")
    return errors


def added_ids(added: object) -> set[str]:
    if not is_object_list(added):
        return set()
    return {
        str(row.get("id") or row.get("test") or row.get("nodeid") or "").strip()
        for row in added
        if is_object_dict(row)
        and is_full_nodeid(str(row.get("id") or row.get("test") or row.get("nodeid") or "").strip())
        and str(row.get("dimensions") or row.get("dimension") or "").strip()
    }


def classified_ids(ledger: dict[str, object], *labels: str) -> list[str]:
    found: list[str] = []
    wanted = {label.lower() for label in labels}

    def matches(text: str) -> bool:
        token = text.split()[0].lower().replace("_", "-")
        return token in wanted or text.lower() in wanted

    baseline_rows = ledger.get("baseline_rows")
    for row in baseline_rows if is_object_list(baseline_rows) else []:
        if is_object_dict(row) and matches(str(row.get("classification", ""))):
            found.append(str(row.get("id") or ""))
    tests = ledger.get("tests")
    for row in tests if is_object_list(tests) else []:
        if is_object_dict(row) and matches(str(row.get("classification", ""))):
            found.append(str(row.get("id") or ""))
    per_test_lineage = ledger.get("per_test_lineage")
    for row in per_test_lineage if is_object_list(per_test_lineage) else []:
        if is_object_dict(row) and matches(str(row.get("verdict", ""))):
            found.append(str(row.get("baseline_id") or row.get("id") or ""))
    inventory = ledger.get("inventory")
    if is_object_dict(inventory):
        for label in labels:
            bucket = inventory.get(label)
            if is_object_list(bucket):
                found.extend(str(item) for item in bucket)
    classifications = ledger.get("classifications")
    if is_object_dict(classifications):
        for key, bucket in classifications.items():
            if matches(str(key)) and is_object_list(bucket):
                found.extend(str(item) for item in bucket)
    return [item for item in found if item]


def canonical_baseline_ids(ledger: dict[str, object], *labels: str) -> set[str]:
    wanted = {label.lower() for label in labels}

    def matches(label: object) -> bool:
        text = str(label).lower().replace("_", "-")
        return text in wanted or text.split()[0] in wanted

    baseline_rows = ledger.get("baseline_rows")
    if is_object_list(baseline_rows):
        return {
            str(row.get("id") or "").strip()
            for row in baseline_rows
            if is_object_dict(row) and matches(row.get("classification") or "")
        }
    classifications = ledger.get("classifications")
    if is_object_dict(classifications):
        return {
            str(ident).strip()
            for label, values in classifications.items()
            if matches(label) and is_object_list(values)
            for ident in values
        }
    return set(classified_ids(ledger, *labels))


def ledger_count(counts: dict[str, object], lineage: dict[str, object], name: str) -> object | None:
    aliases = (name, f"{name}_count")
    for source in (counts, lineage):
        for key in aliases:
            if key in source and source[key] is not None:
                return source[key]
    return None


def json_int(value: object) -> int:
    """Accept only nonnegative JSON integers."""
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        raise ValueError("expected a nonnegative JSON integer")
    return value


def unique_ids(collect_text: str) -> set[str]:
    ids: set[str] = set()
    for line in collect_text.splitlines():
        line = line.strip()
        if "::" in line and not line.startswith("="):
            ids.add(line.rsplit("[", 1)[0] if line.endswith("]") else line)
    return ids


def parse_pyright_summary(pyright_text: str) -> tuple[int, int, int] | str:
    """Parse a strict BasedPyright JSON summary or return its existing error."""
    brace = pyright_text.find("{")
    if brace < 0:
        return "basedpyright JSON unreadable"
    try:
        parsed = json.loads(pyright_text[brace:])
        if not is_object_dict(parsed):
            raise TypeError("summary root is not an object")
        summary = parsed.get("summary")
        if not is_object_dict(summary):
            raise TypeError("summary is not an object")
        return (
            json_int(summary.get("filesAnalyzed")),
            json_int(summary.get("errorCount")),
            json_int(summary.get("warningCount")),
        )
    except (json.JSONDecodeError, TypeError, ValueError):
        return "basedpyright JSON unreadable"


def unique_count(collect_text: str) -> int:
    return len(unique_ids(collect_text))


def integration_matrix_errors(matrix: object) -> list[str]:
    if not is_object_dict(matrix) or not matrix:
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
        if is_object_list(obj):
            for index, item in enumerate(obj):
                walk(item, f"{path}[{index}]")
            return
        if not is_object_dict(obj):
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
        if ident in lineage:
            continue
        unexplained.append(ident)
    if unexplained:
        return [
            "new unique IDs are not baseline lineage, replacement retained, or added rows:\n" + "\n".join(unexplained)
        ]
    return []


def owner_argument_errors(owner_collect: list[Path], owner_before: list[Path]) -> list[str]:
    if bool(owner_collect) != bool(owner_before):
        return ["--owner-collect and --owner-before must be supplied together"]
    if owner_collect and len(owner_before) != 1:
        return ["--owner-collect requires exactly one --owner-before"]
    return []


def lineage_errors(
    *,
    baseline: set[str],
    after: set[str],
    rows: list[dict[str, str]],
    required_olds: set[str],
    added: set[str],
) -> list[str]:
    errors: list[str] = []
    old_counts: dict[str, int] = {}
    retained_by_old: dict[str, str] = {}
    for row in rows:
        old = row["old"]
        retained = row["retained"]
        old_counts[old] = old_counts.get(old, 0) + 1
        retained_by_old[old] = retained
    for old, count in sorted(old_counts.items()):
        if count > 1:
            errors.append(f"replacement_map duplicate old ID: {old}")
    for old in sorted(retained_by_old):
        if not is_full_nodeid(old):
            errors.append(f"replacement_map old ID is not a full nodeid: {old!r}")
        elif old not in baseline:
            errors.append(f"replacement_map old ID is not a baseline ID: {old}")
        if old not in required_olds:
            errors.append(f"replacement_map old ID is not classified REMOVE or REWRITE: {old}")
        retained = retained_by_old[old]
        if not is_full_nodeid(retained):
            errors.append(f"replacement_map missing retained ID: {old}")
    for old in sorted(required_olds - set(retained_by_old)):
        errors.append(f"replacement_map missing REMOVE/REWRITE ID: {old}")
    for old in sorted(required_olds & set(retained_by_old)):
        retained = retained_by_old[old]
        if old in after:
            errors.append(f"replacement old ID remains collected: {old}")
        if is_full_nodeid(retained) and retained not in after:
            errors.append(f"replacement retained ID is not collected: {retained}")

    valid_retained = {
        retained_by_old[old] for old in required_olds & set(retained_by_old) if is_full_nodeid(retained_by_old[old])
    }
    expected = (baseline - required_olds) | valid_retained | added
    unexpected = sorted(after - expected)
    missing = sorted(expected - after)
    if unexpected or missing:
        parts: list[str] = []
        if unexpected:
            parts.append("unexpected: " + ", ".join(unexpected))
        if missing:
            parts.append("missing: " + ", ".join(missing))
        errors.append("collected unique IDs do not exactly match baseline lineage:\n" + "\n".join(parts))
    return errors


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--ledger", required=True, type=Path)
    parser.add_argument("--python-path", action="append", default=[], type=Path)
    parser.add_argument("--pytest-target", action="append", default=[], type=Path)
    parser.add_argument(
        "--owner-collect",
        action="append",
        default=[],
        type=Path,
        help="Optional owner suite path (repeatable); coordinator collect-only vs --owner-before",
    )
    parser.add_argument(
        "--owner-before",
        action="append",
        default=[],
        type=Path,
        help="Deparameterized unique IDs frozen at owner entry",
    )
    args = parser.parse_args()

    owner_args = owner_argument_errors(args.owner_collect, args.owner_before)
    if owner_args:
        return fail(owner_args[0])

    evidence_root = external_evidence_root()
    if isinstance(evidence_root, str):
        return fail(evidence_root)
    owner_before_path: Path | None = None
    if args.owner_before:
        owner_before = external_owner_before_path(args.owner_before[0], evidence_root)
        if isinstance(owner_before, str):
            return fail(owner_before)
        owner_before_path = owner_before
    python_paths = [(REPO_ROOT / path).resolve() if not path.is_absolute() else path for path in args.python_path]
    pytest_targets = [str(path) for path in args.pytest_target]
    ledger_path = external_ledger_path(args.ledger, evidence_root)
    if isinstance(ledger_path, str):
        return fail(ledger_path)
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
        summary = parse_pyright_summary(pyright_text)
        if isinstance(summary, str):
            return fail(summary, pyright)
        analyzed, errors, warnings = summary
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
        for pytest_target in pytest_targets:
            collect = run(
                [
                    "uv",
                    "run",
                    "--all-packages",
                    "pytest",
                    pytest_target,
                    "--collect-only",
                    "-q",
                    "--override-ini",
                    PYTEST_OVERRIDE,
                ]
            )
            if collect.returncode != 0:
                return fail("pytest collect failed", collect)
            collected.update(unique_ids(collect.stdout + collect.stderr))
        unique_after = len(collected)
    counts_value = ledger.get("counts")
    counts = counts_value if is_object_dict(counts_value) else {}
    lineage_value = ledger.get("lineage")
    lineage = lineage_value if is_object_dict(lineage_value) else {}
    before = ledger_count(counts, lineage, "before_unique")
    after = ledger_count(counts, lineage, "after_unique")
    added = counts.get("added", [])
    if before is not None and after is not None:
        try:
            added_errors = added_count_errors(json_int(before), json_int(after), added)
        except (TypeError, ValueError):
            return fail(f"unique counts must be integers: {before!r} -> {after!r}")
        if added_errors:
            return fail("counts.added:\n" + "\n".join(added_errors))
    added_set = added_ids(added)
    if unique_after is not None and after is not None and unique_after != json_int(after):
        return fail(f"ledger after_unique {after} != collected unique {unique_after}")
    if before is not None and after is not None and json_int(after) > json_int(before) and not added_set:
        return fail(f"unique rose {before} -> {after} without added rows naming new dimensions")

    replacement_map = ledger.get("replacement_map")
    if not is_object_dict(replacement_map) and not is_object_list(replacement_map):
        return fail("replacement_map must be an object or list")
    rows = map_rows(replacement_map)
    incomplete_dims = [row["old"] for row in rows if row["old"] and not row["dimensions"].strip()]
    if incomplete_dims:
        return fail("replacement_map rows missing preserved dimensions:\n" + "\n".join(incomplete_dims))

    required_olds = canonical_baseline_ids(ledger, "REMOVE", "REWRITE")
    baseline = canonical_baseline_ids(ledger, "KEEP", "REWRITE", "REMOVE", "UNCERTAIN")
    invalid_baseline = sorted(ident for ident in baseline if not is_full_nodeid(ident))
    if invalid_baseline:
        return fail("baseline contains non-full nodeids:\n" + "\n".join(invalid_baseline))
    if collected:
        lineage = lineage_errors(
            baseline=baseline,
            after=collected,
            rows=rows,
            required_olds=required_olds,
            added=added_set,
        )
        if lineage:
            return fail("replacement_map:\n" + "\n".join(lineage))
    elif required_olds:
        return fail("REMOVE/REWRITE lineage requires --pytest-target collection")

    matrix_errors = integration_matrix_errors(ledger.get("integration_matrix"))
    if matrix_errors:
        return fail("integration_matrix:\n" + "\n".join(matrix_errors))

    if str(ledger.get("status") or "").lower() == "closed" and classified_ids(ledger, "UNCERTAIN"):
        return fail("status=closed is illegal while UNCERTAIN rows remain")

    if args.owner_collect:
        owner_targets = [str(path) for path in args.owner_collect]
        owner_ids: set[str] = set()
        for owner_target in owner_targets:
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
            owner_ids.update(unique_ids(owner_collect.stdout + owner_collect.stderr))
        assert owner_before_path is not None
        try:
            before_text = owner_before_path.read_text(encoding="utf-8")
        except OSError:
            return fail("owner baseline is unreadable under the admitted external evidence root")
        before_ids = unique_ids(before_text)
        invalid_owner_before = sorted(ident for ident in before_ids if not is_full_nodeid(ident))
        if invalid_owner_before:
            return fail("owner baseline contains non-full nodeids:\n" + "\n".join(invalid_owner_before))
        owner_lineage = lineage_errors(
            baseline=before_ids,
            after=owner_ids,
            rows=rows,
            required_olds=required_olds,
            added=added_set,
        )
        if owner_lineage:
            owner_scope = owner_targets[0] if len(owner_targets) == 1 else ", ".join(owner_targets)
            return fail(f"owner lineage ({owner_scope}):\n" + "\n".join(owner_lineage))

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
