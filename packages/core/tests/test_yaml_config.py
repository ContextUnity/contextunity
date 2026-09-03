"""YAML/TOML discovery, secret stripping, and load_service_config override seams."""

from __future__ import annotations

from pathlib import Path
from typing import Literal

import pytest
import yaml
from contextunity.core.config import (
    ServiceConfig,
    SharedConfig,
    load_config_file,
    load_service_config,
    read_service_file,
)
from contextunity.core.exceptions import ConfigurationError
from contextunity.core.types import JsonDict
from pydantic import BaseModel, Field, ValidationError

_LOADER = "contextunity.core.config.loader"


class DemoModelsConfig(BaseModel):
    default_llm: str = "default-model"
    fallback_llms: list[str] = Field(default_factory=list)


class DemoRouterConfig(BaseModel):
    port: int = 9000
    tenants: list[str] = Field(default_factory=list)


class DemoServiceConfig(ServiceConfig):
    demo_port: int = Field(default=9090)
    demo_name: str = Field(default="demo")
    demo_debug: bool = Field(default=False)
    models: DemoModelsConfig = Field(default_factory=DemoModelsConfig)
    router: DemoRouterConfig = Field(default_factory=DemoRouterConfig)


class _RequiredDemoConfig(DemoServiceConfig):
    required_token: str


def _compose_service_config(monkeypatch: pytest.MonkeyPatch, tmp_path: Path, contents: str = "") -> Path:
    for name in (
        "LOG_LEVEL",
        "REDIS_ENABLED",
        "REDIS_URL",
        "SERVICE_NAME",
        "SERVICE_VERSION",
        "DEV_MODE",
        "CU_CONFIG_DIR",
        "CONTEXTUNITY_CONFIG_DIR",
        "CU_DEMO_CONFIG_FILE",
        "DEMO_HOST",
        "DEMO_PORT",
    ):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.chdir(tmp_path)
    (tmp_path / ".env").write_text("", encoding="utf-8")
    config_path = tmp_path / "demo.yml"
    config_path.write_text(contents, encoding="utf-8")
    return config_path


def _clear_discovery_env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("CU_DEMO_CONFIG_FILE", raising=False)
    monkeypatch.delenv("CU_CONTEXTUNITY_CONFIG_FILE", raising=False)
    monkeypatch.delenv("CU_CONFIG_DIR", raising=False)
    monkeypatch.delenv("CONTEXTUNITY_CONFIG_DIR", raising=False)


class TestServiceConfig:
    def test_extra_allowed(self) -> None:
        cfg = ServiceConfig.model_validate({"unknown_field": "ok"})
        assert isinstance(cfg, SharedConfig)
        assert "unknown_field" not in cfg.model_dump()
        assert cfg.brain_url == "localhost:50051"


class TestReadServiceFile:
    @pytest.mark.parametrize(
        "case",
        [
            "empty",
            "system_yaml",
            "system_toml",
            "yaml_over_toml",
            "env_file",
            "cu_config_dir",
            "cwd_default",
            "cwd_over_system",
            "fallback_dirs",
            "cu_config_dir_over_fallback",
        ],
    )
    def test_discovery_precedence(self, case: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        _clear_discovery_env(monkeypatch)
        missing = tmp_path / "missing"
        system = tmp_path / "system"
        cwd = tmp_path / "cwd"
        fallback = tmp_path / "fallback"
        override = tmp_path / "override"
        for directory in (system, cwd, fallback, override):
            directory.mkdir()
        monkeypatch.setattr(f"{_LOADER}.SYSTEM_CONFIG_DIR", missing)
        monkeypatch.chdir(cwd)

        if case == "empty":
            assert read_service_file("demo") == {}
            return

        if case == "system_yaml":
            (system / "demo.yml").write_text("log_level: DEBUG\ndemo_port: 7070\n", encoding="utf-8")
            monkeypatch.setattr(f"{_LOADER}.SYSTEM_CONFIG_DIR", system)
            result = read_service_file("demo")
            assert result["log_level"] == "DEBUG"
            assert result["demo_port"] == 7070
            return

        if case == "system_toml":
            (system / "demo.toml").write_text(
                'log_level = "DEBUG"\ndemo_port = 8080\ndemo_name = "from-toml"\n',
                encoding="utf-8",
            )
            monkeypatch.setattr(f"{_LOADER}.SYSTEM_CONFIG_DIR", system)
            result = read_service_file("demo")
            assert result["demo_port"] == 8080
            assert result["demo_name"] == "from-toml"
            return

        if case == "yaml_over_toml":
            (system / "demo.yml").write_text("demo_port: 7070\n", encoding="utf-8")
            (system / "demo.toml").write_text("demo_port = 8080\n", encoding="utf-8")
            monkeypatch.setattr(f"{_LOADER}.SYSTEM_CONFIG_DIR", system)
            assert read_service_file("demo")["demo_port"] == 7070
            return

        if case == "env_file":
            env_yaml = tmp_path / "from-env.yml"
            env_yaml.write_text("demo_name: from-env-file\n", encoding="utf-8")
            (cwd / "demo.yml").write_text("demo_name: from-cwd\n", encoding="utf-8")
            (system / "demo.yml").write_text("demo_name: from-system\n", encoding="utf-8")
            monkeypatch.setattr(f"{_LOADER}.SYSTEM_CONFIG_DIR", system)
            monkeypatch.setenv("CU_DEMO_CONFIG_FILE", str(env_yaml))
            assert read_service_file("demo")["demo_name"] == "from-env-file"
            return

        if case == "cu_config_dir":
            (override / "demo.yml").write_text("demo_port: 3333\n", encoding="utf-8")
            monkeypatch.setenv("CU_CONFIG_DIR", str(override))
            assert read_service_file("demo")["demo_port"] == 3333
            return

        if case == "cwd_default":
            (cwd / "demo.yml").write_text("demo_debug: true\n", encoding="utf-8")
            assert read_service_file("demo")["demo_debug"] is True
            return

        if case == "cwd_over_system":
            (system / "demo.yml").write_text("demo_port: 7070\n", encoding="utf-8")
            (cwd / "demo.yml").write_text("demo_port: 9999\n", encoding="utf-8")
            monkeypatch.setattr(f"{_LOADER}.SYSTEM_CONFIG_DIR", system)
            assert read_service_file("demo")["demo_port"] == 9999
            return

        if case == "fallback_dirs":
            cu_dir = cwd / ".contextunity"
            cu_dir.mkdir()
            (cu_dir / "contextunity.yml").write_text("demo_port: 4444\n", encoding="utf-8")
            assert read_service_file("contextunity", fallback_dirs=[cu_dir])["demo_port"] == 4444
            return

        if case == "cu_config_dir_over_fallback":
            (fallback / "demo.yml").write_text("demo_port: 1111\n", encoding="utf-8")
            (override / "demo.yml").write_text("demo_port: 2222\n", encoding="utf-8")
            monkeypatch.setenv("CU_CONFIG_DIR", str(override))
            assert read_service_file("demo", fallback_dirs=[fallback])["demo_port"] == 2222
            return

        raise AssertionError(f"unhandled discovery case: {case}")


class TestLoadConfigFile:
    @pytest.mark.parametrize(
        ("filename", "body", "expected"),
        [
            ("empty.yml", "", {}),
            ("ok.yml", "key: value\nnum: 42\n", {"key": "value", "num": 42}),
            ("ok.toml", 'key = "value"\nnum = 42\n', {"key": "value", "num": 42}),
        ],
    )
    def test_load_config_file_parses_mapping(
        self, tmp_path: Path, filename: str, body: str, expected: JsonDict
    ) -> None:
        path = tmp_path / filename
        path.write_text(body, encoding="utf-8")
        assert load_config_file(path) == expected

    @pytest.mark.parametrize(
        ("filename", "body", "kind"),
        [
            ("list.yml", "- a\n- b\n", "mapping"),
            ("config.json", '{"key": "value"}', "unsupported"),
            ("broken.yml", ":\n  - unterminated", "malformed"),
        ],
    )
    def test_load_config_file_rejects_invalid(
        self,
        tmp_path: Path,
        filename: str,
        body: str,
        kind: Literal["mapping", "unsupported", "malformed"],
    ) -> None:
        path = tmp_path / filename
        path.write_text(body, encoding="utf-8")
        if kind == "malformed":
            with pytest.raises(yaml.YAMLError):
                load_config_file(path)
            return
        match = "Config file must be a JSON mapping" if kind == "mapping" else "Unsupported config file format"
        with pytest.raises(ConfigurationError, match=match):
            load_config_file(path)

    @pytest.mark.parametrize(
        ("filename", "body"),
        [
            (
                "secrets.yml",
                """profiles:
  - - security: removed
      shield_master_key: removed
      shield_encryption_key: removed
      project_secret: removed
      platform_secret: removed
      openai_api_key: removed
      api_key: removed
      secret_key: removed
      private_key: removed
      password: removed
      dsn: removed
      database_url: removed
      shield_secret_dsn: removed
      django_secret_key: removed
      project_secrets: retained
""",
            ),
            (
                "secrets.toml",
                'profiles = [[{ security = "removed", shield_master_key = "removed", '
                'shield_encryption_key = "removed", project_secret = "removed", '
                'platform_secret = "removed", openai_api_key = "removed", api_key = "removed", '
                'secret_key = "removed", private_key = "removed", password = "removed", '
                'dsn = "removed", database_url = "removed", shield_secret_dsn = "removed", '
                'django_secret_key = "removed", project_secrets = "retained" }]]\n',
            ),
        ],
    )
    def test_secret_keys_stripped(self, tmp_path: Path, filename: str, body: str) -> None:
        path = tmp_path / filename
        path.write_text(body, encoding="utf-8")
        result = load_config_file(path)
        assert result == {"profiles": [[{"project_secrets": "retained"}]]}

    @pytest.mark.parametrize(
        ("filename", "body", "expected"),
        [
            (
                "nested-secrets.yml",
                "\n".join(
                    [
                        "services:",
                        "  - name: retained-first",
                        "    api_key: remove-me",
                        "    settings:",
                        "      password: remove-me-too",
                        "      retries: 3",
                        "  - name: retained-second",
                        "    private_key: remove-me",
                        "    enabled: true",
                        "metadata:",
                        "  environment: test",
                        "",
                    ]
                ),
                {
                    "services": [
                        {"name": "retained-first", "settings": {"retries": 3}},
                        {"name": "retained-second", "enabled": True},
                    ],
                    "metadata": {"environment": "test"},
                },
            ),
            (
                "nested-secrets.toml",
                "\n".join(
                    [
                        "services = [",
                        '  { name = "retained-first", api_key = "remove-me", settings = { password = "remove-me-too", retries = 3 } },',
                        '  { name = "retained-second", private_key = "remove-me", enabled = true },',
                        "]",
                        "[metadata]",
                        'environment = "test"',
                        "",
                    ]
                ),
                {
                    "services": [
                        {"name": "retained-first", "settings": {"retries": 3}},
                        {"name": "retained-second", "enabled": True},
                    ],
                    "metadata": {"environment": "test"},
                },
            ),
        ],
    )
    def test_secret_keys_are_stripped_from_mappings_in_lists(
        self, tmp_path: Path, filename: str, body: str, expected: JsonDict
    ) -> None:
        path = tmp_path / filename
        path.write_text(body, encoding="utf-8")

        assert load_config_file(path) == expected


class TestLoadServiceConfig:
    def test_env_file_and_extra_override_order(self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
        _compose_service_config(
            monkeypatch,
            tmp_path,
            "log_level: ERROR\ndemo_port: 5555\ndemo_name: from-file\n",
        )
        monkeypatch.setenv("LOG_LEVEL", "WARNING")
        cfg = load_service_config(
            DemoServiceConfig,
            "demo",
            extra_env={"demo_name": "from-extra"},
        )
        assert cfg.log_level == "WARNING"
        assert cfg.demo_port == 5555
        assert cfg.demo_name == "from-extra"
        assert cfg.demo_debug is False

    def test_explicit_config_path(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        _compose_service_config(monkeypatch, tmp_path)
        config_path = tmp_path / "explicit.yml"
        config_path.write_text("demo_name: from-explicit\n", encoding="utf-8")
        cfg = load_service_config(DemoServiceConfig, "demo", config_path=config_path)
        assert cfg.demo_name == "from-explicit"

    def test_nested_overrides_deep_merge_without_wiping_siblings(
        self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ) -> None:
        _compose_service_config(monkeypatch, tmp_path)
        monkeypatch.setenv("CU_DEMO_DEFAULT_LLM", "env-model")
        cfg = load_service_config(
            DemoServiceConfig,
            "demo",
            env_mappings={"CU_DEMO_DEFAULT_LLM": "models.default_llm"},
            extra_env={"models": {"fallback_llms": ["a", "b"]}},
        )
        assert cfg.models.default_llm == "env-model"
        assert cfg.models.fallback_llms == ["a", "b"]

    def test_dotted_extra_env_deep_merge_without_wiping_siblings(
        self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ) -> None:
        _compose_service_config(monkeypatch, tmp_path)
        monkeypatch.setenv("CU_DEMO_ROUTER_PORT", "1234")
        cfg = load_service_config(
            DemoServiceConfig,
            "demo",
            env_mappings={"CU_DEMO_ROUTER_PORT": "router.port"},
            extra_env={"router.tenants": ["tenant-a", "tenant-b"]},
        )
        assert cfg.router.port == 1234
        assert cfg.router.tenants == ["tenant-a", "tenant-b"]

    def test_extra_env_nested_dict_without_existing_parent(
        self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ) -> None:
        _compose_service_config(monkeypatch, tmp_path)
        cfg = load_service_config(
            DemoServiceConfig,
            "demo",
            extra_env={"models": {"fallback_llms": ["a", "b"]}},
        )
        assert cfg.models.fallback_llms == ["a", "b"]

    def test_missing_required_field_fails_closed(self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
        _compose_service_config(monkeypatch, tmp_path)
        with pytest.raises(ValidationError):
            load_service_config(_RequiredDemoConfig, "demo")


pytestmark = pytest.mark.unit
