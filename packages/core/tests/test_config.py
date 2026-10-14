"""SharedConfig, core singleton, and bootstrap secret resolution seams."""

from __future__ import annotations

import os
from pathlib import Path

import pytest
from contextunity.core import LogLevel, SharedConfig
from contextunity.core.config import (
    ServiceConfig,
    ServiceConfigRegistry,
    get_core_config,
    get_core_config_identity,
    load_service_config,
    override_env,
    reset_core_config,
)
from contextunity.core.config.models import RedisConfig
from contextunity.core.exceptions import ConfigurationError
from contextunity.core.manifest.models import ContextUnityProject
from contextunity.core.sdk.config import ProjectBootstrapConfig
from pydantic import Field, ValidationError


def _compose_core_config(monkeypatch: pytest.MonkeyPatch, tmp_path: Path, contents: str = "") -> None:
    for name in (
        "LOG_LEVEL",
        "REDIS_ENABLED",
        "REDIS_URL",
        "SERVICE_NAME",
        "SERVICE_VERSION",
        "CU_SDK_RUNTIME_DIR",
        "CU_LOCAL_MODE",
        "CU_CONFIG_DIR",
        "CONTEXTUNITY_CONFIG_DIR",
        "CU_CORE_CONFIG_FILE",
    ):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.chdir(tmp_path)
    (tmp_path / ".env").write_text("", encoding="utf-8")
    (tmp_path / "core.yml").write_text(contents, encoding="utf-8")


def _graph_manifest(graphs: dict[str, list[tuple[str, str]]]) -> ContextUnityProject:
    graph: dict[str, object] = {}
    for graph_name, nodes in graphs.items():
        graph[graph_name] = {
            "nodes": [
                {
                    "name": name,
                    "type": "llm",
                    "model": "openai/gpt-5-mini",
                    "model_secret_ref": secret_ref,
                }
                for name, secret_ref in nodes
            ],
            "edges": [
                {"from_node": "__start__", "to_node": nodes[0][0]},
                {"from_node": nodes[0][0], "to_node": "__end__"},
            ],
        }
    return ContextUnityProject.model_validate(
        {
            "apiVersion": "contextunity/v1alpha8",
            "kind": "ContextUnityProject",
            "project": {"id": "proj", "name": "Project"},
            "services": {"router": {"enabled": True}},
            "router": {
                "default_graph": next(iter(graphs)),
                "graph": graph,
                "config": {
                    "models": {"llm": {"default": "openai/gpt-5-mini"}},
                },
            },
        }
    )


class TestSharedConfig:
    def test_override_env_restores_present_and_absent_values(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.delenv("CU_TEST_OVERRIDE", raising=False)
        restore_absent = override_env("CU_TEST_OVERRIDE", "override")
        assert os.environ["CU_TEST_OVERRIDE"] == "override"
        restore_absent()
        assert "CU_TEST_OVERRIDE" not in os.environ

        monkeypatch.setenv("CU_TEST_OVERRIDE", "ambient")
        restore_present = override_env("CU_TEST_OVERRIDE", "override")
        restore_present()
        assert os.environ["CU_TEST_OVERRIDE"] == "ambient"

    def test_reset_changes_public_config_identity(self) -> None:
        """Consumers can discard state tied to a reset Core configuration."""
        before = get_core_config_identity()

        reset_core_config()

        assert get_core_config_identity() != before

    def test_create_default_config(self) -> None:
        config = SharedConfig()
        assert config.log_level == LogLevel.INFO
        assert config.redis.enabled is True
        assert config.redis.url == "redis://localhost:6379/0"
        assert config.service_name is None
        assert config.service_version is None
        assert config.router_url == "localhost:50050"
        assert config.brain_url == "localhost:50051"
        assert config.worker_url == "localhost:50052"
        assert config.shield_url == ""
        assert config.sdk_runtime_dir == Path(".contextunity/runtime")

    def test_empty_sdk_runtime_dir_is_rejected(self) -> None:
        with pytest.raises(ValidationError, match="sdk_runtime_dir must not be empty"):
            SharedConfig.model_validate({"sdk_runtime_dir": ""})

    def test_local_mode_preserves_config(self) -> None:
        config = SharedConfig(local_mode=True)
        assert config.shield_url == ""
        assert config.redis.enabled is True

    def test_redis_disabled_clears_url(self) -> None:
        config = SharedConfig.model_validate({"redis": {"enabled": False}})
        assert config.redis.url == ""

    def test_create_custom_config(self) -> None:
        config = SharedConfig(
            log_level=LogLevel.DEBUG,
            redis=RedisConfig(url="redis://localhost:6379/0"),
            service_name="test-service",
            service_version="1.0.0",
        )
        assert config.log_level == LogLevel.DEBUG
        assert config.redis.url == "redis://localhost:6379/0"
        assert config.service_name == "test-service"
        assert config.service_version == "1.0.0"

    def test_log_level_from_string(self) -> None:
        config = SharedConfig.model_validate({"log_level": "DEBUG"})
        assert config.log_level == LogLevel.DEBUG

    def test_log_level_invalid(self) -> None:
        with pytest.raises(ValueError, match="Invalid log level"):
            SharedConfig.model_validate({"log_level": "INVALID"})

    def test_redis_url_validation_valid(self) -> None:
        for url in (
            "redis://localhost:6379/0",
            "rediss://localhost:6379/0",
            "unix:///tmp/redis.sock",
        ):
            config = SharedConfig.model_validate({"redis": {"url": url}})
            assert config.redis.url == url

    def test_redis_url_validation_invalid(self) -> None:
        for url in (
            "http://localhost:6379",
            "invalid://localhost:6379",
            "localhost:6379",
        ):
            with pytest.raises(ValueError):
                SharedConfig.model_validate({"redis": {"url": url}})

    def test_redis_url_empty(self) -> None:
        config = SharedConfig.model_validate({"redis": {"url": ""}})
        assert config.redis.url == ""

    def test_extra_fields_forbidden(self) -> None:
        with pytest.raises(ValidationError):
            SharedConfig.model_validate({"extra_field": "value"})


class TestGetCoreConfig:
    def test_load_defaults(self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
        _compose_core_config(monkeypatch, tmp_path)
        reset_core_config()
        try:
            config = get_core_config()
            assert config.log_level == LogLevel.INFO
            assert config.redis.enabled is True
            assert config.redis.url == "redis://localhost:6379/0"
            assert config.router_url == "localhost:50050"
            assert config.brain_url == "localhost:50051"
            assert config.worker_url == "localhost:50052"
        finally:
            reset_core_config()

    def test_load_from_env(self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
        _compose_core_config(
            monkeypatch,
            tmp_path,
            "log_level: ERROR\nredis:\n  enabled: false\n  url: redis://localhost:6380/1\n",
        )
        monkeypatch.setenv("LOG_LEVEL", "DEBUG")
        monkeypatch.setenv("REDIS_ENABLED", "1")
        monkeypatch.setenv("REDIS_URL", "redis://localhost:6379/0")
        monkeypatch.setenv("SERVICE_NAME", "test-service")
        monkeypatch.setenv("SERVICE_VERSION", "1.0.0")
        reset_core_config()
        try:
            config = get_core_config()
            assert config.log_level == LogLevel.DEBUG
            assert config.redis.url == "redis://localhost:6379/0"
            assert config.service_name == "test-service"
            assert config.service_version == "1.0.0"
        finally:
            reset_core_config()

    def test_sdk_runtime_dir_uses_yaml_then_environment_after_reset(
        self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ) -> None:
        yaml_runtime_dir = tmp_path / "yaml-runtime"
        env_runtime_dir = tmp_path / "environment-runtime"
        _compose_core_config(monkeypatch, tmp_path, f"sdk_runtime_dir: {yaml_runtime_dir}\n")
        reset_core_config()
        try:
            assert get_core_config().sdk_runtime_dir == yaml_runtime_dir

            monkeypatch.setenv("CU_SDK_RUNTIME_DIR", str(env_runtime_dir))
            reset_core_config()
            assert get_core_config().sdk_runtime_dir == env_runtime_dir

            monkeypatch.setenv("CU_SDK_RUNTIME_DIR", "")
            reset_core_config()
            assert get_core_config().sdk_runtime_dir == yaml_runtime_dir
        finally:
            reset_core_config()

    def test_cu_local_mode_environment_cannot_activate_service_runtime(
        self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ) -> None:
        _compose_core_config(monkeypatch, tmp_path)
        monkeypatch.setenv("CU_LOCAL_MODE", "1")
        reset_core_config()
        try:
            assert get_core_config().local_mode is False
        finally:
            reset_core_config()

    def test_service_config_rejects_local_mode_from_file(self, tmp_path: Path) -> None:
        config_path = tmp_path / "service.yml"
        config_path.write_text("local_mode: true\n", encoding="utf-8")
        with pytest.raises(ConfigurationError, match="CLI-owned runtime fact"):
            load_service_config(SharedConfig, "test", config_path=str(config_path))


class TestProjectBootstrapConfig:
    def test_resolve_secrets_uses_secure_node_path_contract(self, monkeypatch: pytest.MonkeyPatch) -> None:
        manifest = _graph_manifest({"demo": [("planner", "OPENAI_KEY")]})
        monkeypatch.setenv("OPENAI_KEY", "secret-value")
        secrets = ProjectBootstrapConfig().resolve_secrets(manifest)
        assert secrets == {"planner/model_secret_ref": "secret-value"}

    def test_resolve_secrets_warns_on_node_name_collision(
        self, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
    ) -> None:
        manifest = _graph_manifest(
            {
                "g1": [("planner", "OPENAI_KEY_A")],
                "g2": [("planner", "OPENAI_KEY_B")],
            }
        )
        monkeypatch.setenv("OPENAI_KEY_A", "secret-a")
        monkeypatch.setenv("OPENAI_KEY_B", "secret-b")
        secrets = ProjectBootstrapConfig().resolve_secrets(manifest)
        assert secrets["planner/model_secret_ref"] == "secret-b"
        assert "Per-node secret collision at planner/model_secret_ref" in caplog.text


class TestServiceConfigRegistry:
    def test_propagation_and_lifecycle(self) -> None:
        class MockServiceConfig(ServiceConfig):
            custom_val: str = Field(default="hello")

        def _factory() -> MockServiceConfig:
            return MockServiceConfig(redis=RedisConfig(url="redis://localhost:1234/1"))

        registry = ServiceConfigRegistry(_factory)
        reset_core_config()
        registry.reset()
        try:
            core_cfg = get_core_config()
            assert core_cfg.redis.url != "redis://localhost:1234/1"
            svc_cfg = registry.get()
            assert svc_cfg.custom_val == "hello"
            core_cfg_after = get_core_config()
            assert core_cfg_after is svc_cfg
            assert core_cfg_after.redis.url == "redis://localhost:1234/1"
            new_cfg = MockServiceConfig(redis=RedisConfig(url="redis://localhost:5678/2"))
            registry.set(new_cfg)
            assert get_core_config() is new_cfg
            registry.reset()
            assert get_core_config() is not new_cfg
        finally:
            reset_core_config()
            registry.reset()


pytestmark = pytest.mark.unit
