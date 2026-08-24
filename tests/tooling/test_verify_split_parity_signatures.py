"""Tests for narrowly approved typed-signature split rewrites."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pytest

from tests.tooling.git_repository import git_repository_environment, run_git

SCRIPT = Path(__file__).parents[2] / "scripts" / "verify_split_parity.py"
OLD_SOURCE = '''"""module docs"""

def public(value: int) -> int:
    """Public wrapper."""
    async def schedule(callback: object = None) -> int:
        """Schedule one callback."""
        # unrelated rationale
        result = await callback(value)  # type: ignore[arg-type]
        return result

    return value
'''


def _repository(tmp_path: Path) -> Path:
    (tmp_path / "source.py").write_text(OLD_SOURCE, encoding="utf-8")
    run_git(tmp_path, "init", "-q")
    run_git(tmp_path, "config", "user.email", "guard@example.invalid")
    run_git(tmp_path, "config", "user.name", "Guard Test")
    run_git(tmp_path, "add", "source.py")
    run_git(tmp_path, "commit", "-qm", "baseline")
    return tmp_path


def _run(root: Path, *extra: str) -> subprocess.CompletedProcess[str]:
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
            "--root",
            str(root),
            *extra,
        ],
        check=False,
        capture_output=True,
        text=True,
        env=git_repository_environment(),
    )


def _typed_source(
    root: Path,
    *,
    operation: str = "callback(value)",
    comment: str = "        # unrelated rationale\n",
    signature: str = "callback: Coroutine[object, object, int] = noop",
    decorator: str = "",
    returns: str = "int",
    docstring: str = "Schedule one callback.",
) -> None:
    source = f'''"""module docs"""

from collections.abc import Coroutine

noop = None

def public(value: int) -> int:
    """Public wrapper."""
{decorator}    async def schedule({signature}) -> {returns}:
        """{docstring}"""
{comment}        result = await {operation}
        return result

    return value
'''
    (root / "source.py").write_text(source, encoding="utf-8")


def test_approved_signature_normalizes_only_typed_parameter_surface(
    tmp_path: Path,
) -> None:
    root = _repository(tmp_path)
    _typed_source(root)

    without_approval = _run(root)
    approved = _run(root, "--approved-signature", "public.schedule")

    assert without_approval.returncode == 1
    assert approved.returncode == 0, approved.stdout + approved.stderr


def test_approved_signature_rejects_body_change(tmp_path: Path) -> None:
    root = _repository(tmp_path)
    _typed_source(root, operation="callback(value + 1)")

    result = _run(root, "--approved-signature", "public.schedule")

    assert result.returncode == 1
    assert "changed function body or pinned syntax" in result.stdout


@pytest.mark.parametrize(
    ("changes", "message"),
    [
        ({"signature": "renamed: Coroutine[object, object, int] = noop"}, "pinned callable contract"),
        ({"returns": "str"}, "pinned callable contract"),
        ({"decorator": "    @staticmethod\n"}, "pinned callable contract"),
        ({"docstring": "Changed docs."}, "pinned callable contract"),
    ],
)
def test_approved_signature_pins_callable_contract(
    tmp_path: Path,
    changes: dict[str, str],
    message: str,
) -> None:
    root = _repository(tmp_path)
    _typed_source(root, **changes)

    result = _run(root, "--approved-signature", "public.schedule")

    assert result.returncode == 1
    assert message in result.stdout


def test_approved_signature_does_not_hide_unrelated_comment_removal(
    tmp_path: Path,
) -> None:
    root = _repository(tmp_path)
    _typed_source(root, comment="")

    result = _run(root, "--approved-signature", "public.schedule")

    assert result.returncode == 1
    assert "comment" in result.stdout


def test_approved_signature_requires_exact_changed_symbol(tmp_path: Path) -> None:
    root = _repository(tmp_path)
    unchanged = _run(root, "--approved-signature", "public.schedule")
    missing = _run(root, "--approved-signature", "public.missing")
    overbroad = _run(root, "--approved-signature", "public.*")

    assert unchanged.returncode == 1
    assert "did not change" in unchanged.stdout
    assert missing.returncode == 1
    assert "exactly once before and after" in missing.stdout
    assert overbroad.returncode == 1
    assert "exact dotted identifier" in overbroad.stdout
