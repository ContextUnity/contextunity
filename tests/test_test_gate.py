"""Behavioral contracts for the repository's single test entrypoint."""

from __future__ import annotations

import os
import signal
import subprocess
import sys
from collections.abc import Sequence
from io import StringIO
from pathlib import Path
from types import FrameType

import pytest

from scripts import test_gate


@pytest.mark.parametrize(
    ("paths", "all_lightweight", "owners", "resources"),
    [
        (("docs/guide.md",), False, (), ()),
        (("packages/core/src/contextunity/core/runtime.py",), False, ("core",), ()),
        (("packages/django/src/contextunity/django/client.py",), False, ("django",), ()),
        (("scripts/test_gate.py",), False, ("root",), ()),
        (("conftest.py",), False, test_gate.ALL_OWNERS, ()),
        (("unexpected/runtime.py",), False, test_gate.ALL_OWNERS, ()),
        (("services/brain/src/contextunity/brain/storage/store.py",), False, ("brain",), ("brain",)),
        (("services/router/src/contextunity/router/cortex/checkpoint.py",), False, ("router",), ("router",)),
        (("docs/guide.md",), True, test_gate.ALL_OWNERS, ()),
    ],
)
def test_classify_preserves_owner_resource_and_heavy_boundaries(
    paths: tuple[str, ...],
    all_lightweight: bool,
    owners: tuple[str, ...],
    resources: tuple[str, ...],
) -> None:
    assert test_gate.classify(paths, all_lightweight=all_lightweight) == test_gate.Selection(owners, resources)


def test_staged_typecheck_uses_root_environment_only_for_root_project_files(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    commands: list[tuple[str, ...]] = []

    def capture(command: Sequence[str], **_kwargs: object) -> int:
        commands.append(tuple(command))
        return 0

    monkeypatch.setattr(
        test_gate,
        "staged_paths",
        lambda: ["infrastructure/pulumi/__main__.py", "scripts/test_gate.py"],
    )
    monkeypatch.setattr(test_gate, "uv", lambda: ["uv", "run"])
    monkeypatch.setattr(test_gate, "run", capture)

    def pass_owners(
        _owners: Sequence[str],
        *,
        keep_going: bool,
        extra: Sequence[str] = (),
        live_environment: dict[str, str] | None = None,
    ) -> int:
        del keep_going, extra, live_environment
        return 0

    monkeypatch.setattr(test_gate, "run_owners", pass_owners)

    assert test_gate.run_staged(keep_going=False) == 0
    assert len(commands) == 4
    assert "infrastructure/pulumi/__main__.py" in commands[0]
    assert "infrastructure/pulumi/__main__.py" in commands[1]
    assert commands[2][-1] == "scripts/test_gate.py"
    assert "infrastructure/pulumi/__main__.py" not in commands[2]
    assert commands[3][-1] == "infrastructure/pulumi/__main__.py"
    assert "infrastructure/pulumi/pyrightconfig.json" in commands[3]

    commands.clear()
    monkeypatch.setattr(test_gate, "staged_paths", lambda: ["infrastructure/pulumi/__main__.py"])
    assert test_gate.run_staged(keep_going=False) == 0
    assert len(commands) == 3
    assert all("ruff" in command for command in commands[:2])
    assert commands[2][-1] == "infrastructure/pulumi/__main__.py"


def test_clean_environment_removes_live_credentials(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in ("BRAIN_TEST_DSN", "POSTGRES_DSN", "CU_PLATFORM_SECRET", "CU_COMPOSE_E2E"):
        monkeypatch.setenv(name, "secret")

    environment = test_gate.clean_environment()

    assert environment["CU_REQUIRE_LIVE"] == "0"
    assert environment["CU_TEST_POSTGRES_MODE"] == "none"
    assert environment["UV_LINK_MODE"] == "copy"
    assert all(name not in environment for name in ("BRAIN_TEST_DSN", "POSTGRES_DSN", "CU_PLATFORM_SECRET"))


def test_push_paths_uses_the_exact_remote_to_local_range(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(sys, "stdin", StringIO("refs/heads/main local refs/heads/main remote\n"))
    calls: list[tuple[str, ...]] = []

    def fake_git_lines(*arguments: str) -> list[str]:
        calls.append(arguments)
        return ["services/forge/src/contextunity/forge/dashboard/app.py"]

    monkeypatch.setattr(test_gate, "_git_lines", fake_git_lines)

    assert test_gate.push_paths() == ["services/forge/src/contextunity/forge/dashboard/app.py"]
    assert calls == [("diff", "--name-only", "remote", "local")]


def test_required_live_pre_push_rejects_an_unavailable_revision_range(monkeypatch: pytest.MonkeyPatch) -> None:
    def unavailable() -> list[str]:
        raise test_gate.PushRangeUnavailable("missing baseline")

    def fail_owners(
        _owners: tuple[str, ...],
        *,
        keep_going: bool,
        extra: tuple[str, ...] | list[str] = (),
        live_environment: dict[str, str] | None = None,
    ) -> int:
        del keep_going, extra, live_environment
        pytest.fail("owners ran")

    monkeypatch.setattr(sys, "argv", ["test_gate.py", "pre-push"])
    monkeypatch.setenv("CU_REQUIRE_LIVE", "1")
    monkeypatch.setattr(test_gate, "push_paths", unavailable)
    monkeypatch.setattr(test_gate, "run_owners", fail_owners)

    with pytest.raises(RuntimeError, match="valid changed-path range"):
        test_gate.main()


def _pass_acdd_gates(*, keep_going: bool = False) -> int:
    del keep_going
    return 0


def test_ordinary_pre_push_falls_back_to_all_owners_for_an_unavailable_range(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    selected: list[tuple[str, ...]] = []

    def unavailable() -> list[str]:
        raise test_gate.PushRangeUnavailable("missing baseline")

    def capture(owners: tuple[str, ...], **_kwargs: object) -> int:
        selected.append(owners)
        return 0

    monkeypatch.setattr(sys, "argv", ["test_gate.py", "pre-push"])
    monkeypatch.delenv("CU_REQUIRE_LIVE", raising=False)
    monkeypatch.setattr(test_gate, "push_paths", unavailable)
    monkeypatch.setattr(test_gate, "run_owners", capture)
    monkeypatch.setattr(test_gate, "run_acdd_gates", _pass_acdd_gates)

    assert test_gate.main() == 0
    assert selected == [test_gate.ALL_OWNERS]


def test_keep_going_after_mode_is_not_forwarded_to_pytest(monkeypatch: pytest.MonkeyPatch) -> None:
    received: dict[str, object] = {}

    def capture(_owners: tuple[str, ...], **kwargs: object) -> int:
        received.update(kwargs)
        return 0

    monkeypatch.setattr(sys, "argv", ["test_gate.py", "ordinary", "--keep-going", "--collect-only"])
    monkeypatch.setattr(test_gate, "run_owners", capture)

    assert test_gate.main() == 0
    assert received["keep_going"] is True
    assert received["extra"] == ["--collect-only"]


def test_pytest_command_has_quiet_strict_bounded_defaults(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(test_gate, "uv", lambda: ["uv", "run"])
    monkeypatch.setenv("CU_PYTEST_TIMEOUT_SECONDS", "17")

    command = test_gate.pytest_command("tests/test_test_gate.py")

    assert command[:4] == ["uv", "run", "--all-packages", "pytest"]
    assert command[-4:] == ["-q", "--tb=line", "--strict-markers", "--timeout=17"]


def test_run_owners_keeps_integration_out_of_ordinary_pytest(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    commands: list[tuple[str, ...]] = []
    monkeypatch.setattr(test_gate, "uv", lambda: ["uv", "run"])

    def capture(command: list[str], **_kwargs: object) -> int:
        commands.append(tuple(command))
        return 0

    monkeypatch.setattr(test_gate, "run", capture)

    assert test_gate.run_owners(("forge", "root"), keep_going=False) == 0
    assert len(commands) == 2
    assert all(test_gate.MARKERS in command for command in commands)
    assert any("--ignore=tests/integration" in command for command in commands)


def test_router_owner_adds_the_local_inproc_pass(monkeypatch: pytest.MonkeyPatch) -> None:
    commands: list[tuple[str, ...]] = []
    monkeypatch.setattr(test_gate, "uv", lambda: ["uv", "run"])

    def capture(command: list[str], **_kwargs: object) -> int:
        commands.append(tuple(command))
        return 0

    monkeypatch.setattr(test_gate, "run", capture)

    assert test_gate.run_owners(("router",), keep_going=False, extra=("--collect-only",)) == 0

    ordinary, inproc = commands
    assert "services/router/tests" in ordinary
    assert test_gate.MARKERS in ordinary
    assert "tests/integration_inproc/router" in inproc
    assert "tests/integration_inproc/test_router_inproc_grpc.py" in inproc
    assert "inproc and not integration_live and not slow" in inproc
    assert "--collect-only" in inproc


def test_django_package_has_a_focused_test_gate(monkeypatch: pytest.MonkeyPatch) -> None:
    commands: list[tuple[str, ...]] = []
    monkeypatch.setattr(test_gate, "uv", lambda: ["uv", "run"])

    def capture(command: list[str], **_kwargs: object) -> int:
        commands.append(tuple(command))
        return 0

    monkeypatch.setattr(test_gate, "run", capture)

    assert test_gate.run_owners(("django",), keep_going=False) == 0

    assert len(commands) == 1
    assert "packages/django/tests" in commands[0]
    assert test_gate.MARKERS in commands[0]


def test_run_owners_passes_explicit_live_database_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    environments: list[dict[str, str]] = []

    def capture(
        _command: list[str],
        *,
        cwd: Path = test_gate.ROOT,
        environment: dict[str, str] | None = None,
    ) -> int:
        del cwd
        assert environment is not None
        environments.append(environment)
        return 0

    monkeypatch.setattr(test_gate, "run", capture)

    assert (
        test_gate.run_owners(
            ("core",),
            keep_going=False,
            live_environment={"BRAIN_TEST_DSN": "postgresql://local", "CU_REQUIRE_LIVE": "1"},
        )
        == 0
    )
    assert environments[0]["BRAIN_TEST_DSN"] == "postgresql://local"
    assert environments[0]["CU_REQUIRE_LIVE"] == "1"


def test_required_pytest_rejects_a_skipped_live_test(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(test_gate, "uv", lambda: ["uv", "run"])

    def write_skipped_report(command: list[str], **_kwargs: object) -> int:
        report = next(
            argument.removeprefix("--junitxml=") for argument in command if argument.startswith("--junitxml=")
        )
        Path(report).write_text('<testsuite skipped="1"/>', encoding="utf-8")
        return 0

    monkeypatch.setattr(test_gate, "run", write_skipped_report)

    assert test_gate.required_pytest(("tests/live.py",), os.environ.copy()) == 1


def test_ordinary_pre_push_never_runs_live_resources(monkeypatch: pytest.MonkeyPatch) -> None:
    def pass_owners(
        _owners: tuple[str, ...],
        *,
        keep_going: bool,
        extra: tuple[str, ...] | list[str] = (),
        live_environment: dict[str, str] | None = None,
    ) -> int:
        del keep_going, extra, live_environment
        return 0

    def fail_live(_owner: str) -> int:
        pytest.fail("live gate ran")

    monkeypatch.setattr(sys, "argv", ["test_gate.py", "pre-push"])
    monkeypatch.setattr(sys, "stdin", StringIO(""))
    monkeypatch.setattr(
        test_gate,
        "push_paths",
        lambda: [
            "tests/integration/brain/postgres/test_v1_alembic_clean_live.py",
        ],
    )
    monkeypatch.setattr(test_gate, "run_owners", pass_owners)
    monkeypatch.setattr(test_gate, "run_acdd_gates", _pass_acdd_gates)
    monkeypatch.setattr(test_gate, "live_postgres", fail_live)

    assert test_gate.main() == 0


def test_live_pre_push_runs_selected_resource(monkeypatch: pytest.MonkeyPatch) -> None:
    resources: list[str] = []

    def pass_owners(
        _owners: tuple[str, ...],
        *,
        keep_going: bool,
        extra: tuple[str, ...] | list[str] = (),
        live_environment: dict[str, str] | None = None,
    ) -> int:
        del keep_going, extra
        assert live_environment is None
        return 0

    def capture_live(owner: str) -> int:
        resources.append(owner)
        return 0

    monkeypatch.setattr(sys, "argv", ["test_gate.py", "pre-push"])
    monkeypatch.setenv("CU_REQUIRE_LIVE", "1")
    monkeypatch.setattr(
        test_gate,
        "push_paths",
        lambda: ["tests/integration/brain/postgres/test_v1_alembic_clean_live.py"],
    )
    monkeypatch.setattr(test_gate, "run_owners", pass_owners)
    monkeypatch.setattr(test_gate, "run_acdd_gates", _pass_acdd_gates)
    monkeypatch.setattr(test_gate, "live_postgres", capture_live)

    assert test_gate.main() == 0
    assert resources == ["brain"]


def test_live_router_pre_push_does_not_provision_postgres(monkeypatch: pytest.MonkeyPatch) -> None:
    resources: list[str] = []

    def pass_owners(
        _owners: tuple[str, ...],
        *,
        keep_going: bool,
        extra: tuple[str, ...] | list[str] = (),
        live_environment: dict[str, str] | None = None,
    ) -> int:
        del keep_going, extra
        assert live_environment is None
        return 0

    def fail_postgres(**_kwargs: str) -> None:
        pytest.fail("Router-only live gate provisioned PostgreSQL")

    def capture_router() -> int:
        resources.append("router")
        return 0

    monkeypatch.setattr(sys, "argv", ["test_gate.py", "pre-push"])
    monkeypatch.setenv("CU_REQUIRE_LIVE", "1")
    monkeypatch.setattr(
        test_gate,
        "push_paths",
        lambda: ["tests/integration/test_router_registration_push_live.py"],
    )
    monkeypatch.setattr(test_gate, "run_owners", pass_owners)
    monkeypatch.setattr(test_gate, "run_acdd_gates", _pass_acdd_gates)
    monkeypatch.setattr(test_gate, "isolated_postgres", fail_postgres)
    monkeypatch.setattr(test_gate, "live_router", capture_router)

    assert test_gate.main() == 0
    assert resources == ["router"]


def test_run_acdd_gates_runs_build_validate_docs_and_lint(monkeypatch: pytest.MonkeyPatch) -> None:
    commands: list[tuple[str, ...]] = []
    monkeypatch.setattr(test_gate, "acdd", lambda: "/usr/local/bin/acdd")

    def capture(command: list[str], **_kwargs: object) -> int:
        commands.append(tuple(command))
        return 0

    monkeypatch.setattr(test_gate, "run", capture)

    assert test_gate.run_acdd_gates(keep_going=False) == 0
    assert commands == [
        ("/usr/local/bin/acdd", "build"),
        ("/usr/local/bin/acdd", "validate"),
        ("/usr/local/bin/acdd", "docs", "check"),
        ("/usr/local/bin/acdd", "lint", "--categories", "all", "--severity", "error"),
        ("/usr/local/bin/acdd", "lint", "eval"),
    ]


def test_run_acdd_gates_requires_binary_when_configured(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(test_gate, "acdd", lambda: None)
    monkeypatch.setenv("CU_REQUIRE_ACDD", "1")
    assert test_gate.run_acdd_gates(keep_going=False) == 1
    monkeypatch.setenv("CU_REQUIRE_ACDD", "0")
    assert test_gate.run_acdd_gates(keep_going=False) == 0


def test_live_router_excludes_optional_slow_provider_tests(monkeypatch: pytest.MonkeyPatch) -> None:
    selections: list[tuple[str, ...]] = []
    docker_calls: list[tuple[str, ...]] = []
    redis_urls: list[str] = []

    def docker(*arguments: str, **_kwargs: object) -> subprocess.CompletedProcess[str]:
        docker_calls.append(arguments)
        return subprocess.CompletedProcess((), 0, "")

    def capture(arguments: Sequence[str], environment: dict[str, str]) -> int:
        selections.append(tuple(arguments))
        redis_urls.append(environment["REDIS_URL"])
        return 0

    monkeypatch.setattr(test_gate, "_docker", docker)
    monkeypatch.setattr(test_gate, "required_pytest", capture)
    monkeypatch.delenv("REDIS_PASSWORD", raising=False)
    monkeypatch.delenv("REDIS_PORT", raising=False)
    profile = test_gate.ROOT / "infrastructure/docker/local-dev.env"
    lines = profile.read_text(encoding="utf-8").splitlines()
    password = next(line.partition("=")[2] for line in lines if line.startswith("REDIS_PASSWORD="))

    assert test_gate.live_router() == 0
    assert docker_calls and all(call[:3] == ("compose", "--env-file", str(profile)) for call in docker_calls)
    assert redis_urls == [f"redis://:{password}@127.0.0.1:6379/15"]
    monkeypatch.setenv("REDIS_PASSWORD", "example#password")
    with pytest.raises(RuntimeError, match="REDIS_PASSWORD must use only"):
        test_gate.live_router()
    assert len(docker_calls) == 3  # ps, up, rm from the first run; the rejected run never reaches Compose
    assert selections == [
        (
            "tests/integration/test_router_redis_checkpoint_saver_roundtrip.py",
            "tests/integration/test_router_registration_redis_roundtrip.py",
            "tests/integration/test_router_registration_push_live.py",
            "tests/integration_inproc/test_router_inproc_grpc.py",
            "tests/integration/router",
            "-m",
            "integration_live and not slow",
        )
    ]


def test_isolated_postgres_owns_one_project_and_always_cleans_up(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls: list[tuple[str, ...]] = []
    docker_environments: list[dict[str, str]] = []

    def fake_docker(
        *arguments: str,
        capture: bool = False,
        environment: dict[str, str] | None = None,
    ) -> subprocess.CompletedProcess[str]:
        del capture
        calls.append(arguments)
        if arguments[0] == "compose":
            # Compose validates the required password on every subcommand.
            assert environment is not None and environment["CU_ISOLATED_POSTGRES_PASSWORD"], arguments
            docker_environments.append(environment)
        stdout = ""
        if "ps" in arguments:
            stdout = "container-id\n"
        elif arguments[:2] == ("inspect", "--format"):
            stdout = "healthy\n"
        elif "port" in arguments:
            stdout = "127.0.0.1:35432\n"
        return subprocess.CompletedProcess(arguments, 0, stdout=stdout)

    monkeypatch.setattr(test_gate, "_docker", fake_docker)

    with test_gate.isolated_postgres() as dsn:
        assert dsn.endswith("@127.0.0.1:35432/isolated_test")
    with test_gate.isolated_postgres(user="contextunity", database="contextunity") as dsn:
        assert dsn.endswith("@127.0.0.1:35432/contextunity")

    assert any("up" in call for call in calls)
    assert any("down" in call for call in calls)
    assert any(environment["CU_ISOLATED_POSTGRES_USER"] == "contextunity" for environment in docker_environments)
    passwords = {environment["CU_ISOLATED_POSTGRES_PASSWORD"] for environment in docker_environments}
    assert len(passwords) == 2 and min(map(len, passwords)) >= 32


def test_isolated_postgres_cleanup_failure_is_visible(monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[tuple[str, ...]] = []

    def fake_docker(
        *arguments: str,
        capture: bool = False,
        environment: dict[str, str] | None = None,
    ) -> subprocess.CompletedProcess[str]:
        del capture, environment
        calls.append(arguments)
        if "down" in arguments:
            return subprocess.CompletedProcess(arguments, 1)
        if "ps" in arguments:
            return subprocess.CompletedProcess(arguments, 0, stdout="container-id\n")
        if arguments[:2] == ("inspect", "--format"):
            return subprocess.CompletedProcess(arguments, 0, stdout="healthy\n")
        if "port" in arguments:
            return subprocess.CompletedProcess(arguments, 0, stdout="127.0.0.1:35432\n")
        return subprocess.CompletedProcess(arguments, 0)

    monkeypatch.setattr(test_gate, "_docker", fake_docker)

    with pytest.raises(RuntimeError, match="isolated PostgreSQL cleanup failed"):
        with test_gate.isolated_postgres():
            pass

    assert any("down" in call for call in calls)


def test_isolated_postgres_cleanup_failure_preserves_primary_error(monkeypatch: pytest.MonkeyPatch) -> None:
    def fake_docker(
        *arguments: str,
        capture: bool = False,
        environment: dict[str, str] | None = None,
    ) -> subprocess.CompletedProcess[str]:
        del capture, environment
        if "down" in arguments:
            return subprocess.CompletedProcess(arguments, 1)
        if "ps" in arguments:
            return subprocess.CompletedProcess(arguments, 0, stdout="container-id\n")
        if arguments[:2] == ("inspect", "--format"):
            return subprocess.CompletedProcess(arguments, 0, stdout="healthy\n")
        if "port" in arguments:
            return subprocess.CompletedProcess(arguments, 0, stdout="127.0.0.1:35432\n")
        return subprocess.CompletedProcess(arguments, 0)

    monkeypatch.setattr(test_gate, "_docker", fake_docker)

    with pytest.raises(ValueError, match="primary failure") as primary_error:
        with test_gate.isolated_postgres():
            raise ValueError("primary failure")

    assert isinstance(primary_error.value.__cause__, RuntimeError)


def test_isolated_postgres_cleans_up_and_restores_sigterm_handler(monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[tuple[str, ...]] = []
    original_handler = signal.getsignal(signal.SIGTERM)
    original_sigint_handler = signal.getsignal(signal.SIGINT)

    def previous_handler(signum: int, frame: FrameType | None) -> None:
        del frame
        raise SystemExit(128 + signum)

    def fake_docker(
        *arguments: str,
        capture: bool = False,
        environment: dict[str, str] | None = None,
    ) -> subprocess.CompletedProcess[str]:
        del capture, environment
        calls.append(arguments)
        if "up" in arguments:
            signal.raise_signal(signal.SIGTERM)
        return subprocess.CompletedProcess(arguments, 0)

    signal.signal(signal.SIGTERM, previous_handler)
    monkeypatch.setattr(test_gate, "_docker", fake_docker)
    try:
        with pytest.raises(SystemExit) as terminated:
            with test_gate.isolated_postgres():
                pass

        assert terminated.value.code == 128 + signal.SIGTERM
        assert [call for call in calls if "down" in call] == [
            (
                "compose",
                "--project-name",
                f"contextunity_test_{os.getpid()}",
                "--file",
                str(test_gate.ROOT / "infrastructure/docker/compose.isolated-live-postgres.yml"),
                "down",
                "--volumes",
                "--remove-orphans",
            )
        ]
        assert signal.getsignal(signal.SIGTERM) is previous_handler
        assert signal.getsignal(signal.SIGINT) is original_sigint_handler
    finally:
        signal.signal(signal.SIGTERM, original_handler)


@pytest.mark.parametrize("termination_signal", (signal.SIGINT, signal.SIGTERM))
def test_isolated_postgres_cleans_up_after_start_on_signal(
    termination_signal: int,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls: list[tuple[str, ...]] = []
    original_handler = signal.getsignal(termination_signal)

    def previous_handler(signum: int, frame: FrameType | None) -> None:
        del frame
        raise SystemExit(128 + signum)

    def fake_docker(
        *arguments: str,
        capture: bool = False,
        environment: dict[str, str] | None = None,
    ) -> subprocess.CompletedProcess[str]:
        del capture, environment
        calls.append(arguments)
        if "ps" in arguments:
            signal.raise_signal(termination_signal)
        return subprocess.CompletedProcess(arguments, 0)

    signal.signal(termination_signal, previous_handler)
    monkeypatch.setattr(test_gate, "_docker", fake_docker)
    try:
        with pytest.raises(SystemExit) as terminated:
            with test_gate.isolated_postgres():
                pass

        assert terminated.value.code == 128 + termination_signal
        assert [call for call in calls if "down" in call] == [
            (
                "compose",
                "--project-name",
                f"contextunity_test_{os.getpid()}",
                "--file",
                str(test_gate.ROOT / "infrastructure/docker/compose.isolated-live-postgres.yml"),
                "down",
                "--volumes",
                "--remove-orphans",
            )
        ]
        assert signal.getsignal(termination_signal) is previous_handler
    finally:
        signal.signal(termination_signal, original_handler)


def test_isolated_postgres_uses_host_bridge_without_project_network() -> None:
    compose = (test_gate.ROOT / "infrastructure/docker/compose.isolated-live-postgres.yml").read_text(encoding="utf-8")

    assert "network_mode: bridge" in compose
    assert "\nnetworks:" not in compose


def test_worker_live_mode_fails_closed_without_secret(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("CU_COMPOSE_E2E", raising=False)
    monkeypatch.delenv("CU_PLATFORM_SECRET", raising=False)

    with pytest.raises(RuntimeError, match="CU_PLATFORM_SECRET"):
        test_gate.live_worker()


def test_worker_live_runtime_uses_the_isolated_postgres_authority() -> None:
    """Brain migration, Brain startup, and network pytest share one isolated DSN."""
    runtime = (test_gate.ROOT / "infrastructure/docker/compose.worker-live-runtime.yml").read_text(encoding="utf-8")
    runner = (test_gate.ROOT / "infrastructure/docker/pytest-network.sh").read_text(encoding="utf-8")

    expected = "${CU_ISOLATED_POSTGRES_USER:-isolated_test}"
    assert runtime.count(expected) == 4
    assert "BRAIN_SCHEMA: ${CU_ISOLATED_BRAIN_SCHEMA:-isolated_test}" in runtime
    assert runtime.count("${CU_ISOLATED_POSTGRES_PASSWORD:?}") == 4
    assert f"postgresql://{expected}" in runner
    assert '. "$repo/infrastructure/docker/local-dev-env.sh"' in runner


def test_worker_live_runtime_mounts_read_only_manifest_for_worker_identity() -> None:
    """The Worker PATH T topology mounts its read-only project identity."""
    runtime = (test_gate.ROOT / "infrastructure/docker/compose.worker-live-runtime.yml").read_text(encoding="utf-8")
    manifest = (test_gate.ROOT / "infrastructure/docker/worker-live-runtime.project.yaml").read_text(encoding="utf-8")

    manifest_path = "/run/contextunity/contextunity.project.yaml"
    fixture_path = "./infrastructure/docker/worker-live-runtime.project.yaml"
    assert "id: phase3-evidence" in manifest
    assert "- phase3-evidence" in manifest
    assert "shield: {enabled: false}" in manifest
    assert runtime.count(f"CU_MANIFEST_PATH: {manifest_path}") == 1
    assert runtime.count(f"source: {fixture_path}") == 1
    assert runtime.count(f"target: {manifest_path}") == 1
    assert runtime.count("read_only: true") == 1


def test_script_is_the_only_executable_test_orchestrator() -> None:
    hook_scripts = list((test_gate.ROOT / "scripts" / "hooks").glob("*.sh"))

    assert hook_scripts == []


def test_ci_routes_split_gate_and_core_owners() -> None:
    workflow = (test_gate.ROOT / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8")

    assert workflow.count("'scripts/test_gate*.py'") >= 2
    tooling_filter = workflow.split("            tooling:\n", 1)[1].split("            docs:\n", 1)[0]
    assert "              - 'scripts/test_writer_gates.py'\n" in tooling_filter
    assert "build-tooling-tests:" in workflow


def test_filter_errors_and_warnings_isolates_diagnostics_and_ignores_noise() -> None:
    clean_output = (
        ".............                                                            [100%]\n"
        "13 passed in 0.61s\n"
        "0 errors, 0 warnings, 0 notes\n"
        "All checks passed!\n"
        "5 files already formatted\n"
    )
    assert test_gate.filter_errors_and_warnings(clean_output, 0) == []

    pytest_failure = (
        "..F..........                                                            [100%]\n"
        "=================================== FAILURES ===================================\n"
        "_______________________________ test_django_boot _______________________________\n"
        "tests/test_django_imports.py:45: in test_django_boot\n"
        "    assert False\n"
        "E   assert False\n"
        "=========================== short test summary info ============================\n"
        "FAILED tests/test_django_imports.py::test_django_boot - assert False\n"
        "========================= 1 failed, 12 passed in 0.50s =========================\n"
    )
    filtered_pytest = test_gate.filter_errors_and_warnings(pytest_failure, 1)
    assert any("FAILURES" in line for line in filtered_pytest)
    assert any("FAILED tests/test_django_imports.py::test_django_boot" in line for line in filtered_pytest)
    assert not any("..F.........." in line for line in filtered_pytest)

    ruff_error = "packages/core/src/foo.py:10:5: F401 [*] 'sys' imported but unused\nFound 1 error.\n"
    filtered_ruff = test_gate.filter_errors_and_warnings(ruff_error, 1)
    assert "Found 1 error." in filtered_ruff

    pyright_warning = "/home/user/file.py:15:5 - warning: Function name should use lowercase\n1 warning, 0 errors\n"
    filtered_pyright = test_gate.filter_errors_and_warnings(pyright_warning, 1)
    assert any("warning:" in line for line in filtered_pyright)


def test_staged_logs_errors_and_reports_file_link_on_failure(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    log_file = tmp_path / "pre-commit.log"
    monkeypatch.setattr(test_gate, "PRE_COMMIT_LOG", log_file)
    monkeypatch.setattr(test_gate, "staged_paths", lambda: ["scripts/test_gate.py"])
    monkeypatch.setattr(test_gate, "uv", lambda: ["uv", "run"])

    def fail_ruff(command: Sequence[str], **_kwargs: object) -> int:
        if "ruff" in command and "check" in command:
            if test_gate.active_log is not None:
                with open(test_gate.active_log, "a", encoding="utf-8") as f:
                    f.write("scripts/test_gate.py:1:1: F401 'os' imported\nFound 1 error.\n")
            test_gate.logged_failures.append(
                (command, 1, ["scripts/test_gate.py:1:1: F401 'os' imported", "Found 1 error."])
            )
            return 1
        return 0

    monkeypatch.setattr(test_gate, "run", fail_ruff)

    exit_code = test_gate.run_staged(keep_going=False)
    assert exit_code == 1

    captured = capsys.readouterr()
    assert "✗ staged quality gate failed." in captured.err
    assert f"Log: file://{log_file.resolve()}" in captured.err
    assert log_file.is_file()
    log_content = log_file.read_text(encoding="utf-8")
    assert "Found 1 error." in log_content
