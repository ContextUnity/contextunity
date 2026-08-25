"""Regression coverage for strict Git worktree porcelain parsing."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from types import SimpleNamespace

import pytest
from support.canonical_git import CanonicalGit

from contextunity.forge.workspace.exceptions import LocalEvidenceUnavailableError
from contextunity.forge.workspace.worktree_contracts import WorktreeListResponse


def _porcelain_record(root: Path, *fields: bytes) -> bytes:
    return b"\0".join((b"worktree " + str(root.resolve()).encode(), *fields)) + b"\0\0"


def _config(root: Path) -> SimpleNamespace:
    return SimpleNamespace(
        monorepo_path=lambda: root,
        workspace_path=lambda: root.parent,
        local_evidence_cache_root=str(root.parent / ".cache"),
        workspace_cache_root=str(root.parent / ".cache"),
    )


def _same_common_dir_git(root: Path, common_dir: Path) -> Callable[..., bytes]:
    canonical_root = root.resolve()
    canonical_common_dir = common_dir.resolve()

    def run(path: Path, *args: str, **_kwargs: object) -> bytes:
        resolved_path = Path(path).resolve()
        if args == ("worktree", "list", "--porcelain", "-z"):
            if resolved_path not in {canonical_root, canonical_common_dir}:
                raise LocalEvidenceUnavailableError("foreign discovery root")
            raise AssertionError("worktree list must be supplied by the regression fixture")
        if resolved_path != canonical_root:
            raise LocalEvidenceUnavailableError("foreign worktree root")
        if args == ("rev-parse", "--show-toplevel"):
            return f"{canonical_root}\n".encode()
        if args == ("rev-parse", "--git-common-dir"):
            return f"{canonical_common_dir}\n".encode()
        if args == ("rev-parse", "HEAD"):
            return b"0" * 40 + b"\n"
        raise AssertionError(f"unexpected fixed Git argv: {args}")

    return run


@pytest.fixture
def workspace(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    root = tmp_path / "contextunity"
    root.mkdir()
    CanonicalGit.bind(root, monkeypatch)
    return root


def test_worktree_list_ignores_bare_primary_and_discovers_linked_worktree(
    workspace: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A bare primary record is valid porcelain but not an initializable worktree."""
    from contextunity.forge.workspace import identity, runtime, worktree_service
    from contextunity.forge.workspace import service as tools

    bare_primary = workspace.parent / "bare-primary"
    bare_primary.mkdir()
    prunable_root = workspace.parent / "prunable-missing"
    runner = _same_common_dir_git(workspace, workspace / ".git")

    def bare_primary_with_linked(path: Path, *args: str, **kwargs: object) -> bytes:
        if args == ("worktree", "list", "--porcelain", "-z"):
            return (
                b"worktree "
                + str(bare_primary).encode()
                + b"\0bare\0\0worktree "
                + str(workspace).encode()
                + b"\0HEAD "
                + b"0" * 40
                + b"\0\0worktree "
                + str(prunable_root).encode()
                + b"\0HEAD "
                + b"0" * 40
                + b"\0detached\0prunable gitdir file points to non-existent location\0\0"
            )
        return runner(path, *args, **kwargs)

    monkeypatch.setattr(identity, "run_git", bare_primary_with_linked)
    config = _config(workspace)
    monkeypatch.setattr(tools, "get_config", lambda: config)
    monkeypatch.setattr(runtime, "get_config", lambda: config)
    monkeypatch.setattr(worktree_service, "get_config", lambda: config)

    listed = tools.worktree(action="list")

    assert isinstance(listed, WorktreeListResponse)
    assert [(item.root, item.state) for item in listed.worktrees] == [
        (str(workspace), "active")
    ]


@pytest.mark.parametrize(
    "records",
    (
        (("linked", (b"HEAD " + b"0" * 40,)), ("bare-primary", (b"bare",))),
        (
            ("bare-primary", (b"bare",)),
            ("second-bare", (b"bare",)),
            ("linked", (b"HEAD " + b"0" * 40,)),
        ),
        (("bare-primary", (b"bare", b"HEAD " + b"0" * 40)),),
        (("bare-primary", (b"bare", b"branch refs/heads/main")),),
        (("bare-primary", (b"bare", b"locked maintenance")),),
    ),
    ids=(
        "bare-after-linked",
        "duplicate-bare",
        "bare-with-head",
        "bare-with-branch",
        "bare-with-other-field",
    ),
)
def test_worktree_porcelain_rejects_nonprimary_or_nonexact_bare_records(
    workspace: Path,
    records: tuple[tuple[str, tuple[bytes, ...]], ...],
) -> None:
    """Only the first porcelain record may be the exact bare-primary form."""
    from contextunity.core.exceptions import ConfigurationError

    from contextunity.forge.workspace.workspace_git import parse_worktree_porcelain

    roots: dict[str, Path] = {}
    for name in {name for name, _fields in records}:
        root = workspace.parent / name
        root.mkdir()
        roots[name] = root

    encoded = b"".join(_porcelain_record(roots[name], *fields) for name, fields in records)

    with pytest.raises(ConfigurationError, match="Git worktree porcelain is malformed"):
        parse_worktree_porcelain(encoded)


def test_worktree_porcelain_rejects_unavailable_nonprunable_root(workspace: Path) -> None:
    """Unavailable roots remain invalid unless Git marks the record prunable."""
    from contextunity.core.exceptions import ConfigurationError

    from contextunity.forge.workspace.workspace_git import parse_worktree_porcelain

    encoded = _porcelain_record(workspace.parent / "missing", b"HEAD " + b"0" * 40)

    with pytest.raises(ConfigurationError, match="Git worktree path is unavailable"):
        parse_worktree_porcelain(encoded)
