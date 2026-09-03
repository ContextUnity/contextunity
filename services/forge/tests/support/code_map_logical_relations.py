from __future__ import annotations

import textwrap
from pathlib import Path

import pytest
from support.canonical_git import CanonicalGit


def seed_canonical_git(root: Path, monkeypatch: pytest.MonkeyPatch) -> CanonicalGit:
    git = CanonicalGit.bind(root, monkeypatch)
    git.setup("add", ".")
    git.setup("commit", "-m", "baseline")
    return git


def write_test_file(root: Path, relative: str, content: str) -> None:
    path = root / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(textwrap.dedent(content), encoding="utf-8")
