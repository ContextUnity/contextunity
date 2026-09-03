"""Tests for the plugin manifest and context system.

Tests cover:
- PluginManifest validation (valid/invalid YAML)
- PluginContext capability enforcement
- scan() with manifest-based plugins
- Version compatibility checking
"""

from __future__ import annotations

from pathlib import Path
from unittest.mock import MagicMock

import pytest
from contextunity.core.exceptions import SecurityError
from pydantic import ValidationError

from contextunity.router.core.exceptions import RouterPluginError
from contextunity.router.core.plugins import (
    PluginCapability,
    PluginContext,
    PluginManifest,
    load_manifest,
    load_plugin,
    reset_plugins,
)
from contextunity.router.core.registry import graph_registry

# ============================================================================
# Fixtures
# ============================================================================


@pytest.fixture(autouse=True)
def reset_plugin_registry():
    """Reset plugin registry between tests."""
    reset_plugins()
    yield
    reset_plugins()


@pytest.fixture()
def tmp_plugin_dir(tmp_path: Path) -> Path:
    """Create a temporary plugin directory."""
    plugin_dir = tmp_path / "my-plugin"
    plugin_dir.mkdir()
    return plugin_dir


def _write_manifest(plugin_dir: Path, content: str) -> Path:
    """Write a plugin.yaml file."""
    manifest_path = plugin_dir / "plugin.yaml"
    manifest_path.write_text(content)
    return manifest_path


def _write_entry_point(plugin_dir: Path, code: str, name: str = "plugin.py") -> Path:
    """Write a plugin entry point."""
    entry = plugin_dir / name
    entry.write_text(code)
    return entry


# ============================================================================
# PluginManifest Tests
# ============================================================================


class TestPluginManifest:
    """Test PluginManifest validation."""

    def test_manifest_defaults(self):
        m = PluginManifest(
            name="my-plugin",
            version="1.0.0",
        )
        assert m.name == "my-plugin"
        assert m.version == "1.0.0"
        assert m.capabilities == []
        assert m.entry_point == "plugin.py"
        assert m.enabled is True


# ============================================================================
# PluginContext Tests
# ============================================================================


class TestPluginContext:
    """Test PluginContext capability enforcement."""

    def _ctx(self, caps: list[PluginCapability]) -> PluginContext:
        manifest = PluginManifest(name="test-plugin", version="1.0.0", capabilities=caps)
        return PluginContext(manifest, plugin_dir=Path("/tmp/test"))

    def test_properties(self):
        ctx = self._ctx([PluginCapability.TOOLS])
        assert ctx.name == "test-plugin"
        assert ctx.version == "1.0.0"
        assert PluginCapability.TOOLS in ctx.capabilities

    def test_register_tool_without_capability(self):
        ctx = self._ctx([])  # No capabilities
        with pytest.raises(SecurityError, match="lacks 'tools' capability"):
            ctx.register_tool(MagicMock(name="fake-tool"))

    def test_register_graph_without_capability(self):
        ctx = self._ctx([PluginCapability.TOOLS])  # Only tools
        with pytest.raises(SecurityError, match="lacks 'graphs' capability"):
            ctx.register_graph("test", lambda: None)

    def test_register_connector_without_capability(self):
        ctx = self._ctx([])
        with pytest.raises(SecurityError, match="lacks 'connectors' capability"):
            ctx.register_connector("test", MagicMock)

    def test_register_provider_without_capability(self):
        ctx = self._ctx([])
        with pytest.raises(SecurityError, match="lacks 'providers' capability"):
            ctx.register_provider("test", MagicMock)

    def test_register_transformer_without_capability(self):
        ctx = self._ctx([])
        with pytest.raises(SecurityError, match="lacks 'transformers' capability"):
            ctx.register_transformer("test", MagicMock)


# ============================================================================
# load_manifest Tests
# ============================================================================


class TestLoadManifest:
    """Test manifest loading from filesystem."""

    def test_load_valid_manifest(self, tmp_plugin_dir: Path):
        _write_manifest(
            tmp_plugin_dir,
            """\
name: test-plugin
version: 1.0.0
description: A test plugin
capabilities:
  - tools
  - graphs
entry_point: plugin.py
""",
        )
        m = load_manifest(tmp_plugin_dir)
        assert m is not None
        assert m.name == "test-plugin"
        assert m.version == "1.0.0"
        assert PluginCapability.TOOLS in m.capabilities
        assert PluginCapability.GRAPHS in m.capabilities

    def test_load_yml_extension(self, tmp_plugin_dir: Path):
        """Support plugin.yml as well as plugin.yaml."""
        (tmp_plugin_dir / "plugin.yml").write_text("name: yml-plugin\nversion: 0.1.0\n")
        m = load_manifest(tmp_plugin_dir)
        assert m is not None
        assert m.name == "yml-plugin"

    def test_no_manifest_returns_none(self, tmp_plugin_dir: Path):
        m = load_manifest(tmp_plugin_dir)
        assert m is None

    def test_invalid_manifest_raises(self, tmp_plugin_dir: Path):
        _write_manifest(tmp_plugin_dir, "just a string, not a mapping")
        with pytest.raises(RouterPluginError, match="expected mapping"):
            load_manifest(tmp_plugin_dir)

    def test_missing_required_field_raises_validation_error(self, tmp_plugin_dir: Path):
        _write_manifest(tmp_plugin_dir, "description: no name or version\n")
        with pytest.raises(ValidationError):
            load_manifest(tmp_plugin_dir)


# ============================================================================
# load_plugin Tests
# ============================================================================


class TestLoadPlugin:
    """Test full plugin loading lifecycle."""

    def test_enabled_plugin_executes_on_load(self, tmp_plugin_dir: Path):
        _write_manifest(
            tmp_plugin_dir,
            "name: hello-plugin\nversion: 1.0.0\ncapabilities: [graphs]\n",
        )
        _write_entry_point(
            tmp_plugin_dir,
            """\
from pathlib import Path

def on_load(ctx):
    ctx.register_graph("plugin:hello-plugin:graph", lambda: None)
    (Path(__file__).parent / "loaded.txt").write_text(ctx.name)
""",
        )

        ctx = load_plugin(tmp_plugin_dir)
        assert ctx is not None
        assert ctx.name == "hello-plugin"
        assert (tmp_plugin_dir / "loaded.txt").read_text() == "hello-plugin"
        assert ctx.summary()["graphs"] == ["plugin:hello-plugin:graph"]
        assert graph_registry.unregister("plugin:hello-plugin:graph")

    def test_load_disabled_plugin(self, tmp_plugin_dir: Path):
        _write_manifest(
            tmp_plugin_dir,
            "name: disabled-plugin\nversion: 1.0.0\nenabled: false\n",
        )
        _write_entry_point(tmp_plugin_dir, "")

        ctx = load_plugin(tmp_plugin_dir)
        assert ctx is None

    def test_load_no_manifest(self, tmp_plugin_dir: Path):
        ctx = load_plugin(tmp_plugin_dir)
        assert ctx is None

    def test_load_missing_entry_point(self, tmp_plugin_dir: Path):
        _write_manifest(
            tmp_plugin_dir,
            "name: bad-plugin\nversion: 1.0.0\nentry_point: missing.py\n",
        )
        with pytest.raises(FileNotFoundError, match="entry point not found"):
            load_plugin(tmp_plugin_dir)

    def test_duplicate_plugin_skipped_until_reset(self, tmp_plugin_dir: Path):
        _write_manifest(
            tmp_plugin_dir,
            "name: dup-plugin\nversion: 1.0.0\ncapabilities: []\n",
        )
        _write_entry_point(tmp_plugin_dir, "def on_load(ctx): pass\n")

        ctx1 = load_plugin(tmp_plugin_dir)
        ctx2 = load_plugin(tmp_plugin_dir)
        assert ctx1 is ctx2  # Same instance returned

        reset_plugins()

        ctx3 = load_plugin(tmp_plugin_dir)
        assert ctx3 is not None
        assert ctx3 is not ctx1


# ============================================================================
# scan() Tests
# ============================================================================


class TestScan:
    """Test scan() with manifest plugins."""

    def test_scan_manifest_plugin(self, tmp_path: Path):
        from contextunity.router.core.registry import scan

        plugin_dir = tmp_path / "my-plugin"
        plugin_dir.mkdir()
        _write_manifest(
            plugin_dir,
            "name: scanned-plugin\nversion: 1.0.0\ncapabilities: []\n",
        )
        _write_entry_point(plugin_dir, "def on_load(ctx): pass\n")

        loaded = scan(tmp_path)
        assert len(loaded) == 1
        assert loaded[0].name == "scanned-plugin"

    def test_scan_nonexistent_dir(self, tmp_path: Path):
        from contextunity.router.core.registry import scan

        loaded = scan(tmp_path / "nonexistent")
        assert loaded == []

    def test_scan_skips_non_plugin_dirs(self, tmp_path: Path):
        from contextunity.router.core.registry import scan

        # Directory without plugin.yaml — should be ignored
        (tmp_path / "random-dir").mkdir()
        (tmp_path / "random-dir" / "stuff.txt").write_text("not a plugin")

        loaded = scan(tmp_path)
        assert loaded == []

    def test_scan_multiple_plugins(self, tmp_path: Path):
        from contextunity.router.core.registry import scan

        for name in ["alpha-plugin", "beta-plugin"]:
            d = tmp_path / name
            d.mkdir()
            _write_manifest(d, f"name: {name}\nversion: 1.0.0\ncapabilities: []\n")
            _write_entry_point(d, "def on_load(ctx): pass\n")

        loaded = scan(tmp_path)
        assert len(loaded) == 2
        names = {p.name for p in loaded}
        assert names == {"alpha-plugin", "beta-plugin"}

    def test_scan_continues_after_bad_plugin(self, tmp_path: Path):
        from contextunity.router.core.registry import scan

        bad_plugin = tmp_path / "bad-plugin"
        bad_plugin.mkdir()
        _write_manifest(bad_plugin, "name: bad-plugin\nversion: 1.0.0\n")
        _write_entry_point(bad_plugin, "raise RuntimeError('plugin startup failed')\n")

        good_plugin = tmp_path / "good-plugin"
        good_plugin.mkdir()
        _write_manifest(good_plugin, "name: good-plugin\nversion: 1.0.0\n")
        _write_entry_point(good_plugin, "def on_load(ctx): pass\n")

        loaded = scan(tmp_path)

        assert [plugin.name for plugin in loaded] == ["good-plugin"]


pytestmark = pytest.mark.ordinary
