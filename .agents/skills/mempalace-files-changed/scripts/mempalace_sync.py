#!/usr/bin/env python3
"""Build MCP arguments for a working-tree changed-set sync."""

from __future__ import annotations

import argparse
import json
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import TypedDict


@dataclass(frozen=True)
class ChangedSet:
    changed: tuple[str, ...]
    deleted: tuple[str, ...]


class MempalaceSyncArguments(TypedDict):
    project_dir: str
    wing: str
    agent: str
    changed: list[str]
    deleted: list[str]
    apply: bool


def parse_porcelain(data: bytes) -> ChangedSet:
    """Translate `git status --porcelain=v1 -z` into a changed-set manifest."""
    records = data.decode("utf-8", errors="surrogateescape").split("\0")
    changed: set[str] = set()
    deleted: set[str] = set()
    index = 0
    while index < len(records):
        record = records[index]
        index += 1
        if not record:
            continue
        status, path = record[:2], record[3:]
        if "R" in status or "C" in status:
            if index >= len(records) or not records[index]:
                raise ValueError(f"missing rename source for {path!r}")
            old_path = records[index]
            index += 1
            changed.add(path)
            if "R" in status:
                deleted.add(old_path)
            continue
        if "D" in status:
            deleted.add(path)
        else:
            changed.add(path)
    changed -= deleted
    return ChangedSet(tuple(sorted(changed)), tuple(sorted(deleted)))


def filter_changed_set(changed_set: ChangedSet, paths: tuple[str, ...]) -> ChangedSet:
    """Restrict a changed set to explicit repository-relative files or directories."""
    if not paths:
        return changed_set
    normalized: list[str] = []
    for value in paths:
        candidate = Path(value)
        if candidate.is_absolute() or ".." in candidate.parts:
            raise ValueError(f"path filter must be repository-relative: {value!r}")
        clean = candidate.as_posix().strip("/")
        if not clean or clean == ".":
            raise ValueError("path filter must name a file or directory")
        normalized.append(clean)

    def included(path: str) -> bool:
        return any(path == prefix or path.startswith(f"{prefix}/") for prefix in normalized)

    return ChangedSet(
        tuple(path for path in changed_set.changed if included(path)),
        tuple(path for path in changed_set.deleted if included(path)),
    )


def require_canonical_planner(project: Path, canonical_planner: Path) -> Path:
    """Resolve a requested project and reject every non-Planner checkout."""
    resolved = project.expanduser().resolve()
    planner = canonical_planner.expanduser().resolve()
    if resolved != planner:
        raise ValueError(f"only the canonical Planner repository may be synchronized: {planner}")
    if not (resolved / ".git").exists():
        raise ValueError(f"project is not a git checkout: {resolved}")
    return resolved


def canonical_planner_root() -> Path:
    """Return the Planner checkout beside this ContextUnity checkout."""
    return Path(__file__).resolve().parents[5] / "planner"


def build_mcp_arguments(
    *,
    project: Path,
    wing: str,
    agent: str,
    changed_set: ChangedSet,
    apply: bool,
) -> MempalaceSyncArguments:
    """Return arguments accepted by the active ``mempalace_sync`` MCP tool."""
    return {
        "project_dir": str(project),
        "wing": wing,
        "agent": agent,
        "changed": list(changed_set.changed),
        "deleted": list(changed_set.deleted),
        "apply": apply,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    canonical_planner = canonical_planner_root()
    parser.add_argument("--project", type=Path, default=canonical_planner)
    parser.add_argument("--wing", default="planner", choices=("planner",))
    parser.add_argument("--agent", default="contextunity")
    parser.add_argument(
        "--apply",
        action="store_true",
        help="Set apply=true in the generated MCP arguments; this script does not write the palace.",
    )
    parser.add_argument(
        "--path",
        action="append",
        default=[],
        help="Repository-relative file or directory to sync (repeatable).",
    )
    args = parser.parse_args()

    try:
        project = require_canonical_planner(args.project, canonical_planner)
    except ValueError as error:
        parser.error(str(error))
    status = subprocess.run(
        [
            "git",
            "-C",
            str(project),
            "status",
            "--porcelain=v1",
            "-z",
            "--untracked-files=all",
        ],
        check=True,
        capture_output=True,
    )
    changed_set = parse_porcelain(status.stdout)
    try:
        changed_set = filter_changed_set(changed_set, tuple(args.path))
    except ValueError as error:
        parser.error(str(error))
    arguments = build_mcp_arguments(
        project=project,
        wing=args.wing,
        agent=args.agent,
        changed_set=changed_set,
        apply=args.apply,
    )
    print(json.dumps(arguments, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
