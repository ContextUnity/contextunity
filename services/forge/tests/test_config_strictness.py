"""Forge config strictness regressions."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

import pytest
from contextunity.core.config import load_config_file
from pydantic import ValidationError

from contextunity.forge.config import ForgeConfig, load_config

_EXAMPLE_PATH = Path(__file__).parents[1]
_NEW_FORGE_SETTINGS: dict[str, int | bool] = {
    "mcp_capacity_global": 12,
    "mcp_capacity_heavy": 5,
    "mcp_capacity_long_poll": 4,
    "code_map_refresh_quiet_delay_ms": 300,
    "code_map_refresh_max_delay_ms": 2000,
    "jobs_idle_poll_ms": 100,
    "code_map_cache_reuse_enabled": False,
}
_NEW_FORGE_ENV: dict[str, str] = {
    "CU_FORGE_MCP_CAPACITY_GLOBAL": "12",
    "CU_FORGE_MCP_CAPACITY_HEAVY": "5",
    "CU_FORGE_MCP_CAPACITY_LONG_POLL": "4",
    "CU_FORGE_CODE_MAP_REFRESH_QUIET_DELAY_MS": "300",
    "CU_FORGE_CODE_MAP_REFRESH_MAX_DELAY_MS": "2000",
    "CU_FORGE_JOBS_IDLE_POLL_MS": "100",
    "CU_FORGE_CODE_MAP_CACHE_REUSE_ENABLED": "false",
}
_ExampleMutation = Callable[[str], str]
_ConfigField = Callable[[ForgeConfig], int | bool]
_CodeMapEnvironmentCase = tuple[str, _ConfigField, str, int | bool]
_CODE_MAP_ENVIRONMENT_CASES: tuple[_CodeMapEnvironmentCase, ...] = (
    (
        "CU_FORGE_CODE_MAP_REFRESH_QUIET_DELAY_MS",
        lambda config: config.code_map_refresh_quiet_delay_ms,
        "701",
        701,
    ),
    (
        "CU_FORGE_CODE_MAP_REFRESH_MAX_DELAY_MS",
        lambda config: config.code_map_refresh_max_delay_ms,
        "2901",
        2901,
    ),
    ("CU_FORGE_JOBS_IDLE_POLL_MS", lambda config: config.jobs_idle_poll_ms, "175", 175),
    (
        "CU_FORGE_CODE_MAP_CACHE_REUSE_ENABLED",
        lambda config: config.code_map_cache_reuse_enabled,
        "true",
        True,
    ),
)


def _omit_yaml_capacity(content: str) -> str:
    return content.replace("mcp_capacity_global: 12\n", "")


def _misspell_env_capacity(content: str) -> str:
    return content.replace("CU_FORGE_MCP_CAPACITY_GLOBAL=12", "CU_FORGE_MCP_CAPACITY_GLOABL=12")


def _add_unknown_yaml_setting(content: str) -> str:
    return content + "stale_unknown_setting: true\n"


def _enable_env_cache_reuse(content: str) -> str:
    return content.replace(
        "CU_FORGE_CODE_MAP_CACHE_REUSE_ENABLED=false",
        "CU_FORGE_CODE_MAP_CACHE_REUSE_ENABLED=true",
    )


def _example_env_values(content: str) -> dict[str, str]:
    return dict(
        line.split("=", maxsplit=1)
        for line in content.splitlines()
        if line and not line.startswith("#")
    )


@pytest.fixture(autouse=True)
def clear_test_mcp_runtime_override(monkeypatch: pytest.MonkeyPatch) -> None:
    """Examples must prove defaults rather than the suite's MCP test namespace."""
    monkeypatch.delenv("CU_FORGE_MCP_RUNTIME_DIR", raising=False)


def _assert_example_settings(config: ForgeConfig) -> None:
    assert config.model_dump(include=set(_NEW_FORGE_SETTINGS)) == _NEW_FORGE_SETTINGS
    assert config.mcp_runtime_dir == ForgeConfig().mcp_runtime_dir


def _load_yaml_example(content: str, tmp_path: Path) -> ForgeConfig:
    candidate = tmp_path / "forge.yaml"
    candidate.write_text(content)
    values = load_config_file(candidate)
    assert set(_NEW_FORGE_SETTINGS) <= values.keys()
    assert "mcp_runtime_dir" not in values
    assert {name: values[name] for name in _NEW_FORGE_SETTINGS} == _NEW_FORGE_SETTINGS
    return load_config(str(candidate))


def test_operator_examples_load_assigned_forge_settings(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    yaml_example = _EXAMPLE_PATH / "forge.yaml.example"
    env_example = _EXAMPLE_PATH / ".env.example"

    _assert_example_settings(_load_yaml_example(yaml_example.read_text(), tmp_path))

    env_content = env_example.read_text()
    assert "CU_FORGE_MCP_RUNTIME_DIR=/absolute/path/for-this-user" in env_content
    env_values = _example_env_values(env_content)
    assert "CU_FORGE_MCP_RUNTIME_DIR" not in env_values
    assert {name: env_values[name] for name in _NEW_FORGE_ENV} == _NEW_FORGE_ENV
    for name, value in env_values.items():
        monkeypatch.setenv(name, value)
    _assert_example_settings(load_config())


@pytest.mark.parametrize(
    ("example", "mutation", "error"),
    (
        ("forge.yaml.example", _omit_yaml_capacity, AssertionError),
        (".env.example", _misspell_env_capacity, AssertionError),
        ("forge.yaml.example", _add_unknown_yaml_setting, ValidationError),
        (".env.example", _enable_env_cache_reuse, AssertionError),
    ),
)
def test_operator_example_regression_mutations_are_rejected(
    example: str,
    mutation: _ExampleMutation,
    error: type[AssertionError] | type[ValidationError],
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    content = mutation((_EXAMPLE_PATH / example).read_text())

    if example == "forge.yaml.example":
        if error is ValidationError:
            candidate = tmp_path / "forge.yaml"
            candidate.write_text(content)
            with pytest.raises(error):
                _ = load_config(str(candidate))
            return
        with pytest.raises(error):
            _assert_example_settings(_load_yaml_example(content, tmp_path))
        return

    values = _example_env_values(content)
    for name, value in values.items():
        monkeypatch.setenv(name, value)
    with pytest.raises(error):
        assert set(_NEW_FORGE_ENV) <= values.keys()
        assert {name: values[name] for name in _NEW_FORGE_ENV} == _NEW_FORGE_ENV
        _assert_example_settings(load_config())


def test_forge_config_rejects_unknown_security_field() -> None:
    with pytest.raises(ValidationError, match="tls_require_client_authx"):
        ForgeConfig.model_validate({"tls_require_client_authx": False})


def test_local_evidence_config_resolves_c0_gate_and_cache_root(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("FORGE_LOCAL_EVIDENCE_ENABLED", "false")
    monkeypatch.setenv("FORGE_LOCAL_EVIDENCE_CACHE_ROOT", "/tmp/contextunity-evidence-cache")

    config = load_config()

    assert config.local_evidence_enabled is False
    assert config.local_evidence_cache_root == "/tmp/contextunity-evidence-cache"
    assert config.workspace_tools_enabled is False
    assert config.workspace_cache_root == "/tmp/contextunity-evidence-cache"


def test_canonical_workspace_config_precedes_legacy_aliases(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("FORGE_WORKSPACE_TOOLS_ENABLED", "true")
    monkeypatch.setenv("FORGE_LOCAL_EVIDENCE_ENABLED", "false")
    monkeypatch.setenv("FORGE_WORKSPACE_CACHE_ROOT", "/tmp/contextunity-workspaces")
    monkeypatch.setenv("FORGE_LOCAL_EVIDENCE_CACHE_ROOT", "/tmp/legacy-cache")

    config = load_config()

    assert config.workspace_tools_enabled is True
    assert config.workspace_cache_root == "/tmp/contextunity-workspaces"


def mcp_case_capacity_defaults_and_environment_resolution(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    defaults = ForgeConfig()
    assert (defaults.mcp_capacity_global, defaults.mcp_capacity_heavy) == (12, 5)
    assert defaults.mcp_capacity_long_poll == 4

    monkeypatch.setenv("CU_FORGE_MCP_RUNTIME_DIR", "/tmp/forge-capacity")
    monkeypatch.setenv("CU_FORGE_MCP_CAPACITY_GLOBAL", "8")
    monkeypatch.setenv("CU_FORGE_MCP_CAPACITY_HEAVY", "3")
    monkeypatch.setenv("CU_FORGE_MCP_CAPACITY_LONG_POLL", "5")
    config = load_config()
    assert config.mcp_runtime_dir == "/tmp/forge-capacity"
    assert (config.mcp_capacity_global, config.mcp_capacity_heavy) == (8, 3)
    assert config.mcp_capacity_long_poll == 5


@pytest.mark.parametrize(
    ("environment", "field_access", "value", "expected"),
    _CODE_MAP_ENVIRONMENT_CASES,
)
def test_production_loader_maps_each_nondefault_code_map_environment_value(
    environment: str,
    field_access: _ConfigField,
    value: str,
    expected: int | bool,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv(environment, value)

    config = load_config()

    assert field_access(config) == expected


@pytest.mark.parametrize(
    "values",
    [
        {"mcp_capacity_global": 0},
        {"mcp_capacity_global": 65},
        {"mcp_capacity_global": 2, "mcp_capacity_heavy": 3},
        {"mcp_capacity_global": 3, "mcp_capacity_long_poll": 4},
        {"mcp_runtime_dir": "   "},
        {"mcp_runtime_dir": "runtime"},
        {"mcp_runtime_dir": "~/runtime"},
    ],
)
def mcp_case_capacity_rejects_out_of_range_or_contradictory_values(
    values: dict[str, object],
) -> None:
    with pytest.raises(ValidationError):
        ForgeConfig.model_validate(values)
