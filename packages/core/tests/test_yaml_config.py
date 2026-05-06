"""Tests for service configuration infrastructure (YAML + TOML)."""

from __future__ import annotations

import os
import textwrap
from pathlib import Path
from unittest.mock import patch

import pytest
from contextunity.core.config import (
    ServiceConfig,
    SharedConfig,
    _load_config_file,
    _read_service_file,
    get_bool_env,
    get_env,
    load_service_config,
    set_env_default,
)
from pydantic import BaseModel, Field

# ── Helpers & fixtures ───────────────────────────────────────────────


class DemoModelsConfig(BaseModel):
    """Nested demo model for merge regression tests."""

    default_llm: str = "default-model"
    fallback_llms: list[str] = Field(default_factory=list)


class DemoRouterConfig(BaseModel):
    """Nested demo router section for merge regression tests."""

    port: int = 9000
    tenants: list[str] = Field(default_factory=list)


class DemoServiceConfig(ServiceConfig):
    """Minimal service config for testing."""

    demo_port: int = Field(default=9090)
    demo_name: str = Field(default="demo")
    demo_debug: bool = Field(default=False)
    models: DemoModelsConfig = Field(default_factory=DemoModelsConfig)
    router: DemoRouterConfig = Field(default_factory=DemoRouterConfig)


@pytest.fixture()
def yaml_dir(tmp_path: Path) -> Path:
    """Create a temp directory usable as config root."""
    return tmp_path


@pytest.fixture()
def yaml_file(yaml_dir: Path) -> Path:
    """Write a simple YAML config and return the path."""
    p = yaml_dir / "demo.yml"
    p.write_text(
        textwrap.dedent("""\
        log_level: DEBUG
        demo_port: 7070
        demo_name: from-yaml
        """),
        encoding="utf-8",
    )
    return p


@pytest.fixture()
def toml_file(yaml_dir: Path) -> Path:
    """Write a simple TOML config and return the path."""
    p = yaml_dir / "demo.toml"
    p.write_text(
        textwrap.dedent("""\
        log_level = "DEBUG"
        demo_port = 8080
        demo_name = "from-toml"
        """),
        encoding="utf-8",
    )
    return p


# ── ServiceConfig inheritance ────────────────────────────────────────


class TestServiceConfig:
    """Verify ServiceConfig is a proper SharedConfig subclass."""

    def test_inherits_shared_config(self) -> None:
        assert issubclass(ServiceConfig, SharedConfig)

    def test_extra_allowed(self) -> None:
        """ServiceConfig allows unknown fields (extra=ignore)."""
        cfg = ServiceConfig(unknown_field="ok")  # type: ignore[call-arg]
        assert isinstance(cfg, SharedConfig)

    def test_subclass_can_add_fields(self) -> None:
        cfg = DemoServiceConfig(demo_port=1234)
        assert cfg.demo_port == 1234
        # Inherited SharedConfig defaults
        assert cfg.brain_url == "localhost:50051"


# ── _read_service_file ───────────────────────────────────────────────
# Note: code lives in config.loader, so mock paths target that module.

_LOADER = "contextunity.core.config.loader"


class TestReadServiceFile:
    """Test config file discovery chain (YAML + TOML).

    Resolution order: env file > env dir > .contextunity/ > ~/.contextunity/ > /etc/contextunity/
    Files are always named {service}.yml or {service}.toml.
    """

    def test_returns_empty_when_no_file(self) -> None:
        with patch(f"{_LOADER}._SYSTEM_CONFIG_DIR", Path("/nonexistent")):
            with patch.dict(os.environ, {}, clear=True):
                with patch(f"{_LOADER}.Path.cwd", return_value=Path("/nonexistent")):
                    with patch(f"{_LOADER}.Path.home", return_value=Path("/nonexistent")):
                        assert _read_service_file("demo") == {}

    def test_reads_system_yaml(self, yaml_file: Path) -> None:
        """System dir (/etc/contextunity/) picks up {service}.yml."""
        system_dir = yaml_file.parent
        with patch(f"{_LOADER}._SYSTEM_CONFIG_DIR", system_dir):
            with patch.dict(os.environ, {}, clear=True):
                with patch(f"{_LOADER}.Path.cwd", return_value=Path("/nonexistent")):
                    with patch(f"{_LOADER}.Path.home", return_value=Path("/nonexistent")):
                        result = _read_service_file("demo")
        assert result["log_level"] == "DEBUG"
        assert result["demo_port"] == 7070

    def test_reads_system_toml(self, toml_file: Path) -> None:
        system_dir = toml_file.parent
        with patch(f"{_LOADER}._SYSTEM_CONFIG_DIR", system_dir):
            with patch.dict(os.environ, {}, clear=True):
                with patch(f"{_LOADER}.Path.cwd", return_value=Path("/nonexistent")):
                    with patch(f"{_LOADER}.Path.home", return_value=Path("/nonexistent")):
                        result = _read_service_file("demo")
        assert result["demo_port"] == 8080
        assert result["demo_name"] == "from-toml"

    def test_yaml_has_priority_over_toml(self, yaml_file: Path, toml_file: Path) -> None:
        """When both YAML and TOML exist in the same dir, YAML wins."""
        system_dir = yaml_file.parent  # same dir for both
        with patch(f"{_LOADER}._SYSTEM_CONFIG_DIR", system_dir):
            with patch.dict(os.environ, {}, clear=True):
                with patch(f"{_LOADER}.Path.cwd", return_value=Path("/nonexistent")):
                    with patch(f"{_LOADER}.Path.home", return_value=Path("/nonexistent")):
                        result = _read_service_file("demo")
        assert result["demo_port"] == 7070  # from YAML, not 8080 from TOML

    def test_env_file_override(self, yaml_file: Path) -> None:
        """CU_{SERVICE}_CONFIG_FILE points to a specific file (highest priority)."""
        with patch(f"{_LOADER}._SYSTEM_CONFIG_DIR", Path("/nonexistent")):
            with patch.dict(os.environ, {"CU_DEMO_CONFIG_FILE": str(yaml_file)}, clear=True):
                result = _read_service_file("demo")
        assert result["demo_name"] == "from-yaml"

    def test_env_dir_override(self, yaml_dir: Path) -> None:
        """CONTEXTUNITY_CONFIG_DIR points to a directory containing {service}.yml."""
        # yaml_dir already has demo.yml from the yaml_file fixture
        cfg = yaml_dir / "demo.yml"
        cfg.write_text("demo_port: 3333\n", encoding="utf-8")

        with patch(f"{_LOADER}._SYSTEM_CONFIG_DIR", Path("/nonexistent")):
            env = {"CONTEXTUNITY_CONFIG_DIR": str(yaml_dir)}
            with patch.dict(os.environ, env, clear=True):
                with patch(f"{_LOADER}.Path.cwd", return_value=Path("/nonexistent")):
                    with patch(f"{_LOADER}.Path.home", return_value=Path("/nonexistent")):
                        result = _read_service_file("demo")
        assert result["demo_port"] == 3333

    def test_project_local_dir(self, yaml_dir: Path) -> None:
        """Project-local .contextunity/{service}.yml is found."""
        cu_dir = yaml_dir / ".contextunity"
        cu_dir.mkdir()
        (cu_dir / "demo.yml").write_text("demo_debug: true\n", encoding="utf-8")

        with patch(f"{_LOADER}._SYSTEM_CONFIG_DIR", Path("/nonexistent")):
            with patch.dict(os.environ, {}, clear=True):
                with patch(f"{_LOADER}.Path.cwd", return_value=yaml_dir):
                    with patch(f"{_LOADER}.Path.home", return_value=Path("/nonexistent")):
                        result = _read_service_file("demo")
        assert result["demo_debug"] is True

    def test_project_local_toml(self, yaml_dir: Path) -> None:
        """Project-local .contextunity/{service}.toml is found."""
        cu_dir = yaml_dir / ".contextunity"
        cu_dir.mkdir()
        (cu_dir / "demo.toml").write_text('demo_name = "from-project-toml"\n', encoding="utf-8")

        with patch(f"{_LOADER}._SYSTEM_CONFIG_DIR", Path("/nonexistent")):
            with patch.dict(os.environ, {}, clear=True):
                with patch(f"{_LOADER}.Path.cwd", return_value=yaml_dir):
                    with patch(f"{_LOADER}.Path.home", return_value=Path("/nonexistent")):
                        result = _read_service_file("demo")
        assert result["demo_name"] == "from-project-toml"

    def test_project_local_beats_system(self, yaml_dir: Path, tmp_path: Path) -> None:
        """Project-local config takes priority over system /etc/."""
        # system dir has demo.yml with port 7070
        system_dir = tmp_path / "system"
        system_dir.mkdir()
        (system_dir / "demo.yml").write_text("demo_port: 7070\n", encoding="utf-8")

        # project-local has demo.yml with port 9999
        cu_dir = yaml_dir / ".contextunity"
        cu_dir.mkdir()
        (cu_dir / "demo.yml").write_text("demo_port: 9999\n", encoding="utf-8")

        with patch(f"{_LOADER}._SYSTEM_CONFIG_DIR", system_dir):
            with patch.dict(os.environ, {}, clear=True):
                with patch(f"{_LOADER}.Path.cwd", return_value=yaml_dir):
                    with patch(f"{_LOADER}.Path.home", return_value=Path("/nonexistent")):
                        result = _read_service_file("demo")
        assert result["demo_port"] == 9999  # project-local wins


# ── _load_config_file ────────────────────────────────────────────────


class TestLoadConfigFile:
    """Test YAML/TOML parsing and security stripping."""

    def test_empty_yaml_returns_empty_dict(self, tmp_path: Path) -> None:
        p = tmp_path / "empty.yml"
        p.write_text("", encoding="utf-8")
        assert _load_config_file(p) == {}

    def test_non_dict_yaml_raises(self, tmp_path: Path) -> None:
        p = tmp_path / "list.yml"
        p.write_text("- a\n- b\n", encoding="utf-8")
        with pytest.raises(Exception, match="Config file must be a mapping"):
            _load_config_file(p)

    def test_valid_yaml(self, tmp_path: Path) -> None:
        p = tmp_path / "ok.yml"
        p.write_text("key: value\nnum: 42\n", encoding="utf-8")
        assert _load_config_file(p) == {"key": "value", "num": 42}

    def test_valid_toml(self, tmp_path: Path) -> None:
        p = tmp_path / "ok.toml"
        p.write_text('key = "value"\nnum = 42\n', encoding="utf-8")
        assert _load_config_file(p) == {"key": "value", "num": 42}

    def test_unsupported_extension_raises(self, tmp_path: Path) -> None:
        p = tmp_path / "config.json"
        p.write_text('{"key": "value"}', encoding="utf-8")
        with pytest.raises(Exception, match="Unsupported config file format"):
            _load_config_file(p)

    def test_secret_keys_stripped(self, tmp_path: Path) -> None:
        """Secret-like keys are silently removed from config files."""
        p = tmp_path / "secrets.yml"
        p.write_text(
            textwrap.dedent("""\
            log_level: DEBUG
            password: should-be-stripped
            api_key: should-be-stripped
            openai:
              api_key: nested-should-be-stripped
              organization: safe-non-secret
            security:
              redis_secret_key: nope
            demo_port: 1234
            """),
            encoding="utf-8",
        )
        result = _load_config_file(p)
        assert result["log_level"] == "DEBUG"
        assert result["demo_port"] == 1234
        assert "password" not in result
        assert "api_key" not in result
        assert result["openai"] == {"organization": "safe-non-secret"}
        assert "security" not in result

    def test_secret_keys_stripped_toml(self, tmp_path: Path) -> None:
        """Secret stripping works for TOML too."""
        p = tmp_path / "secrets.toml"
        p.write_text(
            'log_level = "DEBUG"\npassword = "nope"\ndemo_port = 1234\n',
            encoding="utf-8",
        )
        result = _load_config_file(p)
        assert "password" not in result
        assert result["demo_port"] == 1234


# ── load_service_config ──────────────────────────────────────────────

_FACTORY = "contextunity.core.config.factory"


class TestLoadServiceConfig:
    """Test the unified factory function."""

    @patch.dict(os.environ, {}, clear=True)
    def test_defaults_no_file(self) -> None:
        with patch(f"{_FACTORY}._read_service_file", return_value={}):
            cfg = load_service_config(DemoServiceConfig, "demo")
        assert cfg.demo_port == 9090
        assert cfg.demo_name == "demo"
        assert cfg.log_level == "INFO"

    @patch.dict(os.environ, {"LOG_LEVEL": "WARNING"}, clear=True)
    def test_env_overrides_defaults(self) -> None:
        with patch(f"{_FACTORY}._read_service_file", return_value={}):
            cfg = load_service_config(DemoServiceConfig, "demo")
        assert cfg.log_level == "WARNING"

    @patch.dict(os.environ, {"LOG_LEVEL": "WARNING"}, clear=True)
    def test_env_overrides_file(self) -> None:
        file_data = {"log_level": "ERROR", "demo_port": 5555}
        with patch(f"{_FACTORY}._read_service_file", return_value=file_data):
            cfg = load_service_config(DemoServiceConfig, "demo")
        assert cfg.log_level == "WARNING"
        assert cfg.demo_port == 5555

    @patch.dict(os.environ, {}, clear=True)
    def test_extra_env_merged(self) -> None:
        extra = {"demo_name": "from-extra"}
        with patch(f"{_FACTORY}._read_service_file", return_value={}):
            cfg = load_service_config(DemoServiceConfig, "demo", extra_env=extra)
        assert cfg.demo_name == "from-extra"

    @patch.dict(os.environ, {}, clear=True)
    def test_explicit_config_path(self, tmp_path: Path) -> None:
        config_path = tmp_path / "explicit.yml"
        config_path.write_text("demo_name: from-explicit\n", encoding="utf-8")

        cfg = load_service_config(DemoServiceConfig, "demo", config_path=config_path)

        assert cfg.demo_name == "from-explicit"

    @patch.dict(os.environ, {}, clear=True)
    def test_extra_env_wins_over_file(self) -> None:
        extra = {"demo_name": "from-extra"}
        file_data = {"demo_name": "from-file"}
        with patch(f"{_FACTORY}._read_service_file", return_value=file_data):
            cfg = load_service_config(DemoServiceConfig, "demo", extra_env=extra)
        assert cfg.demo_name == "from-extra"

    @patch.dict(os.environ, {"CU_DEMO_DEFAULT_LLM": "env-model"}, clear=True)
    def test_nested_overrides_deep_merge_without_wiping_siblings(self) -> None:
        """Nested env/extra overrides preserve sibling keys in the same section."""
        extra = {"models": {"fallback_llms": ["a", "b"]}}
        with patch(f"{_FACTORY}._read_service_file", return_value={}):
            cfg = load_service_config(
                DemoServiceConfig,
                "demo",
                env_mappings={"CU_DEMO_DEFAULT_LLM": "models.default_llm"},
                extra_env=extra,
            )
        assert cfg.models.default_llm == "env-model"
        assert cfg.models.fallback_llms == ["a", "b"]

    @patch.dict(os.environ, {"CU_DEMO_ROUTER_PORT": "1234"}, clear=True)
    def test_dotted_extra_env_deep_merge_without_wiping_siblings(self) -> None:
        """Dotted computed overrides do not replace the whole parent section."""
        extra = {"router.tenants": ["tenant-a", "tenant-b"]}
        with patch(f"{_FACTORY}._read_service_file", return_value={}):
            cfg = load_service_config(
                DemoServiceConfig,
                "demo",
                env_mappings={"CU_DEMO_ROUTER_PORT": "router.port"},
                extra_env=extra,
            )
        assert cfg.router.port == 1234
        assert cfg.router.tenants == ["tenant-a", "tenant-b"]


# ── Environment helpers ──────────────────────────────────────────────


class TestEnvHelpers:
    """Test get_env / get_bool_env / set_env_default."""

    @patch.dict(os.environ, {"MY_VAR": "  hello  "}, clear=True)
    def test_get_env_strips(self) -> None:
        assert get_env("MY_VAR") == "hello"

    @patch.dict(os.environ, {}, clear=True)
    def test_get_env_missing_returns_default(self) -> None:
        assert get_env("MISSING", "fallback") == "fallback"

    @patch.dict(os.environ, {"MY_VAR": "  "}, clear=True)
    def test_get_env_blank_returns_default(self) -> None:
        assert get_env("MY_VAR", "fallback") == "fallback"

    @patch.dict(os.environ, {"MY_BOOL": "true"}, clear=True)
    def test_get_bool_env_true(self) -> None:
        assert get_bool_env("MY_BOOL") is True

    @patch.dict(os.environ, {"MY_BOOL": "no"}, clear=True)
    def test_get_bool_env_false(self) -> None:
        assert get_bool_env("MY_BOOL") is False

    @patch.dict(os.environ, {}, clear=True)
    def test_get_bool_env_missing(self) -> None:
        assert get_bool_env("MISSING") is None
        assert get_bool_env("MISSING", False) is False

    @patch.dict(os.environ, {}, clear=True)
    def test_set_env_default(self) -> None:
        set_env_default("NEW_VAR", "value")
        assert os.environ["NEW_VAR"] == "value"

    @patch.dict(os.environ, {"NEW_VAR": "existing"}, clear=True)
    def test_set_env_default_no_overwrite(self) -> None:
        set_env_default("NEW_VAR", "new")
        assert os.environ["NEW_VAR"] == "existing"
