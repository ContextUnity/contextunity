"""Source loading and normalized AST evidence for split parity."""

from __future__ import annotations

import ast
import subprocess
import tokenize
from collections import Counter
from io import StringIO
from pathlib import Path


def git_source(root: Path, revision: str, path: Path) -> str:
    result = subprocess.run(
        ["git", "show", f"{revision}:{path.as_posix()}"],
        cwd=root,
        check=True,
        capture_output=True,
        text=True,
    )
    return result.stdout


def resolve_target_paths(root: Path, targets: list[Path]) -> list[Path]:
    paths: list[Path] = []
    for target in targets:
        absolute = root / target
        if absolute.is_dir():
            paths.extend(sorted(path for path in absolute.rglob("*.py") if path.is_file()))
        elif absolute.is_file():
            paths.append(absolute)
        else:
            raise FileNotFoundError(f"split target does not exist: {target}")
    return paths


def revision_target_sources(
    root: Path,
    revision: str,
    targets: list[Path],
) -> list[tuple[Path, str]]:
    """Read target files from one immutable git revision."""
    sources: list[tuple[Path, str]] = []
    for target in targets:
        kind = subprocess.run(
            ["git", "cat-file", "-t", f"{revision}:{target.as_posix()}"],
            cwd=root,
            check=False,
            capture_output=True,
            text=True,
        )
        if kind.returncode != 0:
            raise FileNotFoundError(f"split target does not exist at {revision}: {target}")
        object_kind = kind.stdout.strip()
        if object_kind == "blob":
            paths = [target]
        elif object_kind == "tree":
            listing = subprocess.run(
                [
                    "git",
                    "ls-tree",
                    "-r",
                    "--name-only",
                    revision,
                    "--",
                    target.as_posix(),
                ],
                cwd=root,
                check=True,
                capture_output=True,
                text=True,
            )
            paths = [Path(line) for line in listing.stdout.splitlines() if line.endswith(".py")]
        else:
            raise ValueError(f"unsupported git object for split target {target}: {object_kind}")
        sources.extend((path, git_source(root, revision, path)) for path in paths)
    return sources


class _SignatureNormalizer(ast.NodeTransformer):
    """Normalize only explicitly approved parameter typing surfaces."""

    def __init__(self, approved: set[str]) -> None:
        self.approved = approved
        self.stack: list[str] = []

    def _normalize_function(
        self,
        node: ast.FunctionDef | ast.AsyncFunctionDef,
    ) -> None:
        path = ".".join((*self.stack, node.name))
        self.stack.append(node.name)
        self.generic_visit(node)
        self.stack.pop()
        if path in self.approved:
            arguments = node.args
            for argument in (
                *arguments.posonlyargs,
                *arguments.args,
                *arguments.kwonlyargs,
            ):
                argument.annotation = None
                argument.type_comment = None
            if arguments.vararg is not None:
                arguments.vararg.annotation = None
                arguments.vararg.type_comment = None
            if arguments.kwarg is not None:
                arguments.kwarg.annotation = None
                arguments.kwarg.type_comment = None
            arguments.defaults = [ast.Constant(value="<approved-default>") for _ in arguments.defaults]
            arguments.kw_defaults = [
                None if default is None else ast.Constant(value="<approved-default>")
                for default in arguments.kw_defaults
            ]

    def visit_FunctionDef(self, node: ast.FunctionDef) -> ast.FunctionDef:
        self._normalize_function(node)
        return node

    def visit_AsyncFunctionDef(self, node: ast.AsyncFunctionDef) -> ast.AsyncFunctionDef:
        self._normalize_function(node)
        return node

    def visit_ClassDef(self, node: ast.ClassDef) -> ast.ClassDef:
        self.stack.append(node.name)
        self.generic_visit(node)
        self.stack.pop()
        return node


def normalized_tree(source: str, approved_signatures: set[str]) -> ast.Module:
    tree = ast.parse(source)
    return _SignatureNormalizer(approved_signatures).visit(tree)


def ast_evidence(
    source: str,
    approved_signatures: set[str] | None = None,
) -> tuple[Counter[str], Counter[str], Counter[str]]:
    tree = normalized_tree(source, approved_signatures or set())
    bodies: Counter[str] = Counter()
    assignments: Counter[str] = Counter()
    docstrings: Counter[str] = Counter()
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            bodies[ast.dump(node, include_attributes=False)] += 1
        elif isinstance(node, (ast.Assign, ast.AnnAssign)):
            assignments[ast.dump(node, include_attributes=False)] += 1
        if isinstance(node, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
            docstring = ast.get_docstring(node, clean=False)
            if docstring:
                docstrings[docstring] += 1
    return bodies, assignments, docstrings


def comments(source: str) -> Counter[str]:
    return Counter(
        token.string for token in tokenize.generate_tokens(StringIO(source).readline) if token.type == tokenize.COMMENT
    )


def comments_in_node(
    source: str,
    node: ast.AST,
) -> Counter[str]:
    start = getattr(node, "lineno", 0)
    end = getattr(node, "end_lineno", start)
    return Counter(
        token.string
        for token in tokenize.generate_tokens(StringIO(source).readline)
        if token.type == tokenize.COMMENT and start <= token.start[0] <= end
    )


def nested_functions(
    node: ast.FunctionDef | ast.AsyncFunctionDef,
) -> list[ast.FunctionDef | ast.AsyncFunctionDef]:
    return [
        child
        for child in ast.walk(node)
        if child is not node and isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef))
    ]


def public_symbols(source: str) -> set[str]:
    tree = ast.parse(source)
    symbols: set[str] = set()
    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            if not node.name.startswith("_"):
                symbols.add(node.name)
        elif isinstance(node, (ast.Assign, ast.AnnAssign)):
            targets = node.targets if isinstance(node, ast.Assign) else [node.target]
            for target in targets:
                if isinstance(target, ast.Name) and not target.id.startswith("_"):
                    symbols.add(target.id)
    return symbols


def module_symbols(source: str) -> set[str]:
    """Return every symbol defined or assigned directly by the module."""
    tree = ast.parse(source)
    symbols: set[str] = set()
    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            symbols.add(node.name)
        elif isinstance(node, (ast.Assign, ast.AnnAssign)):
            targets = node.targets if isinstance(node, ast.Assign) else [node.target]
            for target in targets:
                if isinstance(target, ast.Name):
                    symbols.add(target.id)
    return symbols


def collect_available_symbols(source: str) -> set[str]:
    tree = ast.parse(source)
    symbols = module_symbols(source)
    for node in tree.body:
        if isinstance(node, ast.ImportFrom):
            for alias in node.names:
                name = alias.asname or alias.name
                symbols.add(name)
        elif isinstance(node, ast.Import):
            for alias in node.names:
                name = alias.asname or alias.name.split(".", 1)[0]
                symbols.add(name)
    return symbols


def top_level_functions(source: str) -> dict[str, ast.FunctionDef | ast.AsyncFunctionDef]:
    tree = ast.parse(source)
    return {node.name: node for node in tree.body if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))}
