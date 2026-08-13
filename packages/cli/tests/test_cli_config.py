"""Tests for CliConfig model and config loading."""

from __future__ import annotations

import os
import textwrap
from pathlib import Path
from types import SimpleNamespace

import pytest
from contextunity.cli.config import CliConfig, CliSection, ForgeSection, get_cli_config, reset_cli_config
from pydantic import ValidationError
from typer.testing import CliRunner


class TestCliSection:
    """Tests for CliSection defaults and overrides."""

    def test_defaults(self) -> None:
        section = CliSection()
        assert section.default_target == "local"

    def test_custom_target(self) -> None:
        section = CliSection(default_target="stack:staging")
        assert section.default_target == "stack:staging"


class TestCliConfig:
    """Tests for CliConfig model."""

    def test_defaults(self) -> None:
        """CliConfig with no input has sensible defaults."""
        config = CliConfig()
        assert config.cli.default_target == "local"
        assert config.shield.enabled is False
        assert config.shield.url == ""

    def test_cli_section_override(self) -> None:
        """CliConfig accepts nested cli: section."""
        config = CliConfig(cli={"default_target": "stack:prod"})
        assert config.cli.default_target == "stack:prod"

    def test_inherits_shared_config(self) -> None:
        """CliConfig inherits platform fields from ServiceConfig."""
        config = CliConfig(local_mode=True)
        assert config.local_mode is True
        assert config.shield_url == ""

    def test_extra_fields_ignored(self) -> None:
        """CliConfig ignores unknown service sections (brain:, router:, etc.)."""
        config = CliConfig(
            cli={"default_target": "local"},
            brain={"grpc_port": 50051},
            router={"grpc_port": 50050},
        )
        assert config.cli.default_target == "local"
        # Extra fields are silently ignored (ServiceConfig has extra="ignore")
        assert not hasattr(config, "brain")


class TestForgeCapacityConfig:
    def test_defaults(self) -> None:
        section = ForgeSection()

        assert section.mcp_capacity_global == 12
        assert section.mcp_capacity_heavy == 2
        assert section.mcp_capacity_long_poll == 4

    @pytest.mark.parametrize(
        ("field", "value"),
        [
            ("mcp_capacity_global", 0),
            ("mcp_capacity_global", 65),
            ("mcp_capacity_heavy", 0),
            ("mcp_capacity_long_poll", 0),
        ],
    )
    def test_rejects_out_of_bounds_values(self, field: str, value: int) -> None:
        with pytest.raises(ValidationError):
            ForgeSection.model_validate({field: value})

    @pytest.mark.parametrize("field", ["mcp_capacity_heavy", "mcp_capacity_long_poll"])
    def test_rejects_class_limit_above_global(self, field: str) -> None:
        values = {
            "mcp_capacity_global": 3,
            "mcp_capacity_heavy": 1,
            "mcp_capacity_long_poll": 1,
            field: 4,
        }
        with pytest.raises(ValidationError, match="must not exceed"):
            ForgeSection.model_validate(values)

    @pytest.mark.parametrize(
        ("field", "value"),
        [
            ("code_map_refresh_quiet_delay_ms", -1),
            ("code_map_refresh_quiet_delay_ms", 5001),
            ("code_map_refresh_max_delay_ms", -1),
            ("code_map_refresh_max_delay_ms", 30001),
            ("jobs_idle_poll_ms", 49),
            ("jobs_idle_poll_ms", 5001),
        ],
    )
    def test_rejects_scheduling_values_outside_strict_bounds(self, field: str, value: int) -> None:
        with pytest.raises(ValidationError):
            ForgeSection.model_validate({field: value})

    def test_rejects_refresh_max_delay_below_quiet_delay(self) -> None:
        with pytest.raises(ValidationError, match="must not be less than quiet delay"):
            ForgeSection.model_validate(
                {
                    "code_map_refresh_quiet_delay_ms": 501,
                    "code_map_refresh_max_delay_ms": 500,
                }
            )

    def test_accepts_zero_refresh_debounce(self) -> None:
        section = ForgeSection.model_validate(
            {
                "code_map_refresh_quiet_delay_ms": 0,
                "code_map_refresh_max_delay_ms": 0,
            }
        )

        assert section.code_map_refresh_quiet_delay_ms == 0
        assert section.code_map_refresh_max_delay_ms == 0


def test_local_service_commands_use_cli_owned_process_assembly() -> None:
    from contextunity.cli.local.env import build_service_command

    brain_command, _ = build_service_command("brain")
    forge_command, _ = build_service_command("forge")

    assert brain_command[-2:] == ["contextunity.cli.local.service_process", "brain"]
    assert "contextunity.brain.service.local" not in brain_command
    assert "contextunity.cli.local.forge_process" in forge_command
    assert "contextunity.forge" not in forge_command


def test_local_up_rejects_removed_mcp_flag(monkeypatch: pytest.MonkeyPatch) -> None:
    """The platform command cannot select an MCP lifecycle."""
    from contextunity.cli import main

    monkeypatch.setattr(main, "_local_up", lambda *, profile=None: pytest.fail("parser must reject --mcp"))

    result = CliRunner().invoke(main.app, ["local", "up", "--mcp"])

    assert result.exit_code == 2
    assert "No such option: --mcp" in result.output


def test_local_mcp_http_selects_dedicated_http_lifecycle(monkeypatch: pytest.MonkeyPatch) -> None:
    """Only the explicit MCP command may select the HTTP supervisor lifecycle."""
    from contextunity.cli import local, main

    events: list[str] = []

    class _Supervisor:
        def __init__(self, *, dev_mode: bool, mcp_mode: bool) -> None:
            events.append(f"init:{dev_mode}:{mcp_mode}")

        async def run_mcp_forever(self) -> None:
            events.append("http")

    monkeypatch.setattr("contextunity.cli.local.credentials_gate.ensure_local_auth_ready", lambda: None)
    monkeypatch.setattr("contextunity.cli.local.dev_mode.dev_mode_enabled", lambda: False)
    monkeypatch.setattr(local, "LocalSupervisor", _Supervisor)

    result = CliRunner().invoke(main.app, ["local", "mcp", "--http"])

    assert result.exit_code == 0, result.output
    assert events == ["init:False:True", "http"]


def test_local_mcp_stdio_does_not_require_operator_credentials(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Trusted stdio uses its private runtime secret, not operator credentials."""
    from contextunity.cli import main

    monkeypatch.setattr(
        "contextunity.cli.local.credentials_gate.ensure_local_auth_ready",
        lambda: pytest.fail("stdio must not enter operator credential readiness"),
    )
    monkeypatch.setattr("contextunity.cli.local.mcp.run_local_mcp_stdio", lambda: 0)

    result = CliRunner().invoke(main.app, ["local", "mcp"])

    assert result.exit_code == 0, result.output


def test_explicit_http_mcp_starts_generic_jobs_worker(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The explicit HTTP MCP owner starts its bounded worker before Forge."""
    from contextunity.cli.local import forge

    monkeypatch.setattr(
        "contextunity.cli.config.get_cli_config",
        lambda: SimpleNamespace(forge=SimpleNamespace(mcp_port=8301)),
    )
    monkeypatch.setattr(
        forge,
        "_build_forge_env",
        lambda **_: {
            "CU_FORGE_MCP_BEARER": "local-token",
            "FORGE_DOCS_SERVICE_BEARER": "service-token",
        },
    )
    spawned: list[tuple[str, dict[str, str]]] = []

    def spawn(**kwargs: object) -> None:
        name = str(kwargs["name"])
        env = kwargs["env"]
        subprocesses = kwargs["subprocesses"]
        assert isinstance(env, dict)
        assert isinstance(subprocesses, dict)
        spawned.append((name, dict(env)))
        if name == forge.FORGE_JOBS_WORKER_NAME:
            pass_fds = kwargs["pass_fds"]
            assert isinstance(pass_fds, tuple)
            os.write(pass_fds[0], b'{"schema":1,"state":"active"}\n')
        subprocesses[name] = SimpleNamespace(poll=lambda: None)

    monkeypatch.setattr(forge, "_spawn_forge_subprocess", spawn)
    monkeypatch.setattr(forge, "build_service_command", lambda _: (["forge-mcp"], None))

    forge.start_forge_mcp_service(
        mode="embedded",
        env_overrides={},
        subprocesses={},
        reader_tasks={},
        stream_output_fn=lambda *_: None,
    )

    assert [name for name, _env in spawned] == ["forge-jobs-worker", "forge-mcp"]
    worker_env = spawned[0][1]
    mcp_env = spawned[1][1]
    assert mcp_env["CU_FORGE_MCP_BEARER"] == "local-token"
    readiness_fd = worker_env.pop("CU_FORGE_JOBS_READINESS_FD")
    assert readiness_fd.isdecimal()
    assert worker_env == {"FORGE_DOCS_SERVICE_BEARER": "service-token"}
    assert "CU_FORGE_MCP_BEARER" not in worker_env


def test_mcp_runtime_override_rejects_missing_operator_bearer(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """An explicit MCP launch must fail instead of reporting a skipped server."""
    from contextunity.cli.local import forge
    from contextunity.core.exceptions import ConfigurationError

    monkeypatch.setattr(
        "contextunity.cli.config.get_cli_config",
        lambda: SimpleNamespace(forge=SimpleNamespace(mcp_port=8301)),
    )
    monkeypatch.setattr(forge, "_build_forge_env", lambda **_: {})

    with pytest.raises(ConfigurationError, match="operator credentials"):
        forge.start_forge_mcp_service(
            mode="embedded",
            env_overrides={},
            subprocesses={},
            reader_tasks={},
            stream_output_fn=lambda *_: None,
        )


def test_forge_config_rejects_removed_mcp_enabled_switch() -> None:
    with pytest.raises(ValidationError, match="mcp_enabled"):
        _ = CliConfig(forge={"mcp_enabled": True})


def test_stdio_mcp_acquires_and_releases_shared_brain_lease(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Codex stdio launcher brackets Forge with one shared Brain lease."""
    from contextunity.cli.local import mcp, mcp_brain_runtime

    monkeypatch.setattr(
        "contextunity.cli.config.get_cli_config",
        lambda: SimpleNamespace(
            dev_mode=False,
            brain_url="localhost:50051",
            shield=SimpleNamespace(enabled=False, url=""),
            redis=SimpleNamespace(enabled=False, url=""),
            security=SimpleNamespace(project_secret="", platform_secret=""),
            forge=SimpleNamespace(
                mcp_brain_port=50151,
                mcp_brain_read_deadline_ms=30_000,
                mcp_brain_runtime_dir=Path("/runtime/contextunity-test"),
                mcp_capacity_global=12,
                mcp_capacity_heavy=2,
                mcp_capacity_long_poll=4,
                code_map_refresh_quiet_delay_ms=300,
                code_map_refresh_max_delay_ms=2000,
                jobs_idle_poll_ms=100,
                code_map_cache_reuse_enabled=False,
            ),
        ),
    )
    released = False

    class FakeLease:
        lease_id = "test-write-lease"
        write_enabled = True

        @staticmethod
        def runtime_alive() -> bool:
            return True

        def release(self) -> None:
            nonlocal released
            released = True

    monkeypatch.setattr(
        mcp_brain_runtime,
        "acquire_brain_lease",
        lambda endpoint, *, runtime_dir, brain_env_overrides=None: (
            FakeLease() if endpoint == "127.0.0.1:50151" and runtime_dir == Path("/runtime/contextunity-test") else None
        ),
    )
    monkeypatch.setattr(mcp_brain_runtime, "local_mcp_platform_secret", lambda *_a, **_k: "s" * 64)
    monkeypatch.setattr(mcp, "mint_local_forge_docs_service_bearer", lambda **_k: "service-token")
    monkeypatch.setattr(mcp, "_credential_restart_delay", lambda _bearer: 86_100.0)
    monkeypatch.setattr(
        mcp,
        "build_service_command",
        lambda name: (["python", "-m", "contextunity.forge", "mcp", "--http"], None),
    )
    monkeypatch.setattr(
        mcp,
        "build_forge_subprocess_env",
        lambda **_: {
            "CU_FORGE_BOOTSTRAP_BEARER": "operator-token",
            "FORGE_DOCS_SERVICE_BEARER": "service-token",
        },
    )
    docs_worker = SimpleNamespace(poll=lambda: None)
    stopped_workers: list[object] = []
    monkeypatch.setattr(mcp, "_start_docs_worker", lambda _env: (docs_worker, "active"))
    monkeypatch.setattr(mcp, "_terminate_docs_worker", stopped_workers.append)
    captured: dict[str, object] = {}
    monkeypatch.setattr(
        mcp,
        "_run_forge_with_supervision",
        lambda command, **_kwargs: captured.update(command=command) or 0,
    )

    assert mcp.run_local_mcp_stdio() == 0
    command = captured["command"]
    assert isinstance(command, list)
    assert command[:4] == ["python", "-m", "contextunity.forge", "mcp"]
    assert len(command) == 5
    assert command[4].startswith("--supervised-stdio-fd=")
    assert stopped_workers == [docs_worker]
    assert released is True


def test_stdio_mcp_releases_shared_brain_when_forge_exits(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Forge exit releases the borrower without assuming process ownership."""
    from contextunity.cli.local import mcp, mcp_brain_runtime

    monkeypatch.setattr(
        "contextunity.cli.config.get_cli_config",
        lambda: SimpleNamespace(
            dev_mode=False,
            brain_url="localhost:50051",
            shield=SimpleNamespace(enabled=False, url=""),
            redis=SimpleNamespace(enabled=False, url=""),
            security=SimpleNamespace(project_secret="", platform_secret=""),
            forge=SimpleNamespace(
                mcp_brain_port=50151,
                mcp_brain_read_deadline_ms=30_000,
                mcp_brain_runtime_dir=Path("/runtime/contextunity-test"),
                mcp_capacity_global=12,
                mcp_capacity_heavy=2,
                mcp_capacity_long_poll=4,
                code_map_refresh_quiet_delay_ms=300,
                code_map_refresh_max_delay_ms=2000,
                jobs_idle_poll_ms=100,
                code_map_cache_reuse_enabled=False,
            ),
        ),
    )
    commands: list[str] = []
    monkeypatch.setattr(
        mcp,
        "build_service_command",
        lambda name: ([name], None),
    )
    monkeypatch.setattr(
        mcp,
        "build_forge_subprocess_env",
        lambda **_: {
            "CU_FORGE_BOOTSTRAP_BEARER": "operator-token",
            "FORGE_DOCS_SERVICE_BEARER": "service-token",
        },
    )
    docs_worker = SimpleNamespace(poll=lambda: None)
    stopped_workers: list[object] = []
    monkeypatch.setattr(mcp, "_start_docs_worker", lambda _env: (docs_worker, "active"))
    monkeypatch.setattr(mcp, "_terminate_docs_worker", stopped_workers.append)
    released = False

    class FakeLease:
        lease_id = "test-write-lease"
        write_enabled = True

        @staticmethod
        def runtime_alive() -> bool:
            return True

        def release(self) -> None:
            nonlocal released
            released = True

    monkeypatch.setattr(
        mcp_brain_runtime,
        "acquire_brain_lease",
        lambda _endpoint, *, runtime_dir, brain_env_overrides=None: (
            FakeLease() if runtime_dir == Path("/runtime/contextunity-test") else None
        ),
    )
    monkeypatch.setattr(mcp_brain_runtime, "local_mcp_platform_secret", lambda *_a, **_k: "s" * 64)
    monkeypatch.setattr(mcp, "mint_local_forge_docs_service_bearer", lambda **_k: "service-token")
    monkeypatch.setattr(mcp, "_credential_restart_delay", lambda _bearer: 86_100.0)
    monkeypatch.setattr(
        mcp,
        "_run_forge_with_supervision",
        lambda command, **_kwargs: commands.append(command[0]) or 0,
    )

    assert mcp.run_local_mcp_stdio() == 0
    assert commands == ["forge-mcp"]
    assert stopped_workers == [docs_worker]
    assert released is True


class TestCliConfigFromYaml:
    """Tests for loading CliConfig from YAML files."""

    def test_load_from_yaml(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        """CliConfig loads from contextunity.yml via standard factory."""
        config_file = tmp_path / "contextunity.yml"
        config_file.write_text(
            textwrap.dedent("""\
            redis:
              enabled: false
            cli:
              default_target: local
            brain:
              grpc_port: 50051
        """)
        )

        monkeypatch.setenv("CU_CONFIG_DIR", str(tmp_path))
        # Clear any cached singleton
        reset_cli_config()

        config = get_cli_config()
        assert config.cli.default_target == "local"
        assert config.redis.enabled is False

        # Cleanup
        reset_cli_config()

    def test_mcp_runtime_base_dir_resolves_through_cli_config(
        self,
        tmp_path: Path,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        config_dir = tmp_path / "config"
        config_dir.mkdir()
        (config_dir / "contextunity.yml").write_text("{}\n")
        runtime_base = tmp_path / "runtime"
        monkeypatch.setenv("CU_CONFIG_DIR", str(config_dir))
        monkeypatch.setenv("CU_FORGE_MCP_BRAIN_PORT", "51151")
        monkeypatch.setenv("CU_FORGE_MCP_CAPACITY_GLOBAL", "24")
        monkeypatch.setenv("CU_FORGE_MCP_CAPACITY_HEAVY", "3")
        monkeypatch.setenv("CU_FORGE_MCP_CAPACITY_LONG_POLL", "6")
        monkeypatch.setenv("CU_FORGE_MCP_RUNTIME_BASE_DIR", f"  {runtime_base}  ")
        brain_sqlite_path = tmp_path / "brain-mcp.sqlite3"
        monkeypatch.setenv("CU_BRAIN_SQLITE_PATH", str(brain_sqlite_path))
        reset_cli_config()

        config = get_cli_config()

        assert config.forge.mcp_runtime_base_dir == runtime_base
        assert config.forge.mcp_brain_port == 51151
        assert config.forge.mcp_capacity_global == 24
        assert config.forge.mcp_capacity_heavy == 3
        assert config.forge.mcp_capacity_long_poll == 6
        assert config.forge.mcp_brain_sqlite_path == brain_sqlite_path
        assert config.forge.mcp_brain_runtime_dir.parent == runtime_base
        assert config.forge.mcp_brain_runtime_dir.name.startswith("contextunity-")
        reset_cli_config()

    @pytest.mark.parametrize("runtime_base", ["runtime", "~/runtime", "   "])
    def test_mcp_runtime_base_dir_rejects_non_absolute_values(
        self,
        runtime_base: str,
    ) -> None:
        with pytest.raises(ValidationError, match="mcp_runtime_base_dir"):
            ForgeSection.model_validate({"mcp_runtime_base_dir": runtime_base})

    def test_load_custom_target(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        """CliConfig reads custom default_target from YAML."""
        config_file = tmp_path / "contextunity.yml"
        config_file.write_text(
            textwrap.dedent("""\
            cli:
              default_target: stack:staging
        """)
        )

        monkeypatch.setenv("CU_CONFIG_DIR", str(tmp_path))
        reset_cli_config()

        config = get_cli_config()
        assert config.cli.default_target == "stack:staging"

        reset_cli_config()

    def test_missing_cli_section_uses_defaults(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        """When contextunity.yml has no cli: section, defaults are used."""
        config_file = tmp_path / "contextunity.yml"
        config_file.write_text("redis:\n  enabled: false\n")

        monkeypatch.setenv("CU_CONFIG_DIR", str(tmp_path))
        reset_cli_config()

        config = get_cli_config()
        assert config.cli.default_target == "local"
        assert config.shield.enabled is False

        reset_cli_config()

    def test_external_service_sections(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        """CliConfig reads shield external service flags from YAML."""
        config_file = tmp_path / "contextunity.yml"
        config_file.write_text(
            textwrap.dedent(
                """\
                shield:
                  enabled: true
                  url: shield.remote:50054
                """
            )
        )

        monkeypatch.setenv("CU_CONFIG_DIR", str(tmp_path))
        reset_cli_config()

        config = get_cli_config()
        assert config.shield.enabled is True
        assert config.shield.url == "shield.remote:50054"

        reset_cli_config()


class TestExternalServiceSection:
    """Strict shield integration rules."""

    def test_url_without_explicit_enabled_stays_off(self) -> None:
        """Omitting enabled defaults to false; URL alone does not enable wiring."""
        config = CliConfig(shield={"url": "shield.example:50054"})
        assert config.shield.enabled is False
        assert config.shield.url == "shield.example:50054"

    def test_enabled_true_requires_non_empty_url(self) -> None:
        with pytest.raises(ValidationError):
            CliConfig(shield={"enabled": True, "url": ""})

    def test_unknown_keys_rejected_under_shield(self) -> None:
        with pytest.raises(ValidationError):
            CliConfig(shield={"enabled": False, "url": "", "typo_field": True})


class TestCliConfigSingleton:
    """Tests for singleton lifecycle."""

    def test_singleton_returns_same_instance(self) -> None:
        """get_cli_config returns the same instance on repeated calls."""
        reset_cli_config()
        a = get_cli_config()
        b = get_cli_config()
        assert a is b
        reset_cli_config()

    def test_reset_creates_new_instance(self) -> None:
        """reset_cli_config forces a new instance on next get."""
        reset_cli_config()
        a = get_cli_config()
        reset_cli_config()
        b = get_cli_config()
        assert a is not b
        reset_cli_config()


def test_local_docs_credential_forces_restart_before_expiry() -> None:
    from contextunity.cli.local import forge, mcp

    bearer = forge.mint_local_forge_docs_service_bearer(platform_secret="s" * 64)
    delay = mcp._credential_restart_delay(bearer)

    assert 86_000 < delay <= 86_100
