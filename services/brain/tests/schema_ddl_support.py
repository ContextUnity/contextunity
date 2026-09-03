"""Typed projections for canonical PostgreSQL DDL assertions."""

from __future__ import annotations

import re
from dataclasses import dataclass


@dataclass(frozen=True)
class GrantAuthority:
    table: str
    role: str
    privileges: frozenset[str]
    update_columns: tuple[str, ...] = ()


@dataclass(frozen=True)
class PolicyAuthority:
    table: str
    name: str
    command: str
    permissive: str
    using: str
    with_check: str


@dataclass(frozen=True)
class RlsAuthorityProjection:
    policies: frozenset[PolicyAuthority]
    grants: frozenset[GrantAuthority]


_POLICY_PATTERN = re.compile(
    r"CREATE POLICY (?P<name>\w+) ON (?P<table>\w+)\s+(?P<body>.*?);", re.DOTALL
)
_GRANT_PATTERN = re.compile(
    r"GRANT (?P<privileges>[A-Z, ]+?)(?: \((?P<columns>[\w,\s]+)\))? "
    r"ON (?P<table>\w+) TO (?P<role>\w+);"
)
_AUTHORITY_GRANT_PATTERN = re.compile(r"\bGRANT\b[^;]*\bON\s+(?!SCHEMA\b)[^;]*;", re.DOTALL)
_AUTHORITY_POLICY_PATTERN = re.compile(r"\bCREATE POLICY\b.*?;", re.DOTALL)


def _normalize(value: str) -> str:
    return " ".join(value.split()).replace("( ", "(").replace(" )", ")")


def _parenthesized_expression(authority: str) -> tuple[str, str]:
    assert authority.startswith("(")
    depth = 0
    for index, character in enumerate(authority):
        if character == "(":
            depth += 1
        elif character == ")":
            depth -= 1
            if depth == 0:
                return authority[1:index], authority[index + 1 :].lstrip()
    raise AssertionError("unclosed policy expression")


def _policy_expression(authority: str) -> tuple[str, str]:
    remaining = authority.strip()
    using = ""
    with_check = ""
    if remaining.startswith("USING "):
        using, remaining = _parenthesized_expression(remaining.removeprefix("USING "))
    if remaining.startswith("WITH CHECK "):
        with_check, remaining = _parenthesized_expression(remaining.removeprefix("WITH CHECK "))
    assert not remaining, remaining
    return using, with_check


def _parse_policy_body(body: str) -> tuple[str, str, str]:
    normalized = body.strip()
    permissive = "PERMISSIVE"
    parts = normalized.split(maxsplit=2)
    if parts[:2] == ["AS", "RESTRICTIVE"]:
        permissive = "RESTRICTIVE"
        assert len(parts) == 3
        normalized = parts[2]
    command = "ALL"
    if normalized.startswith("FOR "):
        parts = normalized.split(maxsplit=2)
        assert len(parts) == 3
        _, command, normalized = parts
    return command, permissive, normalized


def project_rls_authority(sql: str) -> RlsAuthorityProjection:
    policies: set[PolicyAuthority] = set()
    grants: dict[tuple[str, str], tuple[set[str], set[str]]] = {}
    for statement in _AUTHORITY_POLICY_PATTERN.findall(sql):
        match = _POLICY_PATTERN.fullmatch(statement)
        assert match is not None, statement
        command, permissive, authority = _parse_policy_body(match["body"])
        using, with_check = _policy_expression(authority)
        policies.add(
            PolicyAuthority(
                table=match["table"],
                name=match["name"],
                command=command,
                permissive=permissive,
                using=_normalize(using),
                with_check=_normalize(with_check),
            )
        )
    for statement in _AUTHORITY_GRANT_PATTERN.findall(sql):
        match = _GRANT_PATTERN.fullmatch(statement)
        assert match is not None, statement
        privileges, columns = grants.setdefault((match["table"], match["role"]), (set(), set()))
        privileges.update(privilege.strip() for privilege in match["privileges"].split(","))
        if match["columns"]:
            columns.update(column.strip() for column in match["columns"].split(","))
    return RlsAuthorityProjection(
        policies=frozenset(policies),
        grants=frozenset(
            GrantAuthority(table, role, frozenset(privileges), tuple(sorted(columns)))
            for (table, role), (privileges, columns) in grants.items()
        ),
    )


def assert_rls_authority(sql: str, expected: RlsAuthorityProjection) -> None:
    actual = project_rls_authority(sql)
    assert actual.policies == expected.policies, (
        f"unexpected={actual.policies - expected.policies}; "
        f"missing={expected.policies - actual.policies}"
    )
    assert actual.grants == expected.grants, (
        f"unexpected={actual.grants - expected.grants}; missing={expected.grants - actual.grants}"
    )
