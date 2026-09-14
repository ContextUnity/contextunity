"""Tests for the changed-set MemPalace wrapper."""

from __future__ import annotations

import importlib.util
import sys
import tempfile
import unittest
from pathlib import Path

_SCRIPT = Path(__file__).parents[1] / "scripts" / "mempalace_sync.py"
_SPEC = importlib.util.spec_from_file_location("mempalace_sync", _SCRIPT)
assert _SPEC is not None and _SPEC.loader is not None
sync = importlib.util.module_from_spec(_SPEC)
sys.modules[_SPEC.name] = sync
_SPEC.loader.exec_module(sync)


class ChangedSetTests(unittest.TestCase):
    def test_derives_planner_from_contextunity_parent(self) -> None:
        self.assertEqual(sync.canonical_planner_root(), _SCRIPT.parents[5] / "planner")

    def test_parses_changed_deleted_untracked_and_rename(self) -> None:
        status = b" M src/a.py\0D  src/old.py\0?? docs/new.md\0R  src/new.py\0src/renamed.py\0"
        result = sync.parse_porcelain(status)
        self.assertEqual(result.changed, ("docs/new.md", "src/a.py", "src/new.py"))
        self.assertEqual(result.deleted, ("src/old.py", "src/renamed.py"))

    def test_active_plan_move_is_one_changed_destination_and_deleted_source(self) -> None:
        status = b"R  plans/complete/router/example.md\0plans/active/example.md\0"

        result = sync.parse_porcelain(status)

        self.assertEqual(result.changed, ("plans/complete/router/example.md",))
        self.assertEqual(result.deleted, ("plans/active/example.md",))

    def test_builds_mcp_arguments_without_a_second_writer(self) -> None:
        arguments = sync.build_mcp_arguments(
            project=Path("/repo"),
            wing="contextunity",
            agent="contextunity",
            changed_set=sync.ChangedSet(("src/new.py",), ("src/old.py",)),
            apply=True,
        )
        self.assertEqual(
            arguments,
            {
                "project_dir": "/repo",
                "wing": "contextunity",
                "agent": "contextunity",
                "changed": ["src/new.py"],
                "deleted": ["src/old.py"],
                "apply": True,
            },
        )

    def test_filters_changed_set_to_explicit_safe_paths(self) -> None:
        changed = sync.ChangedSet(
            (".agents/skills/index/SKILL.md", "src/app.py", "tests/test_app.py"),
            (".agents/skills/index/old.py", "src/old.py"),
        )

        result = sync.filter_changed_set(changed, (".agents/skills/index",))

        self.assertEqual(result.changed, (".agents/skills/index/SKILL.md",))
        self.assertEqual(result.deleted, (".agents/skills/index/old.py",))

    def test_rejects_absolute_or_parent_path_filters(self) -> None:
        changed = sync.ChangedSet((), ())

        with self.assertRaises(ValueError):
            sync.filter_changed_set(changed, ("../secret",))
        with self.assertRaises(ValueError):
            sync.filter_changed_set(changed, ("/tmp/secret",))
        with self.assertRaises(ValueError):
            sync.filter_changed_set(changed, (".",))

    def test_mcp_arguments_default_to_preview(self) -> None:
        arguments = sync.build_mcp_arguments(
            project=Path("/repo"),
            wing="planner",
            agent="contextunity",
            changed_set=sync.ChangedSet((), ()),
            apply=False,
        )
        self.assertIs(arguments["apply"], False)

    def test_accepts_only_canonical_planner_checkout(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            workspace = Path(temp)
            planner = workspace / "planner"
            (planner / ".git").mkdir(parents=True)
            self.assertEqual(sync.require_canonical_planner(planner, planner), planner.resolve())

            with self.assertRaisesRegex(ValueError, "only the canonical Planner"):
                sync.require_canonical_planner(workspace / "contextunity", planner)
