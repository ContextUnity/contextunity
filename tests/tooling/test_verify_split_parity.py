"""Tests for the mechanical Python split parity guard."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pytest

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


def test_repository_ignores_hostile_inherited_git_repository_selection(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    sentinel = tmp_path / "sentinel"
    sentinel.mkdir()
    (sentinel / "sentinel.py").write_text("SENTINEL = 1\n", encoding="utf-8")
    run_git(sentinel, "init", "-q")
    run_git(sentinel, "config", "user.email", "sentinel@example.invalid")
    run_git(sentinel, "config", "user.name", "Sentinel Test")
    run_git(sentinel, "add", "sentinel.py")
    run_git(sentinel, "commit", "-qm", "sentinel baseline")
    sentinel_head = run_git(sentinel, "rev-parse", "HEAD").stdout.strip()

    repository = tmp_path / "repository"
    repository.mkdir()
    with monkeypatch.context() as patch:
        patch.setenv("GIT_DIR", str(sentinel / ".git"))
        patch.setenv("GIT_WORK_TREE", str(sentinel))
        patch.setenv("GIT_INDEX_FILE", str(sentinel / ".git" / "index"))
        root = _repository(repository)

    repository_head = run_git(root, "rev-parse", "HEAD").stdout.strip()
    current_sentinel_head = run_git(sentinel, "rev-parse", "HEAD").stdout.strip()

    assert (root / ".git").is_dir()
    assert repository_head != sentinel_head
    assert current_sentinel_head == sentinel_head


def test_default_mode_still_rejects_changed_outer_body(tmp_path: Path) -> None:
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

    result = _run_guard(root)

    assert result.returncode == 1
    assert "function/method AST" in result.stdout


def test_composition_mode_accepts_literal_nested_move(tmp_path: Path) -> None:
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

    result = _run_guard(root, "--composition-wrapper", "public")

    assert result.returncode == 0, result.stdout + result.stderr
    assert "split parity OK" in result.stdout


def test_composition_mode_rejects_nested_behavior_change(tmp_path: Path) -> None:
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
        result = item - captured
        return result

    return nested(value)
''',
        encoding="utf-8",
    )

    result = _run_guard(root, "--composition-wrapper", "public")

    assert result.returncode == 1
    assert "function/method AST" in result.stdout


def test_composition_mode_rejects_wrapper_contract_change(tmp_path: Path) -> None:
    root = _repository(tmp_path)
    (root / "source.py").write_text(
        '''"""module docs"""

PRIVATE = 1

def public(value: str) -> int:
    """Public composition wrapper."""
    from split import build
    return build(int(value))
''',
        encoding="utf-8",
    )
    (root / "split.py").write_text("", encoding="utf-8")

    result = _run_guard(root, "--composition-wrapper", "public")

    assert result.returncode == 1
    assert "signature/decorators/return/docstring changed" in result.stdout


def test_composition_mode_rejects_direct_behavior_change(tmp_path: Path) -> None:
    root = _repository(tmp_path)
    (root / "source.py").write_text(
        '''"""module docs"""

PRIVATE = 1

def public(value: int) -> int:
    """Public composition wrapper."""
    if value < 0:
        raise ValueError("negative")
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
    run_git(root, "add", "source.py")
    run_git(root, "commit", "--amend", "-qm", "baseline with validation")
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

    result = _run_guard(root, "--composition-wrapper", "public")

    assert result.returncode == 1
    assert "direct behavioral statements changed" in result.stdout


def test_qualified_nested_composition_accepts_only_named_extraction(tmp_path: Path) -> None:
    root = _repository(tmp_path)
    (root / "source.py").write_text(
        '''"""module docs"""

PRIVATE = 1

def public(value: int) -> int:
    """Public composition wrapper."""
    captured = value

    def nested(item: int) -> int:
        """Nested behavior."""
        from split import build
        return build(item, captured)

    return nested(value)
''',
        encoding="utf-8",
    )
    (root / "split.py").write_text(
        """def build(item: int, captured: int) -> int:
    # retain this decision
    result = item + captured
    return result
""",
        encoding="utf-8",
    )

    without_nested_seam = _run_guard(root, "--composition-wrapper", "public")
    with_nested_seam = _run_guard(
        root,
        "--composition-wrapper",
        "public",
        "--nested-composition-wrapper",
        "public.nested",
    )

    assert without_nested_seam.returncode == 1
    assert "function/method AST" in without_nested_seam.stdout
    assert with_nested_seam.returncode == 0, with_nested_seam.stdout + with_nested_seam.stderr


def test_qualified_nested_composition_rejects_wrong_or_changed_contract(tmp_path: Path) -> None:
    root = _repository(tmp_path)
    (root / "source.py").write_text(
        '''"""module docs"""

PRIVATE = 1

def public(value: int) -> int:
    """Public composition wrapper."""
    captured = value

    def nested(item: str) -> int:
        """Nested behavior."""
        return int(item) + captured

    return nested(str(value))
''',
        encoding="utf-8",
    )
    (root / "split.py").write_text("", encoding="utf-8")

    wrong_path = _run_guard(
        root,
        "--composition-wrapper",
        "public",
        "--nested-composition-wrapper",
        "public.missing",
    )
    changed_contract = _run_guard(
        root,
        "--composition-wrapper",
        "public",
        "--nested-composition-wrapper",
        "public.nested",
    )

    assert wrong_path.returncode == 1
    assert "old source" in wrong_path.stdout
    assert changed_contract.returncode == 1
    assert "signature/decorators/return/docstring changed" in changed_contract.stdout
