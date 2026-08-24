"""Revision and explicit-rewrite tests for the split parity guard."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

from tests.tooling.git_repository import git_repository_environment, run_git

SCRIPT = Path(__file__).parents[2] / "scripts" / "verify_split_parity.py"


def _run_guard(root: Path, *extra: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [
            sys.executable,
            str(SCRIPT),
            "--before",
            "HEAD",
            "--source",
            "source.py",
            "--target",
            "source.py",
            "--target",
            "split.py",
            "--root",
            str(root),
            *extra,
        ],
        check=False,
        capture_output=True,
        text=True,
        env=git_repository_environment(),
    )


def _repository(tmp_path: Path) -> Path:
    source = '''"""module docs"""

PRIVATE = 1

def public(value: int) -> int:
    """Public composition wrapper."""
    captured = value

    def nested(item: int) -> int:
        """Nested behavior."""
        # retain this decision
        result = item + captured
        return result

    return nested(value)
'''
    (tmp_path / "source.py").write_text(source, encoding="utf-8")
    run_git(tmp_path, "init", "-q")
    run_git(tmp_path, "config", "user.email", "guard@example.invalid")
    run_git(tmp_path, "config", "user.name", "Guard Test")
    run_git(tmp_path, "add", "source.py")
    run_git(tmp_path, "commit", "-qm", "baseline")
    return tmp_path


def test_target_revision_ignores_later_worktree_changes(tmp_path: Path) -> None:
    root = _repository(tmp_path)
    (root / "source.py").write_text(
        '''"""module docs"""

PRIVATE = 1

def public(value: int) -> int:
    """Public composition wrapper."""
    from split import build
    return build(value)
''',
        encoding="utf-8",
    )
    (root / "split.py").write_text(
        '''def build(value: int) -> int:
    captured = value

    def nested(item: int) -> int:
        """Nested behavior."""
        # retain this decision
        result = item + captured
        return result

    return nested(value)
''',
        encoding="utf-8",
    )
    run_git(root, "add", "source.py", "split.py")
    run_git(root, "commit", "-qm", "split")

    (root / "split.py").write_text(
        """def build(value: int) -> int:
    return value - 1
""",
        encoding="utf-8",
    )

    working_tree = _run_guard(
        root,
        "--before",
        "HEAD~1",
        "--composition-wrapper",
        "public",
    )
    committed_split = _run_guard(
        root,
        "--before",
        "HEAD~1",
        "--target-revision",
        "HEAD",
        "--composition-wrapper",
        "public",
    )

    assert working_tree.returncode == 1
    assert committed_split.returncode == 0, committed_split.stdout + committed_split.stderr


def test_approved_rewrite_requires_exact_function_and_assignment_names(tmp_path: Path) -> None:
    root = _repository(tmp_path)
    (root / "source.py").write_text(
        '''"""module docs"""

PRIVATE = 1

def public(value: int) -> int:
    """Public composition wrapper."""
    captured = value

    def nested(item: int) -> int:
        """Nested behavior."""
        # retain this decision
        result = item - captured
        return result

    return nested(value)
''',
        encoding="utf-8",
    )
    (root / "split.py").write_text("", encoding="utf-8")

    exact_function = _run_guard(
        root,
        "--composition-wrapper",
        "public",
        "--approved-rewrite",
        "function:public.nested",
    )
    unchanged_assignment = _run_guard(root, "--approved-rewrite", "assignment:PRIVATE")

    assert exact_function.returncode == 0, exact_function.stdout + exact_function.stderr
    assert unchanged_assignment.returncode == 1
    assert "did not change" in unchanged_assignment.stdout


def test_approved_rewrite_rejects_unknown_overbroad_and_missing_symbols(tmp_path: Path) -> None:
    root = _repository(tmp_path)
    (root / "source.py").write_text(
        '''"""module docs"""

PRIVATE = 1

def public(value: int) -> int:
    """Public composition wrapper."""
    return value
''',
        encoding="utf-8",
    )
    (root / "split.py").write_text("", encoding="utf-8")

    unknown = _run_guard(root, "--approved-rewrite", "record:public")
    overbroad = _run_guard(root, "--approved-rewrite", "function:public.*")
    missing = _run_guard(root, "--approved-rewrite", "function:public.nested")

    assert unknown.returncode == 1
    assert "function:NAME or assignment:NAME" in unknown.stdout
    assert overbroad.returncode == 1
    assert "exact dotted identifier" in overbroad.stdout
    assert missing.returncode == 1
    assert "exactly once before and after" in missing.stdout


def test_approved_assignment_rename_accepts_one_exact_symbol(tmp_path: Path) -> None:
    root = _repository(tmp_path)
    (root / "source.py").write_text(
        '''"""module docs"""

RENAMED = 2

def public(value: int) -> int:
    """Public composition wrapper."""
    captured = value

    def nested(item: int) -> int:
        """Nested behavior."""
        # retain this decision
        result = item + captured
        return result

    return nested(value)
''',
        encoding="utf-8",
    )
    (root / "split.py").write_text("", encoding="utf-8")

    result = _run_guard(root, "--approved-rename", "assignment:PRIVATE=RENAMED")

    assert result.returncode == 0, result.stdout + result.stderr


def test_approved_assignment_rename_rejects_missing_or_non_unique_old(
    tmp_path: Path,
) -> None:
    root = _repository(tmp_path)
    (root / "source.py").write_text(
        (root / "source.py").read_text(encoding="utf-8").replace("PRIVATE = 1", "PRIVATE = 1\nPRIVATE = 2"),
        encoding="utf-8",
    )
    run_git(root, "add", "source.py")
    run_git(root, "commit", "--amend", "-qm", "duplicate baseline")
    (root / "source.py").write_text("RENAMED = 3\n", encoding="utf-8")
    (root / "split.py").write_text("", encoding="utf-8")

    duplicate = _run_guard(root, "--approved-rename", "assignment:PRIVATE=RENAMED")
    missing = _run_guard(root, "--approved-rename", "assignment:MISSING=RENAMED")

    assert duplicate.returncode == 1
    assert "old exactly once only before" in duplicate.stdout
    assert missing.returncode == 1
    assert "old exactly once only before" in missing.stdout


def test_approved_assignment_rename_rejects_name_existing_on_both_sides(
    tmp_path: Path,
) -> None:
    root = _repository(tmp_path)
    original = (root / "source.py").read_text(encoding="utf-8")
    (root / "source.py").write_text(
        original.replace("PRIVATE = 1", "PRIVATE = 1\nRENAMED = 2"),
        encoding="utf-8",
    )
    run_git(root, "add", "source.py")
    run_git(root, "commit", "--amend", "-qm", "existing target baseline")
    (root / "source.py").write_text(
        original.replace("PRIVATE = 1", "RENAMED = 3"),
        encoding="utf-8",
    )
    (root / "split.py").write_text("", encoding="utf-8")

    result = _run_guard(root, "--approved-rename", "assignment:PRIVATE=RENAMED")

    assert result.returncode == 1
    assert "new exactly once only after" in result.stdout


def test_approved_assignment_rename_rejects_same_and_malformed(
    tmp_path: Path,
) -> None:
    root = _repository(tmp_path)
    (root / "split.py").write_text("", encoding="utf-8")

    same = _run_guard(root, "--approved-rename", "assignment:PRIVATE=PRIVATE")
    wrong_kind = _run_guard(root, "--approved-rename", "function:PRIVATE=RENAMED")
    missing_separator = _run_guard(root, "--approved-rename", "assignment:PRIVATE")
    overbroad = _run_guard(root, "--approved-rename", "assignment:PRIVATE=RENAMED.*")

    assert same.returncode == 1
    assert "must differ" in same.stdout
    assert wrong_kind.returncode == 1
    assert "assignment:OLD=NEW" in wrong_kind.stdout
    assert missing_separator.returncode == 1
    assert "assignment:OLD=NEW" in missing_separator.stdout
    assert overbroad.returncode == 1
    assert "exact dotted identifiers" in overbroad.stdout
