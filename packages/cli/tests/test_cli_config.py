"""Tests for CliConfig model and config loading."""

from __future__ import annotations

import textwrap
from pathlib import Path
from types import SimpleNamespace

import pytest
from contextunity.cli.config import CliConfig, CliSection, get_cli_config, reset_cli_config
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
    monkeypatch.setattr(
        forge,
        "_spawn_forge_subprocess",
        lambda **kwargs: spawned.append((str(kwargs["name"]), kwargs["env"])),
    )
    monkeypatch.setattr(forge, "build_service_command", lambda _: (["forge-mcp"], None))

    forge.start_forge_mcp_service(
        mode="embedded",
        env_overrides={},
        subprocesses={},
        reader_tasks={},
        stream_output_fn=lambda *_: None,
    )

    assert [name for name, _env in spawned] == ["forge-jobs-worker", "forge-mcp"]
    assert spawned[1][1]["FORGE_MCP_INSECURE"] == "1"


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
                mcp_doc_embeddings_enabled=False,
                mcp_brain_port=50151,
                mcp_brain_runtime_dir=Path("/runtime/contextunity-test"),
            ),
        ),
    )
    released = False

    class FakeLease:
        write_enabled = True

        def release(self) -> None:
            nonlocal released
            released = True

    monkeypatch.setattr(
        mcp_brain_runtime,
        "acquire_brain_lease",
        lambda endpoint, *, runtime_dir: (
            FakeLease() if endpoint == "127.0.0.1:50151" and runtime_dir == Path("/runtime/contextunity-test") else None
        ),
    )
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
    monkeypatch.setattr(mcp, "_start_docs_worker", lambda _env: docs_worker)
    monkeypatch.setattr(mcp, "_terminate_docs_worker", stopped_workers.append)
    captured: dict[str, object] = {}
    monkeypatch.setattr(
        mcp,
        "_run_forge_with_supervision",
        lambda command, **_kwargs: captured.update(command=command) or 0,
    )

    assert mcp.run_local_mcp_stdio() == 0
    assert captured["command"] == ["python", "-m", "contextunity.forge", "mcp"]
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
                mcp_doc_embeddings_enabled=False,
                mcp_brain_port=50151,
                mcp_brain_runtime_dir=Path("/runtime/contextunity-test"),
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
    monkeypatch.setattr(mcp, "_start_docs_worker", lambda _env: docs_worker)
    monkeypatch.setattr(mcp, "_terminate_docs_worker", stopped_workers.append)
    released = False

    class FakeLease:
        write_enabled = True

        def release(self) -> None:
            nonlocal released
            released = True

    monkeypatch.setattr(
        mcp_brain_runtime,
        "acquire_brain_lease",
        lambda _endpoint, *, runtime_dir: FakeLease() if runtime_dir == Path("/runtime/contextunity-test") else None,
    )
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
        monkeypatch.setenv("CU_FORGE_MCP_RUNTIME_BASE_DIR", f"  {runtime_base}  ")
        reset_cli_config()

        config = get_cli_config()

        assert config.forge.mcp_runtime_base_dir == runtime_base
        assert config.forge.mcp_brain_runtime_dir.parent == runtime_base
        assert config.forge.mcp_brain_runtime_dir.name.startswith("contextunity-")
        reset_cli_config()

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
