"""Decorator-literal approval tests for the split parity guard."""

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


def _decorated_repository(tmp_path: Path, reason: str = "use OLD") -> Path:
    root = _repository(tmp_path)
    (root / "source.py").write_text(
        f'''import pytest

@pytest.mark.skipif(False, reason="{reason}")
def public(value: int) -> int:
    """Public contract."""
    return value
''',
        encoding="utf-8",
    )
    run_git(root, "add", "source.py")
    run_git(root, "commit", "--amend", "-qm", "decorated baseline")
    return root


def test_approved_decorator_literal_pins_everything_except_one_string(
    tmp_path: Path,
) -> None:
    root = _decorated_repository(tmp_path)
    (root / "source.py").write_text(
        '''import pytest

@pytest.mark.skipif(False, reason="use NEW")
def public(value: int) -> int:
    """Public contract."""
    return value + 1
''',
        encoding="utf-8",
    )
    (root / "split.py").write_text("", encoding="utf-8")

    without_literal = _run_guard(root, "--approved-rewrite", "function:public")
    approved = _run_guard(
        root,
        "--approved-rewrite",
        "function:public",
        "--approved-decorator-literal",
        "public:OLD=NEW",
    )

    assert without_literal.returncode == 1
    assert "changed callable contract" in without_literal.stdout
    assert approved.returncode == 0, approved.stdout + approved.stderr


def test_approved_decorator_literal_rejects_count_and_other_syntax(
    tmp_path: Path,
) -> None:
    root = _decorated_repository(tmp_path, reason="OLD OLD")
    (root / "source.py").write_text(
        '''import pytest

@pytest.mark.skipif(True, reason="NEW")
def public(value: int) -> int:
    """Public contract."""
    return value + 1
''',
        encoding="utf-8",
    )
    (root / "split.py").write_text("", encoding="utf-8")

    result = _run_guard(
        root,
        "--approved-rewrite",
        "function:public",
        "--approved-decorator-literal",
        "public:OLD=NEW",
    )

    assert result.returncode == 1
    assert "one old only before" in result.stdout


def test_approved_decorator_literal_rejects_other_decorator_syntax(
    tmp_path: Path,
) -> None:
    root = _decorated_repository(tmp_path)
    (root / "source.py").write_text(
        '''import pytest

@pytest.mark.skipif(True, reason="use NEW")
def public(value: int) -> int:
    """Public contract."""
    return value + 1
''',
        encoding="utf-8",
    )
    (root / "split.py").write_text("", encoding="utf-8")

    result = _run_guard(
        root,
        "--approved-rewrite",
        "function:public",
        "--approved-decorator-literal",
        "public:OLD=NEW",
    )

    assert result.returncode == 1
    assert "other decorator or callable syntax" in result.stdout


def test_approved_decorator_literal_rejects_malformed_same_and_missing(
    tmp_path: Path,
) -> None:
    root = _decorated_repository(tmp_path)
    (root / "split.py").write_text("", encoding="utf-8")

    malformed = _run_guard(root, "--approved-decorator-literal", "public:OLD")
    same = _run_guard(root, "--approved-decorator-literal", "public:OLD=OLD")
    missing = _run_guard(root, "--approved-decorator-literal", "missing:OLD=NEW")

    assert "FUNCTION:OLD=NEW" in malformed.stdout
    assert "must differ" in same.stdout
    assert "exactly once before and after" in missing.stdout
