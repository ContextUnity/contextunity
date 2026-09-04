"""Contracts for installing worktree-resolving Git hooks."""

from __future__ import annotations

import os
import subprocess
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[1]
_INSTALLER = _ROOT / "scripts" / "install-hooks.sh"


def _write_executable(path: Path, source: str) -> None:
    path.write_text(source, encoding="utf-8")
    path.chmod(0o755)


def _git(cwd: Path, *arguments: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(["git", *arguments], cwd=cwd, text=True, capture_output=True, check=False)


def test_installed_pre_push_resolves_the_current_worktree_entrypoint(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    scripts = repo / "scripts"
    scripts.mkdir(parents=True)
    installer = scripts / "install-hooks.sh"
    installer.write_text(_INSTALLER.read_text(encoding="utf-8"), encoding="utf-8")
    installer.chmod(0o755)
    log = tmp_path / "gate.log"
    _write_executable(
        scripts / "test_gate.py",
        '#!/usr/bin/env python3\nimport os, pathlib, sys\npathlib.Path(os.environ["GATE_LOG"]).write_text("|".join(sys.argv[1:]))\n',
    )
    hooks = tmp_path / "hooks"
    hooks.mkdir()
    tools = tmp_path / "bin"
    tools.mkdir()
    _write_executable(
        tools / "git",
        '#!/usr/bin/env bash\n[[ "$*" == *"--git-path hooks" ]] && echo "$HOOKS" || echo "$REPO"\n',
    )
    _write_executable(tools / "uv", "#!/usr/bin/env bash\n")
    environment = os.environ | {
        "GATE_LOG": str(log),
        "HOOKS": str(hooks),
        "REPO": str(repo),
        "PATH": f"{tools}:{os.environ['PATH']}",
    }

    installed = subprocess.run([str(installer)], cwd=repo, env=environment, check=False)
    invoked = subprocess.run([str(hooks / "pre-push"), "origin", "main"], cwd=tmp_path, env=environment, check=False)

    assert installed.returncode == 0
    assert invoked.returncode == 0
    assert log.read_text(encoding="utf-8") == "pre-push"


def test_installed_wrapper_uses_the_linked_worktree_entrypoint(tmp_path: Path) -> None:
    primary = tmp_path / "primary"
    primary.mkdir()
    assert _git(primary, "init").returncode == 0
    scripts = primary / "scripts"
    scripts.mkdir()
    installer = scripts / "install-hooks.sh"
    installer.write_text(_INSTALLER.read_text(encoding="utf-8"), encoding="utf-8")
    installer.chmod(0o755)
    _write_executable(scripts / "test_gate.py", "#!/usr/bin/env python3\n")
    assert _git(primary, "add", "scripts").returncode == 0
    assert (
        _git(
            primary, "-c", "user.name=Hook Test", "-c", "user.email=hooks@example.test", "commit", "-m", "seed"
        ).returncode
        == 0
    )
    linked = tmp_path / "linked"
    assert _git(primary, "worktree", "add", "-b", "linked-hooks", str(linked)).returncode == 0
    log = tmp_path / "linked.log"
    _write_executable(
        linked / "scripts" / "test_gate.py",
        '#!/usr/bin/env python3\nimport os, pathlib\npathlib.Path(os.environ["GATE_LOG"]).write_text("linked")\n',
    )
    tools = tmp_path / "bin"
    tools.mkdir()
    _write_executable(tools / "uv", "#!/usr/bin/env bash\n")
    environment = os.environ | {"GATE_LOG": str(log), "PATH": f"{tools}:{os.environ['PATH']}"}

    assert subprocess.run([str(installer)], cwd=primary, env=environment, check=False).returncode == 0
    hook = Path(_git(linked, "rev-parse", "--git-path", "hooks/pre-push").stdout.strip())
    assert subprocess.run([str(hook)], cwd=linked, env=environment, check=False).returncode == 0
    assert log.read_text(encoding="utf-8") == "linked"


def test_installed_pre_commit_uses_the_linked_worktree_runtime(tmp_path: Path) -> None:
    primary = tmp_path / "primary"
    primary.mkdir()
    assert _git(primary, "init").returncode == 0
    scripts = primary / "scripts"
    scripts.mkdir()
    installer = scripts / "install-hooks.sh"
    installer.write_text(_INSTALLER.read_text(encoding="utf-8"), encoding="utf-8")
    installer.chmod(0o755)
    assert _git(primary, "add", "scripts").returncode == 0
    assert (
        _git(
            primary, "-c", "user.name=Hook Test", "-c", "user.email=hooks@example.test", "commit", "-m", "seed"
        ).returncode
        == 0
    )
    linked = tmp_path / "linked"
    assert _git(primary, "worktree", "add", "-b", "linked-pre-commit", str(linked)).returncode == 0
    log = tmp_path / "pre-commit.log"
    python = linked / ".venv" / "bin" / "python"
    python.parent.mkdir(parents=True)
    _write_executable(
        python,
        '#!/usr/bin/env bash\nprintf "%s|%s" "$PWD" "$*" > "$PRE_COMMIT_LOG"\n',
    )
    tools = tmp_path / "bin"
    tools.mkdir()
    _write_executable(tools / "uv", "#!/usr/bin/env bash\n")
    environment = os.environ | {"PRE_COMMIT_LOG": str(log), "PATH": f"{tools}:{os.environ['PATH']}"}

    assert subprocess.run([str(installer)], cwd=primary, env=environment, check=False).returncode == 0
    hook = Path(_git(linked, "rev-parse", "--git-path", "hooks/pre-commit").stdout.strip())
    assert subprocess.run([str(hook)], cwd=linked, env=environment, check=False).returncode == 0
    invocation = log.read_text(encoding="utf-8")
    assert invocation.startswith(f"{linked}|")
    assert "-mpre_commit hook-impl" in invocation
    assert f"--config={linked}/.pre-commit-config.yaml" in invocation
