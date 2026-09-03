"""In-process Git seam for Forge tests. Never spawn `git` or inherit GIT_DIR."""

from __future__ import annotations

import hashlib
import io
import os
import tarfile
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Final, Protocol

import pytest

from contextunity.forge.workspace.exceptions import LocalEvidenceUnavailableError
from contextunity.forge.workspace.identity import GitOutputLimitError

_IGNORED_DIRECTORY_NAMES: Final = frozenset(
    {".venv", "__pycache__", "coverage", "dist", "node_modules", "vendor", "vendors"}
)
_PATCH_TARGETS: Final = (
    "contextunity.forge.workspace.identity.run_git",
    "contextunity.forge.workspace.code_map.index_model.run_git",
    "contextunity.forge.workspace.code_map_request.run_git",
    "contextunity.forge.workspace.checkpoint_admission.run_git",
    "contextunity.forge.workspace.removal_proof.run_git",
)
_REGISTRY: dict[str, CanonicalGit] = {}


class RunGit(Protocol):
    """Production Git callback shape patched by the isolated test seam."""

    def __call__(
        self,
        root: Path,
        *args: str,
        max_output_bytes: int = 4 * 1024 * 1024,
        timeout_seconds: float = 10,
        check: Callable[[], None] | None = None,
    ) -> bytes: ...


class GitPatchModule(Protocol):
    """Module surface whose Git callback is replaced for this test fixture."""

    @property
    def run_git(self) -> RunGit: ...


def _posix(root: Path, path: Path) -> str:
    return path.relative_to(root).as_posix()


def _skip_dir(relative: Path) -> bool:
    return any(
        part in {".git", ".cache"} or part.lower() in _IGNORED_DIRECTORY_NAMES
        for part in relative.parts
    )


@dataclass
class CanonicalGit:
    """Minimal committed tree + worktree view that answers production `run_git` argv."""

    root: Path
    head: str = "0" * 40
    head_tree: dict[str, bytes] = field(default_factory=dict)
    index: dict[str, bytes] = field(default_factory=dict)
    commits: dict[str, dict[str, bytes]] = field(default_factory=dict)
    _real_run_git: RunGit = field(init=False, repr=False)
    _patch_modules: tuple[GitPatchModule, ...] = field(init=False, repr=False)

    @classmethod
    def bind(cls, root: Path, monkeypatch: pytest.MonkeyPatch) -> CanonicalGit:
        git = cls(root=root.resolve())
        (git.root / ".git").mkdir(exist_ok=True)
        git.commits[git.head] = {}

        def runner(
            root: Path,
            *args: str,
            max_output_bytes: int = 4 * 1024 * 1024,
            timeout_seconds: float = 10,
            check: Callable[[], None] | None = None,
        ) -> bytes:
            return git.run(
                root,
                *args,
                max_output_bytes=max_output_bytes,
                timeout_seconds=timeout_seconds,
                check=check,
            )

        from contextunity.forge.workspace import (
            checkpoint_admission,
            code_map_request,
            identity,
            removal_proof,
            service,
        )
        from contextunity.forge.workspace.code_map import index_model

        git._real_run_git = identity.run_git
        git._patch_modules = (
            identity,
            service,
            checkpoint_admission,
            code_map_request,
            index_model,
            removal_proof,
        )
        for module in git._patch_modules:
            monkeypatch.setattr(module, "run_git", runner)
        _REGISTRY[str(git.root)] = git
        return git

    def restore_real_run_git(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """Let a child process and this test share the isolated CLI Git dir."""
        for module in self._patch_modules:
            monkeypatch.setattr(module, "run_git", self._real_run_git)

    @classmethod
    def at(cls, root: Path) -> CanonicalGit:
        return _REGISTRY[str(root.resolve())]

    def run(
        self,
        path: Path,
        *args: str,
        max_output_bytes: int = 4 * 1024 * 1024,
        timeout_seconds: float = 10,
        check: Callable[[], None] | None = None,
    ) -> bytes:
        del timeout_seconds
        if check is not None:
            check()
        if Path(path).resolve() != self.root:
            raise LocalEvidenceUnavailableError(
                "Local evidence requires a bounded readable canonical Git worktree"
            )
        payload = self._dispatch(list(args))
        if max_output_bytes < 0:
            raise LocalEvidenceUnavailableError("Git output budget is invalid")
        if len(payload) > max_output_bytes:
            raise LocalEvidenceUnavailableError(
                "Local evidence requires a bounded readable canonical Git worktree"
            ) from GitOutputLimitError("Git output exceeds its byte bound")
        return payload

    def seed_isolated_cli(self) -> None:
        """Give a child process a real Git dir without inheriting GIT_DIR."""
        import subprocess

        env = {
            key: value
            for key, value in os.environ.items()
            if key not in {"GIT_DIR", "GIT_WORK_TREE"}
        }
        subprocess.run(
            ["git", "init", "-q"],
            cwd=self.root,
            check=True,
            capture_output=True,
            env=env,
        )
        subprocess.run(
            ["git", "config", "user.email", "tests@example.invalid"],
            cwd=self.root,
            check=True,
            capture_output=True,
            env=env,
        )
        subprocess.run(
            ["git", "config", "user.name", "ContextUnity tests"],
            cwd=self.root,
            check=True,
            capture_output=True,
            env=env,
        )
        subprocess.run(
            ["git", "add", "-A"],
            cwd=self.root,
            check=True,
            capture_output=True,
            env=env,
        )
        subprocess.run(
            ["git", "commit", "-qm", "fixture", "--allow-empty"],
            cwd=self.root,
            check=True,
            capture_output=True,
            env=env,
        )

    def setup(self, *args: str) -> None:
        command = list(args)
        if command[:1] == ["init"]:
            (self.root / ".git").mkdir(exist_ok=True)
            return
        if command[:1] == ["config"]:
            return
        if command[:1] == ["add"]:
            self._add(command[1:])
            return
        if command[:1] == ["commit"]:
            self._commit()
            return
        if command[:1] == ["mv"] and len(command) == 3:
            self._mv(command[1], command[2])
            return
        raise AssertionError(f"unsupported CanonicalGit setup argv: {command}")

    def _dispatch(self, args: list[str]) -> bytes:
        if args[:2] == ["rev-parse", "--show-toplevel"]:
            return f"{self.root}\n".encode()
        if args[:2] == ["rev-parse", "--git-common-dir"]:
            return b".git\n"
        if args[:2] == ["rev-parse", "HEAD"]:
            return f"{self.head}\n".encode()
        if args[:1] == ["status"] and "--porcelain=v1" in args and "-z" in args:
            include_untracked = "--untracked-files=no" not in args
            return self._porcelain(include_untracked=include_untracked)
        if args[:3] == ["diff", "--name-only", "-z"]:
            return self._nul(self._changed_tracked())
        if args[:4] == ["ls-files", "--others", "--exclude-standard", "-z"]:
            return self._nul(self._untracked_source_paths())
        if args[:5] == ["ls-files", "--others", "--ignored", "--exclude-standard", "-z"]:
            return b""
        if args[:3] == ["diff", "--name-status", "--find-renames"]:
            revision = args[3]
            corpus = self._after_double_dash(args)
            return self._name_status(revision, corpus)
        if args[:2] == ["archive", "--format=tar"]:
            revision = args[2]
            corpus = self._after_double_dash(args)
            return self._archive(revision, corpus)
        if args[:3] == ["ls-tree", "-r", "--name-only"]:
            revision = args[3]
            corpus = self._after_double_dash(args)
            names = [
                f"{name}\n"
                for name in sorted(self.commits.get(revision, {}))
                if self._under_corpus(name, corpus)
            ]
            return "".join(names).encode()
        raise AssertionError(f"unsupported CanonicalGit argv: {args}")

    def _after_double_dash(self, args: list[str]) -> list[str]:
        try:
            index = args.index("--")
        except ValueError:
            return []
        return args[index + 1 :]

    def _worktree_files(self) -> dict[str, bytes]:
        files: dict[str, bytes] = {}
        for path in self.root.rglob("*"):
            if not path.is_file() or path.is_symlink() or _skip_dir(path.relative_to(self.root)):
                continue
            files[_posix(self.root, path)] = path.read_bytes()
        return files

    def _add(self, operands: list[str]) -> None:
        if not operands or operands == ["-A"] or operands == ["."]:
            self.index = dict(self._worktree_files())
            return
        current = self._worktree_files()
        for operand in operands:
            if operand == "-A":
                self.index = dict(current)
                continue
            relative = operand.replace("\\", "/")
            target = self.root / relative
            if target.is_dir():
                prefix = relative.rstrip("/")
                for name, blob in current.items():
                    if name == prefix or name.startswith(f"{prefix}/"):
                        self.index[name] = blob
                continue
            if target.is_file():
                self.index[relative] = target.read_bytes()
            else:
                self.index.pop(relative, None)

    def _commit(self) -> None:
        self.head_tree = dict(self.index)
        digest = hashlib.sha1()
        for name in sorted(self.head_tree):
            digest.update(name.encode())
            digest.update(self.head_tree[name])
        self.head = digest.hexdigest()
        self.commits[self.head] = dict(self.head_tree)

    def _mv(self, source: str, destination: str) -> None:
        src = self.root / source
        dst = self.root / destination
        dst.parent.mkdir(parents=True, exist_ok=True)
        src.rename(dst)
        blob = self.index.pop(source, None)
        if blob is None and dst.is_file():
            blob = dst.read_bytes()
        if blob is not None:
            self.index[destination] = blob

    def _changed_tracked(self) -> list[str]:
        worktree = self._worktree_files()
        return sorted(name for name, blob in self.head_tree.items() if worktree.get(name) != blob)

    def _untracked_source_paths(self) -> list[str]:
        worktree = self._worktree_files()
        return sorted(name for name in worktree if name not in self.head_tree)

    def _porcelain(self, *, include_untracked: bool) -> bytes:
        worktree = self._worktree_files()
        records: list[tuple[str, bytes]] = []
        paired_old: set[str] = set()
        paired_new: set[str] = set()
        missing = [name for name in self.head_tree if name not in worktree]
        added = [name for name in worktree if name not in self.head_tree]
        for old in sorted(missing):
            blob = self.head_tree[old]
            match = next(
                (
                    name
                    for name in sorted(added)
                    if name not in paired_new and worktree[name] == blob
                ),
                None,
            )
            if match is not None:
                records.append((match, f"R  {match}".encode() + b"\0" + old.encode()))
                paired_old.add(old)
                paired_new.add(match)
            else:
                records.append((old, f" D {old}".encode()))
        for name in sorted(self.head_tree):
            if name in paired_old or name not in worktree:
                continue
            if worktree[name] != self.head_tree[name]:
                records.append((name, f" M {name}".encode()))
        if include_untracked:
            for name in sorted(added):
                if name in paired_new:
                    continue
                records.append((name, f"?? {name}".encode()))
        if not records:
            return b""
        payload = b"\0".join(item for _key, item in sorted(records))
        return payload + b"\0"

    def _name_status(self, revision: str, corpus: list[str]) -> bytes:
        baseline = self.commits.get(revision, {})
        worktree = self._worktree_files()
        lines: list[str] = []
        for name in sorted(baseline):
            if not self._under_corpus(name, corpus):
                continue
            if name not in worktree:
                lines.append(f"D\t{name}")
            elif worktree[name] != baseline[name]:
                lines.append(f"M\t{name}")
        return ("\n".join(lines) + ("\n" if lines else "")).encode()

    def _archive(self, revision: str, corpus: list[str]) -> bytes:
        snapshot = self.commits.get(revision, {})
        buffer = io.BytesIO()
        with tarfile.open(fileobj=buffer, mode="w:") as archive:
            for name, blob in snapshot.items():
                if not self._under_corpus(name, corpus):
                    continue
                info = tarfile.TarInfo(name=name)
                info.size = len(blob)
                archive.addfile(info, io.BytesIO(blob))
        return buffer.getvalue()

    def _under_corpus(self, name: str, corpus: list[str]) -> bool:
        if not corpus:
            return True
        return any(name == prefix or name.startswith(f"{prefix.rstrip('/')}/") for prefix in corpus)

    def _nul(self, names: list[str]) -> bytes:
        if not names:
            return b""
        return b"\0".join(name.encode() for name in names) + b"\0"
