#!/usr/bin/env python3
"""Single test entrypoint for staged, ordinary, push, heavy, and live lanes."""

from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
from collections.abc import Generator, Sequence
from contextlib import contextmanager
from pathlib import Path

try:
    from scripts import test_gate_live as _live
    from scripts import test_gate_selection as _selection
except ModuleNotFoundError:  # Direct execution exposes scripts/ rather than the repository root.
    import test_gate_live as _live
    import test_gate_selection as _selection

ROOT = Path(__file__).resolve().parents[1]
ALL_OWNERS = _selection.ALL_OWNERS
MARKERS = "not integration and not integration_live and not forge_mcp and not slow"
RELEASE_NODE = "services/forge/tests/mcp/test_code_map_discovery.py::test_clean_current_checkout_code_map_stays_within_storage_budget"
Selection = _selection.Selection
PushRangeUnavailable = _selection.PushRangeUnavailable


def classify(paths: Sequence[str], *, all_lightweight: bool) -> Selection:
    return _selection.classify_paths(paths, all_lightweight=all_lightweight)


def _git_lines(*arguments: str) -> list[str]:
    result = subprocess.run(["git", *arguments], cwd=ROOT, text=True, capture_output=True, check=True)
    return [line for line in result.stdout.splitlines() if line]


def staged_paths() -> list[str]:
    return _selection.select_staged_paths(_git_lines)


def push_paths() -> list[str]:
    return _selection.select_push_paths(sys.stdin.read(), _git_lines)


def uv() -> list[str]:
    local = ROOT / ".venv" / "bin" / "uv"
    executable = str(local) if local.is_file() else shutil.which("uv")
    if executable is None:
        raise RuntimeError("uv not found")
    return [executable, "run"]


def clean_environment() -> dict[str, str]:
    environment = os.environ.copy()
    for name in (
        "BRAIN_TEST_DSN",
        "POSTGRES_DSN",
        "CU_PLATFORM_SECRET",
        "CU_COMPOSE_E2E",
        "GIT_INDEX_FILE",
        "GIT_DIR",
        "GIT_WORK_TREE",
    ):
        environment.pop(name, None)
    environment.update(
        CU_REQUIRE_LIVE="0",
        CU_TEST_POSTGRES_MODE="none",
        UV_CACHE_DIR=environment.get("UV_CACHE_DIR", "/tmp/contextunity-uv-cache"),
        UV_LINK_MODE="copy",
    )
    return environment


def run(command: Sequence[str], *, environment: dict[str, str] | None = None, cwd: Path = ROOT) -> int:
    print(f"▶ {' '.join(command)}", flush=True)
    return subprocess.run(command, cwd=cwd, env=environment, check=False).returncode


def pytest_command(*arguments: str, all_packages: bool = True, timeout: str | None = None) -> list[str]:
    command = [*uv()]
    if all_packages:
        command.append("--all-packages")
    return [
        *command,
        "pytest",
        *arguments,
        "-q",
        "--tb=line",
        "--strict-markers",
        f"--timeout={timeout or os.environ.get('CU_PYTEST_TIMEOUT_SECONDS', '60')}",
    ]


def run_owners(
    owners: Sequence[str],
    *,
    keep_going: bool,
    extra: Sequence[str] = (),
    live_environment: dict[str, str] | None = None,
) -> int:
    environment = clean_environment()
    if live_environment:
        environment.update(live_environment)
    commands: dict[str, tuple[list[str], Path]] = {
        "core": (pytest_command("packages/core/tests", "-m", MARKERS, *extra), ROOT),
        "cli": (pytest_command("packages/cli/tests", "-m", MARKERS, *extra), ROOT),
        "brain": (pytest_command("services/brain/tests", "-m", MARKERS, *extra), ROOT),
        "forge": (
            pytest_command(
                "services/forge/tests",
                "-m",
                MARKERS,
                "--deselect=tests/mcp/test_code_map_discovery.py::test_clean_current_checkout_code_map_stays_within_storage_budget",
                *extra,
            ),
            ROOT,
        ),
        "router": (
            pytest_command(
                "services/router/tests", "--ignore=services/router/tests/integration", "-m", MARKERS, *extra
            ),
            ROOT,
        ),
        "shield": (pytest_command("services/shield/tests", "-m", MARKERS, *extra), ROOT),
        "worker": (pytest_command("services/worker/tests", "-m", MARKERS, *extra), ROOT),
        "commerce": (
            pytest_command(
                "tests/test_django_imports.py",
                "tests/test_django_typing_runtime.py",
                "tests/test_orm_contracts.py",
                *extra,
                all_packages=False,
            ),
            ROOT / "extensions" / "commerce",
        ),
        "rag": (pytest_command("extensions/rag/tests", "-m", MARKERS, *extra), ROOT),
        "spatial": (pytest_command("extensions/spatial/tests", "-m", MARKERS, *extra), ROOT),
        "root": (
            pytest_command(
                "tests",
                "--ignore=tests/integration",
                "--ignore=tests/integration_inproc",
                "-m",
                MARKERS,
                "--deselect=" + RELEASE_NODE,
                *extra,
            ),
            ROOT,
        ),
    }
    failed = False
    for owner in owners:
        command, cwd = commands[owner]
        code = run(command, environment=environment, cwd=cwd)
        failed |= code != 0
        if code and not keep_going:
            return code
    return int(failed)


def run_staged(*, keep_going: bool) -> int:
    paths = staged_paths()
    python_paths = [path for path in paths if path.endswith(".py") and (ROOT / path).is_file()]
    failed = False
    if python_paths:
        for command in (
            [*uv(), "ruff", "check", "--force-exclude", *python_paths],
            [*uv(), "ruff", "format", "--check", "--force-exclude", *python_paths],
            [*uv(), "basedpyright", "--project", "pyrightconfig.json", "--warnings", *python_paths],
        ):
            code = run(command)
            failed |= code != 0
            if code and not keep_going:
                return code
    selection = classify(paths, all_lightweight=False)
    if selection.owners:
        failed |= run_owners(selection.owners, keep_going=keep_going) != 0
    return int(failed)


def _docker(
    *arguments: str,
    capture: bool = False,
    environment: dict[str, str] | None = None,
) -> subprocess.CompletedProcess[str]:
    return _live.run_docker(*arguments, capture=capture, environment=environment)


@contextmanager
def isolated_postgres(
    *,
    user: str = "isolated_test",
    password: str = "isolated_test",
    database: str = "isolated_test",
) -> Generator[str]:
    with _live.postgres_context(
        docker_command=_docker,
        user=user,
        password=password,
        database=database,
    ) as dsn:
        yield dsn


def required_pytest(arguments: Sequence[str], environment: dict[str, str]) -> int:
    return _live.run_required_pytest(
        arguments,
        environment,
        run_command=run,
        pytest_command=pytest_command,
    )


def live_postgres(owner: str) -> int:
    return _live.run_live_postgres(
        owner,
        postgres_factory=isolated_postgres,
        required_test=required_pytest,
    )


def live_router() -> int:
    return _live.run_live_router(docker_command=_docker, required_test=required_pytest)


def live_worker() -> int:
    return _live.run_live_worker(run_command=run)


def run_mcp() -> int:
    process = "services/forge/tests/mcp/test_code_map_verification_process.py::test_sigstop_lock_holder_fails_within_the_bounded_wait"
    cli = (
        "tests/integration/cli/test_documentation_job_replay_subprocess.py",
        "tests/integration/cli/test_forge_docs_worker_lifecycle.py",
        "tests/integration/cli/test_local_mcp_lifecycle.py",
        "tests/integration/cli/test_local_mcp_reset_lifecycle.py",
        "tests/integration/cli/test_local_mcp_workspace_lifecycle.py",
        "tests/integration/cli/test_local_supervisor_lifecycle.py",
        "tests/integration/cli/test_mcp_brain_runtime_process_lifecycle.py",
        "tests/integration/cli/test_mcp_brain_runtime_secret_lifecycle.py",
        "tests/integration/cli/test_worker_authority_entrypoints.py",
        "tests/integration/cli/test_worker_authority_takeover.py",
        "tests/integration/cli/test_worktree_composition.py",
    )
    for arguments in (
        (process,),
        (
            "services/forge/tests/mcp",
            "-m",
            "forge_mcp and not forge_release",
            "--deselect=tests/mcp/test_code_map_verification_process.py::test_sigstop_lock_holder_fails_within_the_bounded_wait",
        ),
        (*cli, "-m", "forge_mcp"),
    ):
        code = run(pytest_command(*arguments), environment=clean_environment())
        if code:
            return code
    return 0


def run_mcp_group(marker: str) -> int:
    return run(
        pytest_command("services/forge/tests/mcp", "-m", f"{marker} and not forge_release"),
        environment=clean_environment(),
    )


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "mode",
        choices=(
            "staged",
            "ordinary",
            "pre-push",
            "mcp-contract",
            "mcp-component",
            "mcp-code-map",
            "mcp-process",
            "mcp-concurrency",
            "mcp",
            "release",
            "live",
        ),
    )
    parser.add_argument("resource", nargs="?", choices=("brain", "router", "commerce", "rag", "worker"))
    parser.add_argument("--keep-going", action="store_true")
    args, pytest_args = parser.parse_known_args()
    if args.mode == "staged":
        return run_staged(keep_going=args.keep_going)
    if args.mode == "mcp":
        return run_mcp()
    if args.mode.startswith("mcp-"):
        return run_mcp_group(f"forge_{args.mode.replace('-', '_')}")
    if args.mode == "release":
        return run(
            pytest_command(
                RELEASE_NODE,
                timeout=os.environ.get("CU_FORGE_RELEASE_TIMEOUT_SECONDS", "120"),
            ),
            environment=clean_environment(),
        )
    if args.mode == "live":
        if args.resource is None:
            parser.error("live requires a resource")
        if args.resource == "router":
            return live_router()
        if args.resource == "worker":
            return live_worker()
        return live_postgres(args.resource)
    live = os.environ.get("CU_REQUIRE_LIVE", "0")
    if live not in {"0", "1"}:
        raise RuntimeError("CU_REQUIRE_LIVE must be 0 or 1")
    try:
        paths = push_paths() if args.mode == "pre-push" else []
    except PushRangeUnavailable:
        if live == "1":
            raise RuntimeError("required live pre-push needs a valid changed-path range") from None
        paths = []
    selection = classify(paths, all_lightweight=True)
    print(
        f"TEST_SELECTION owners={','.join(selection.owners)} resources={','.join(selection.resources) or 'none'} forge_mcp={int(selection.forge_mcp)}"
    )
    code = run_owners(selection.owners, keep_going=args.keep_going, extra=pytest_args)
    if code and not args.keep_going:
        return code
    if selection.forge_mcp:
        code |= run_mcp_group("forge_mcp_contract")
    if live == "1":
        for resource in selection.resources:
            code |= live_router() if resource == "router" else live_postgres(resource)
            if code and not args.keep_going:
                return code
    return code


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (RuntimeError, subprocess.CalledProcessError) as error:
        print(error, file=sys.stderr)
        raise SystemExit(1) from error
