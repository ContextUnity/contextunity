"""Qualified symbol and callable-contract evidence for split parity."""

from __future__ import annotations

import ast
import copy
import tokenize
from collections import Counter
from io import StringIO

from .split_parity_sources import comments_in_node, normalized_tree


class _QualifiedFunctionVisitor(ast.NodeVisitor):
    """Collect function definitions by their explicit lexical owner path."""

    def __init__(self) -> None:
        self.stack: list[str] = []
        self.functions: dict[str, list[ast.FunctionDef | ast.AsyncFunctionDef]] = {}

    def _visit_function(self, node: ast.FunctionDef | ast.AsyncFunctionDef) -> None:
        path = ".".join((*self.stack, node.name))
        self.functions.setdefault(path, []).append(node)
        self.stack.append(node.name)
        self.generic_visit(node)
        self.stack.pop()

    def visit_FunctionDef(self, node: ast.FunctionDef) -> None:
        self._visit_function(node)

    def visit_AsyncFunctionDef(self, node: ast.AsyncFunctionDef) -> None:
        self._visit_function(node)

    def visit_ClassDef(self, node: ast.ClassDef) -> None:
        self.stack.append(node.name)
        self.generic_visit(node)
        self.stack.pop()


def qualified_functions(source: str) -> dict[str, list[ast.FunctionDef | ast.AsyncFunctionDef]]:
    visitor = _QualifiedFunctionVisitor()
    visitor.visit(ast.parse(source))
    return visitor.functions


def _assignment_target_names(target: ast.expr) -> list[str]:
    if isinstance(target, ast.Name):
        return [target.id]
    if isinstance(target, (ast.Tuple, ast.List)):
        names: list[str] = []
        for item in target.elts:
            names.extend(_assignment_target_names(item))
        return names
    return []


class _QualifiedAssignmentVisitor(ast.NodeVisitor):
    """Collect assignments by lexical owner plus their exact target name."""

    def __init__(self) -> None:
        self.stack: list[str] = []
        self.assignments: dict[str, list[ast.Assign | ast.AnnAssign]] = {}

    def _record(self, node: ast.Assign | ast.AnnAssign) -> None:
        targets = node.targets if isinstance(node, ast.Assign) else [node.target]
        for target in targets:
            for name in _assignment_target_names(target):
                path = ".".join((*self.stack, name))
                self.assignments.setdefault(path, []).append(node)

    def visit_Assign(self, node: ast.Assign) -> None:
        self._record(node)
        self.generic_visit(node)

    def visit_AnnAssign(self, node: ast.AnnAssign) -> None:
        self._record(node)
        self.generic_visit(node)

    def visit_FunctionDef(self, node: ast.FunctionDef) -> None:
        self.stack.append(node.name)
        self.generic_visit(node)
        self.stack.pop()

    def visit_AsyncFunctionDef(self, node: ast.AsyncFunctionDef) -> None:
        self.stack.append(node.name)
        self.generic_visit(node)
        self.stack.pop()

    def visit_ClassDef(self, node: ast.ClassDef) -> None:
        self.stack.append(node.name)
        self.generic_visit(node)
        self.stack.pop()


def qualified_assignments(source: str) -> dict[str, list[ast.Assign | ast.AnnAssign]]:
    visitor = _QualifiedAssignmentVisitor()
    visitor.visit(ast.parse(source))
    return visitor.assignments


def valid_qualified_name(value: str) -> bool:
    return bool(value) and all(part.isidentifier() for part in value.split("."))


def function_contract(node: ast.FunctionDef | ast.AsyncFunctionDef) -> str:
    """Describe the callable surface while deliberately excluding its body."""
    return _function_contract_with_decorators(
        node,
        ast.dump(
            ast.List(elts=node.decorator_list, ctx=ast.Load()),
            include_attributes=False,
        ),
    )


def _function_contract_with_decorators(
    node: ast.FunctionDef | ast.AsyncFunctionDef,
    decorators: str,
) -> str:
    return "\n".join(
        (
            ast.dump(node.args, include_attributes=False),
            decorators,
            ast.dump(node.returns or ast.Constant(value=None), include_attributes=False),
            repr(ast.get_docstring(node, clean=False)),
            str(isinstance(node, ast.AsyncFunctionDef)),
        )
    )


def function_contract_with_decorator_literal(
    node: ast.FunctionDef | ast.AsyncFunctionDef,
    old_literal: str,
    new_literal: str,
) -> str:
    """Normalize one approved substring only inside decorator string constants."""
    decorators = copy.deepcopy(node.decorator_list)
    for decorator in decorators:
        for child in ast.walk(decorator):
            if isinstance(child, ast.Constant) and isinstance(child.value, str):
                child.value = child.value.replace(old_literal, new_literal)
    return _function_contract_with_decorators(
        node,
        ast.dump(ast.List(elts=decorators, ctx=ast.Load()), include_attributes=False),
    )


def approved_function_contract(
    node: ast.FunctionDef | ast.AsyncFunctionDef,
    name: str,
    decorator_literals: dict[str, tuple[str, str]],
) -> str:
    """Return the callable contract with its exact approved decorator normalization."""
    literals = decorator_literals.get(name)
    if literals is None:
        return function_contract(node)
    return function_contract_with_decorator_literal(node, literals[0], literals[1])


def _decorator_literal_count(
    node: ast.FunctionDef | ast.AsyncFunctionDef,
    literal: str,
) -> int:
    return sum(
        child.value.count(literal)
        for decorator in node.decorator_list
        for child in ast.walk(decorator)
        if isinstance(child, ast.Constant) and isinstance(child.value, str)
    )


def validate_decorator_literal_approvals(
    specifications: list[str],
    old_functions: dict[str, list[ast.FunctionDef | ast.AsyncFunctionDef]],
    new_functions: dict[str, list[ast.FunctionDef | ast.AsyncFunctionDef]],
) -> tuple[dict[str, tuple[str, str]], list[str]]:
    """Validate exact one-for-one decorator string substitutions."""
    approved: dict[str, tuple[str, str]] = {}
    failures: list[str] = []
    for specification in specifications:
        name, separator, literals = specification.partition(":")
        old_literal, replacement, new_literal = literals.partition("=")
        if separator != ":" or replacement != "=":
            failures.append(f"approved decorator literal must use FUNCTION:OLD=NEW: {specification}")
            continue
        if not valid_qualified_name(name) or not old_literal or not new_literal:
            failures.append(
                f"approved decorator literal requires an exact function and non-empty literals: {specification}"
            )
            continue
        if old_literal == new_literal:
            failures.append(f"approved decorator literal old and new values must differ: {name}")
            continue
        if name in approved:
            failures.append(f"approved decorator literal may be declared only once per function: {name}")
            continue
        old_candidates = old_functions.get(name, [])
        new_candidates = new_functions.get(name, [])
        if len(old_candidates) != 1 or len(new_candidates) != 1:
            failures.append(
                f"approved decorator literal function must exist exactly once before and after: "
                f"{name} ({len(old_candidates)} before, {len(new_candidates)} after)"
            )
            continue
        old_node = old_candidates[0]
        new_node = new_candidates[0]
        counts = (
            _decorator_literal_count(old_node, old_literal),
            _decorator_literal_count(old_node, new_literal),
            _decorator_literal_count(new_node, old_literal),
            _decorator_literal_count(new_node, new_literal),
        )
        if counts != (1, 0, 0, 1):
            failures.append(
                f"approved decorator literal requires one old only before and one new only after: "
                f"{name} ({', '.join(str(count) for count in counts)})"
            )
            continue
        if function_contract_with_decorator_literal(old_node, old_literal, new_literal) != function_contract(new_node):
            failures.append(f"approved decorator literal changed other decorator or callable syntax: {name}")
            continue
        approved[name] = (old_literal, new_literal)
    return approved, failures


def typed_signature_contract(node: ast.FunctionDef | ast.AsyncFunctionDef) -> str:
    """Pin every callable property except parameter annotations and defaults."""
    arguments = node.args
    parameter_shape = ast.Tuple(
        elts=[
            ast.List(
                elts=[ast.Constant(argument.arg) for argument in arguments.posonlyargs],
                ctx=ast.Load(),
            ),
            ast.List(
                elts=[ast.Constant(argument.arg) for argument in arguments.args],
                ctx=ast.Load(),
            ),
            ast.Constant(arguments.vararg.arg if arguments.vararg else None),
            ast.List(
                elts=[ast.Constant(argument.arg) for argument in arguments.kwonlyargs],
                ctx=ast.Load(),
            ),
            ast.Constant(arguments.kwarg.arg if arguments.kwarg else None),
        ],
        ctx=ast.Load(),
    )
    return ast.dump(
        ast.Tuple(
            elts=[
                ast.Constant(value=node.name),
                ast.Constant(value=isinstance(node, ast.AsyncFunctionDef)),
                parameter_shape,
                ast.List(elts=node.decorator_list, ctx=ast.Load()),
                node.returns or ast.Constant(value=None),
                ast.Constant(value=ast.get_docstring(node, clean=False)),
            ],
            ctx=ast.Load(),
        ),
        include_attributes=False,
    )


def normalized_function_dump(
    source: str,
    qualified_name: str,
) -> str:
    functions = qualified_functions_from_tree(normalized_tree(source, {qualified_name}))
    return ast.dump(functions[qualified_name][0], include_attributes=False)


def qualified_functions_from_tree(
    tree: ast.AST,
) -> dict[str, list[ast.FunctionDef | ast.AsyncFunctionDef]]:
    visitor = _QualifiedFunctionVisitor()
    visitor.visit(tree)
    return visitor.functions


def removed_approved_ignore_count(
    old_source: str,
    old_node: ast.FunctionDef | ast.AsyncFunctionDef,
    new_source: str,
    new_node: ast.FunctionDef | ast.AsyncFunctionDef,
) -> int:
    marker = "# type: ignore[arg-type]"
    old_tokens = [
        token
        for token in tokenize.generate_tokens(StringIO(old_source).readline)
        if token.type == tokenize.COMMENT
        and token.string == marker
        and old_node.lineno <= token.start[0] <= (old_node.end_lineno or old_node.lineno)
    ]
    new_count = comments_in_node(new_source, new_node)[marker]
    removed = max(0, len(old_tokens) - new_count)
    if not removed:
        return 0
    call_lines = {
        line
        for call in ast.walk(old_node)
        if isinstance(call, ast.Call)
        for line in range(call.lineno, (call.end_lineno or call.lineno) + 1)
    }
    return sum(token.start[0] in call_lines for token in old_tokens[:removed])


def composition_invariants(
    node: ast.FunctionDef | ast.AsyncFunctionDef,
) -> Counter[str]:
    """Keep direct behavioral statements outside the allowed composition seam."""
    allowed = (
        ast.FunctionDef,
        ast.AsyncFunctionDef,
        ast.Assign,
        ast.AnnAssign,
        ast.Import,
        ast.ImportFrom,
        ast.Return,
    )
    invariants: Counter[str] = Counter()
    for statement in node.body:
        if isinstance(statement, ast.Expr) and isinstance(statement.value, ast.Constant):
            if isinstance(statement.value.value, str):
                continue
        if not isinstance(statement, allowed):
            invariants[ast.dump(statement, include_attributes=False)] += 1
    return invariants


def describe_missing(label: str, missing: Counter[str]) -> list[str]:
    if not missing:
        return []
    return [f"{label}: {sum(missing.values())} old item(s) missing or rewritten"]
