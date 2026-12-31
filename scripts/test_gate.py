#!/usr/bin/env python3
"""Single test entrypoint for staged, ordinary, push, heavy, and live lanes."""

from __future__ import annotations

import argparse
import os
import re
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
MARKERS = "not integration and not integration_live and not slow"
Selection = _selection.Selection
PushRangeUnavailable = _selection.PushRangeUnavailable
PRE_COMMIT_LOG = Path(os.environ.get("CU_PRE_COMMIT_LOG", "/tmp/contextunity-pre-commit.log"))
active_log: Path | None = None
logged_failures: list[tuple[Sequence[str], int, list[str]]] = []
logged_warnings: list[tuple[Sequence[str], list[str]]] = []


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


def acdd() -> str | None:
    """Resolve the ACDD CLI binary when available in PATH or ~/.local/bin."""
    found = shutil.which("acdd")
    if found is not None:
        return found
    local = Path.home() / ".local" / "bin" / "acdd"
    return str(local) if local.is_file() and os.access(local, os.X_OK) else None


def run_acdd_gates(*, keep_going: bool) -> int:
    """Run ACDD validation, docs link check, and architectural/docs lint."""
    executable = acdd()
    if executable is None:
        if os.environ.get("CU_REQUIRE_ACDD", "0") == "1":
            print("✗ acdd binary not found while CU_REQUIRE_ACDD=1", file=sys.stderr)
            return 1
        return 0
    commands = (
        [executable, "build"],
        [executable, "validate"],
        [executable, "docs", "check"],
        [executable, "lint", "--categories", "all", "--severity", "error"],
        [executable, "lint", "eval"],
    )
    failed = False
    for command in commands:
        code = run(command, cwd=ROOT)
        failed |= code != 0
        if code and not keep_going:
            return code
    return int(failed)


def clean_environment() -> dict[str, str]:
    environment = os.environ.copy()
    for name in (
        "BRAIN_TEST_DSN",
        "POSTGRES_DSN",
        "CU_PLATFORM_SECRET",
        "CU_PROJECT_SECRET",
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


def filter_errors_and_warnings(raw: str, returncode: int) -> list[str]:
    lines = raw.splitlines()
    filtered: list[str] = []
    in_section = False

    noise_re = re.compile(
        r"^(?:\s*|0 errors, 0 warnings.*|All checks passed!|\d+ files? already formatted|"
        r"[\.\sFEs]+\[\s*\d+%\s*\]|rootdir:.*|configfile:.*|testpaths:.*|collected \d+ items?|"
        r"=+ \d+ passed.*=+)$"
    )

    section_start_re = re.compile(r"^=+\s*(?:FAILURES|ERRORS|warnings summary|short test summary info)\s*=+")
    section_end_re = re.compile(r"^=+\s*(?:\d+ passed|\d+ failed|\d+ error|summary)\b.*=+")

    diag_re = re.compile(
        r"(?:^Would reformat:|"
        r":\d+(?::\d+)?: (?:error|warning|\[?[A-Z]\d+\]?)|"
        r" - (?:error|warning|note):|"
        r"\b(?:FAILED|ERROR)\b|"
        r"^E   |"
        r"(?:Error|Exception|Warning):\s|"
        r"Traceback \(most recent call last\):|"
        r"Found \d+ (?:error|warning)|"
        r"\b\d+ (?:error|warning)s?\b"
        r")",
        re.IGNORECASE,
    )

    for line in lines:
        stripped = line.strip()
        if not stripped:
            continue

        if section_start_re.match(stripped):
            in_section = True
            filtered.append(line)
            continue

        if in_section:
            if section_end_re.match(stripped):
                in_section = False
                filtered.append(line)
            else:
                filtered.append(line)
            continue

        if noise_re.match(stripped):
            continue

        if diag_re.search(line):
            filtered.append(line)

    if returncode != 0 and not filtered:
        filtered = [line for line in lines if line.strip()]

    return filtered


def run(command: Sequence[str], *, environment: dict[str, str] | None = None, cwd: Path = ROOT) -> int:
    if active_log is None:
        print(f"▶ {' '.join(command)}", flush=True)
        return subprocess.run(command, cwd=cwd, env=environment, check=False).returncode

    proc = subprocess.run(
        command,
        cwd=cwd,
        env=environment,
        capture_output=True,
        text=True,
        check=False,
    )
    combined = f"{proc.stdout}\n{proc.stderr}"
    filtered = filter_errors_and_warnings(combined, proc.returncode)

    if filtered:
        try:
            with open(active_log, "a", encoding="utf-8") as f:
                header = "FAIL" if proc.returncode != 0 else "WARN"
                f.write(f"=== [{header}] {' '.join(command)} (exit {proc.returncode}) ===\n")
                f.write("\n".join(filtered))
                f.write("\n\n")
        except OSError:
            pass

    if proc.returncode != 0:
        logged_failures.append((command, proc.returncode, filtered))
    elif filtered:
        logged_warnings.append((command, filtered))

    return proc.returncode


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


def _router_inproc_command(extra: Sequence[str]) -> list[str]:
    """Select Router's in-process transport suites, which need no Docker or Redis."""
    modules = sorted((ROOT / "tests/integration_inproc").glob("test_router_*.py"))
    return pytest_command(
        "tests/integration_inproc/router",
        *(module.relative_to(ROOT).as_posix() for module in modules),
        "-m",
        "inproc and not integration_live and not slow",
        *extra,
    )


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
        "django": (pytest_command("packages/django/tests", "-m", MARKERS, *extra), ROOT),
        "brain": (pytest_command("services/brain/tests", "-m", MARKERS, *extra), ROOT),
        "forge": (pytest_command("services/forge/tests", "-m", MARKERS, *extra), ROOT),
        "router": (
            pytest_command(
                "services/router/tests", "--ignore=services/router/tests/integration", "-m", MARKERS, *extra
            ),
            ROOT,
        ),
        "shield": (pytest_command("services/shield/tests", "-m", MARKERS, *extra), ROOT),
        "worker": (pytest_command("services/worker/tests", "-m", MARKERS, *extra), ROOT),
        "root": (
            pytest_command(
                "tests",
                "--ignore=tests/integration",
                "--ignore=tests/integration_inproc",
                "-m",
                MARKERS,
                *extra,
            ),
            ROOT,
        ),
    }
    failed = False
    for owner in owners:
        selected = [commands[owner]]
        if owner == "router":
            selected.append((_router_inproc_command(extra), ROOT))
        for command, cwd in selected:
            code = run(command, environment=environment, cwd=cwd)
            failed |= code != 0
            if code and not keep_going:
                return code
    return int(failed)


def run_staged(*, keep_going: bool) -> int:
    global active_log, logged_failures, logged_warnings
    try:
        PRE_COMMIT_LOG.parent.mkdir(parents=True, exist_ok=True)
        PRE_COMMIT_LOG.unlink(missing_ok=True)
    except OSError:
        pass
    logged_failures = []
    logged_warnings = []
    active_log = PRE_COMMIT_LOG

    try:
        paths = staged_paths()
        python_paths = [path for path in paths if path.endswith(".py") and (ROOT / path).is_file()]
        pulumi_paths = [path for path in python_paths if path.startswith("infrastructure/pulumi/")]
        typecheck_paths = [path for path in python_paths if path not in pulumi_paths]
        failed = False
        if python_paths:
            commands = [
                [*uv(), "ruff", "check", "--force-exclude", *python_paths],
                [*uv(), "ruff", "format", "--check", "--force-exclude", *python_paths],
            ]
            if typecheck_paths:
                commands.append(
                    [*uv(), "basedpyright", "--project", "pyrightconfig.json", "--warnings", *typecheck_paths]
                )
            if pulumi_paths:
                commands.append(
                    [
                        *uv(),
                        "--project",
                        "infrastructure/pulumi",
                        "--with",
                        "basedpyright",
                        "basedpyright",
                        "--project",
                        "infrastructure/pulumi/pyrightconfig.json",
                        "--warnings",
                        *pulumi_paths,
                    ]
                )
            for command in commands:
                code = run(command)
                failed |= code != 0
                if code and not keep_going:
                    break
        if not failed or keep_going:
            selection = classify(paths, all_lightweight=False)
            if selection.owners:
                failed |= run_owners(selection.owners, keep_going=keep_going) != 0

        if failed:
            print("✗ staged quality gate failed.", file=sys.stderr)
            if PRE_COMMIT_LOG.is_file() and PRE_COMMIT_LOG.stat().st_size > 0:
                print(f"Log: file://{PRE_COMMIT_LOG.resolve()}", file=sys.stderr)
            for cmd, code, lines in logged_failures:
                print(f"  ▶ {' '.join(cmd[:4])}... (exit {code})", file=sys.stderr)
                for line in lines[:8]:
                    print(f"    {line}", file=sys.stderr)
                if len(lines) > 8:
                    print(f"    ... and {len(lines) - 8} more lines in log", file=sys.stderr)
            return 1

        if logged_warnings:
            print(f"✓ staged quality gate passed (warnings logged to file://{PRE_COMMIT_LOG.resolve()}).")
        else:
            print("✓ staged quality gate passed.")
        return 0
    finally:
        active_log = None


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
    password: str | None = None,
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


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "mode",
        choices=(
            "staged",
            "ordinary",
            "pre-push",
            "live",
        ),
    )
    parser.add_argument("resource", nargs="?", choices=("brain", "router", "worker"))
    parser.add_argument("--keep-going", action="store_true")
    args, pytest_args = parser.parse_known_args()
    if args.mode == "staged":
        return run_staged(keep_going=args.keep_going)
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
    print(f"TEST_SELECTION owners={','.join(selection.owners)} resources={','.join(selection.resources) or 'none'}")
    code = run_owners(selection.owners, keep_going=args.keep_going, extra=pytest_args)
    if code and not args.keep_going:
        return code
    if args.mode == "pre-push":
        code |= run_acdd_gates(keep_going=args.keep_going)
        if code and not args.keep_going:
            return code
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
