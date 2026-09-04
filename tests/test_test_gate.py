"""Behavioral contracts for the repository's single test entrypoint."""

from __future__ import annotations

import os
import subprocess
import sys
from io import StringIO
from pathlib import Path

import pytest

from scripts import test_gate


@pytest.mark.parametrize(
    ("paths", "all_lightweight", "owners", "resources", "forge_mcp"),
    [
        (("docs/guide.md",), False, (), (), False),
        (("packages/core/src/contextunity/core/runtime.py",), False, ("core",), (), False),
        (("scripts/test_gate.py",), False, ("root",), (), False),
        (("conftest.py",), False, test_gate.ALL_OWNERS, (), False),
        (("services/forge/tests/mcp/conftest.py",), False, ("forge",), (), True),
        (("unexpected/runtime.py",), False, test_gate.ALL_OWNERS, (), False),
        (("services/brain/src/contextunity/brain/storage/store.py",), False, ("brain",), ("brain",), False),
        (("services/router/src/contextunity/router/cortex/checkpoint.py",), False, ("router",), ("router",), False),
        (
            ("extensions/commerce/src/contextunity/commerce/catalogue/models.py",),
            False,
            ("commerce",),
            ("commerce",),
            False,
        ),
        (
            ("extensions/rag/tests/integration_live/test_postgres_fixture_transfer.py",),
            False,
            ("rag",),
            ("rag",),
            False,
        ),
        (("services/forge/tests/support/worker_authority_harness.py",), False, ("forge",), (), True),
        (("docs/guide.md",), True, test_gate.ALL_OWNERS, (), False),
    ],
)
def test_classify_preserves_owner_resource_and_heavy_boundaries(
    paths: tuple[str, ...],
    all_lightweight: bool,
    owners: tuple[str, ...],
    resources: tuple[str, ...],
    forge_mcp: bool,
) -> None:
    assert test_gate.classify(paths, all_lightweight=all_lightweight) == test_gate.Selection(
        owners, resources, forge_mcp
    )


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
        return ["services/forge/src/contextunity/forge/mcp/server.py"]

    monkeypatch.setattr(test_gate, "_git_lines", fake_git_lines)

    assert test_gate.push_paths() == ["services/forge/src/contextunity/forge/mcp/server.py"]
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


@pytest.mark.parametrize(
    ("mode", "marker"),
    [
        ("mcp-contract", "forge_mcp_contract"),
        ("mcp-component", "forge_mcp_component"),
        ("mcp-code-map", "forge_mcp_code_map"),
        ("mcp-process", "forge_mcp_process"),
        ("mcp-concurrency", "forge_mcp_concurrency"),
    ],
)
def test_named_mcp_mode_selects_registered_marker(
    mode: str,
    marker: str,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    selected: list[str] = []

    def capture(value: str) -> int:
        selected.append(value)
        return 0

    monkeypatch.setattr(sys, "argv", ["test_gate.py", mode])
    monkeypatch.setattr(test_gate, "run_mcp_group", capture)

    assert test_gate.main() == 0
    assert selected == [marker]


def test_pytest_command_has_quiet_strict_bounded_defaults(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(test_gate, "uv", lambda: ["uv", "run"])
    monkeypatch.setenv("CU_PYTEST_TIMEOUT_SECONDS", "17")

    command = test_gate.pytest_command("tests/test_test_gate.py")

    assert command[:4] == ["uv", "run", "--all-packages", "pytest"]
    assert command[-4:] == ["-q", "--tb=line", "--strict-markers", "--timeout=17"]


def test_run_owners_keeps_integration_and_mcp_out_of_ordinary_pytest(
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
    assert all(test_gate.RELEASE_NODE not in command for command in commands)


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


def test_run_mcp_uses_process_backend_and_cli_stages(monkeypatch: pytest.MonkeyPatch) -> None:
    commands: list[tuple[str, ...]] = []
    monkeypatch.setattr(test_gate, "uv", lambda: ["uv", "run"])

    def capture(command: list[str], **_kwargs: object) -> int:
        commands.append(tuple(command))
        return 0

    monkeypatch.setattr(test_gate, "run", capture)

    assert test_gate.run_mcp() == 0
    assert len(commands) == 3
    assert "test_sigstop_lock_holder_fails_within_the_bounded_wait" in " ".join(commands[0])
    assert "services/forge/tests/mcp" in commands[1]
    assert "tests/integration/cli/test_worker_authority_takeover.py" in commands[2]


def test_mcp_contract_gate_is_bounded_to_fast_contract_modules(monkeypatch: pytest.MonkeyPatch) -> None:
    commands: list[tuple[str, ...]] = []
    monkeypatch.setattr(test_gate, "uv", lambda: ["uv", "run"])

    def capture(command: list[str], **_kwargs: object) -> int:
        commands.append(tuple(command))
        return 0

    monkeypatch.setattr(test_gate, "run", capture)

    assert test_gate.run_mcp_group("forge_mcp_contract") == 0
    assert len(commands) == 1
    assert "services/forge/tests/mcp" in commands[0]
    assert "forge_mcp_contract and not forge_release" in commands[0]


def test_ordinary_pre_push_never_runs_live_resources(monkeypatch: pytest.MonkeyPatch) -> None:
    mcp_markers: list[str] = []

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

    def capture_mcp(marker: str) -> int:
        mcp_markers.append(marker)
        return 0

    monkeypatch.setattr(sys, "argv", ["test_gate.py", "pre-push"])
    monkeypatch.setattr(sys, "stdin", StringIO(""))
    monkeypatch.setattr(
        test_gate,
        "push_paths",
        lambda: [
            "tests/integration/brain/postgres/test_v1_alembic_clean_live.py",
            "services/forge/src/contextunity/forge/mcp/server.py",
        ],
    )
    monkeypatch.setattr(test_gate, "run_owners", pass_owners)
    monkeypatch.setattr(test_gate, "run_mcp_group", capture_mcp)
    monkeypatch.setattr(test_gate, "live_postgres", fail_live)

    assert test_gate.main() == 0
    assert mcp_markers == ["forge_mcp_contract"]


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
    monkeypatch.setattr(test_gate, "isolated_postgres", fail_postgres)
    monkeypatch.setattr(test_gate, "live_router", capture_router)

    assert test_gate.main() == 0
    assert resources == ["router"]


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
        if environment is not None:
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
    with test_gate.isolated_postgres(
        user="contextunity",
        password="contextunity_dev",
        database="contextunity",
    ) as dsn:
        assert dsn.endswith("@127.0.0.1:35432/contextunity")

    assert any("up" in call for call in calls)
    assert any("down" in call for call in calls)
    assert any(environment["CU_ISOLATED_POSTGRES_USER"] == "contextunity" for environment in docker_environments)


def test_worker_live_mode_fails_closed_without_secret(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("CU_COMPOSE_E2E", raising=False)
    monkeypatch.delenv("CU_PLATFORM_SECRET", raising=False)

    with pytest.raises(RuntimeError, match="CU_PLATFORM_SECRET"):
        test_gate.live_worker()


def test_script_is_the_only_executable_test_orchestrator() -> None:
    hook_scripts = list((test_gate.ROOT / "scripts" / "hooks").glob("*.sh"))

    assert hook_scripts == []
    assert test_gate.RELEASE_NODE.endswith("test_clean_current_checkout_code_map_stays_within_storage_budget")


def test_ci_routes_split_gate_and_extension_owners() -> None:
    workflow = (test_gate.ROOT / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8")

    assert workflow.count("'scripts/test_gate*.py'") >= 2
    tooling_filter = workflow.split("            tooling:\n", 1)[1].split("            docs:\n", 1)[0]
    assert "              - 'scripts/test_writer_gates.py'\n" in tooling_filter
    assert "build-tooling-tests:" in workflow
    assert "build-extensions:" in workflow
    for owner in ("commerce", "rag", "spatial"):
        assert f"needs.changes.outputs.{owner} == 'true'" in workflow
    assert workflow.count("not forge_release") >= 2
