"""Simplified registry system with factory pattern.
Design goals:
- **Minimal abstraction** - only essential registries remain
- **Factory pattern** for core components (providers, connectors)
- **Direct imports** for static components where possible
- **Backward compatibility** - existing code continues to work
"""

from __future__ import annotations

import importlib
import importlib.util
from pathlib import Path
from typing import Any, Callable

from contextunity.core import get_contextunit_logger

from contextunity.router.core.exceptions import RouterRegistryError

# ---- Graph Registry -------------------------------------------------

# Graph registry defined later in file, forward reference for now
graph_registry: "Registry"


def register_graph(name: str) -> Callable[[Callable[[], object]], Callable[[], object]]:
    """Decorator: register a graph builder function under *name* in ``graph_registry``."""

    def decorator(func: Callable[[], object]) -> Callable[[], object]:
        """Register *func* under *name* in the global graph registry."""
        graph_registry.register(name, func)
        return func

    return decorator


# ---- Factory Classes ------------------------------------------------


class ComponentFactory:
    """Static factory resolving component names to instances via dynamic registries with built-in fallbacks."""

    # Dynamic factories populated by decorators
    _provider_factories: dict[str, Any] = {}
    _connector_factories: dict[str, Any] = {}
    _transformer_factories: dict[str, Any] = {}

    @staticmethod
    def create_provider(name: str, **kwargs: Any) -> Any:
        """Instantiate a storage provider by *name*, checking dynamic factories first, then built-in fallbacks."""
        if name in ComponentFactory._provider_factories:
            return ComponentFactory._provider_factories[name](**kwargs)

        # Fallback to built-in providers
        providers = {
            "brain": ("contextunity.router.modules.providers.storage.brain", "BrainProvider"),
        }

        if name not in providers:
            raise RouterRegistryError(f"Unknown provider: {name}")

        module_name, class_name = providers[name]
        module = importlib.import_module(module_name)
        cls = getattr(module, class_name)
        return cls(**kwargs)

    @staticmethod
    def create_connector(name: str, **kwargs: Any) -> Any:
        """Instantiate a data connector by *name*, checking dynamic factories first, then built-in fallbacks."""
        if name in ComponentFactory._connector_factories:
            return ComponentFactory._connector_factories[name](**kwargs)

        # Fallback to built-in connectors
        connectors = {
            "web": ("contextunity.router.modules.connectors.web", "WebSearchConnector"),
            "web_scraper": (
                "contextunity.router.modules.connectors.web",
                "WebScraperConnector",
            ),
            "file": ("contextunity.router.modules.connectors.file", "FileConnector"),
            "rss": ("contextunity.router.modules.connectors.rss", "RSSConnector"),
            "api": ("contextunity.router.modules.connectors.api", "APIConnector"),
        }

        if name not in connectors:
            raise RouterRegistryError(f"Unknown connector: {name}")

        module_name, class_name = connectors[name]
        module = importlib.import_module(module_name)
        cls = getattr(module, class_name)
        return cls(**kwargs)

    @staticmethod
    def create_transformer(name: str, **kwargs: Any) -> Any:
        """Instantiate a transformer by *name*, checking dynamic factories first, then built-in fallbacks."""
        if name in ComponentFactory._transformer_factories:
            return ComponentFactory._transformer_factories[name](**kwargs)

        # Fallback to built-in transformers
        transformers = {
            "metadata_mapper": (
                "contextunity.router.modules.transformers.metadata",
                "MetadataMapper",
            ),
            "summarizer": (
                "contextunity.router.modules.transformers.summarization",
                "Summarizer",
            ),
        }

        if name not in transformers:
            raise RouterRegistryError(f"Unknown transformer: {name}")

        module_name, class_name = transformers[name]
        module = importlib.import_module(module_name)
        cls = getattr(module, class_name)
        return cls(**kwargs)


def _lazy_import_object(path: str) -> object:
    """Import a Python object by dotted or colon-separated path (e.g. ``pkg.mod:Class``)."""
    raw = (path or "").strip()
    if not raw:
        raise RouterRegistryError("Empty import path")
    if ":" in raw:
        mod_name, attr = raw.split(":", 1)
    elif "." in raw:
        mod_name, attr = raw.rsplit(".", 1)
    else:
        mod_name = raw
        attr = raw
    mod = importlib.import_module(mod_name)
    return getattr(mod, attr)


class Registry:
    """Key-value store with lazy import support for dynamic component hot-swapping."""

    def __init__(self, *, name: str, builtin_map: dict[str, str] | None = None) -> None:
        """Create a registry with a human-readable *name* and an optional *builtin_map* of lazy-import paths."""
        self._name = name
        self._items: dict[str, Any] = {}
        self._builtin_map: dict[str, str] = builtin_map or {}

    def has(self, key: str) -> bool:
        """Return ``True`` if *key* is registered (eagerly or via builtin map)."""
        k = key.strip()
        return k in self._items or k in self._builtin_map

    def list_keys(self) -> list[str]:
        """List all available keys in the registry."""
        return sorted(set(self._items.keys()) | set(self._builtin_map.keys()))

    def get(self, key: str) -> Any:
        """Look up *key*, lazy-importing from the builtin map if needed. Raises ``KeyError`` on miss."""
        k = key.strip()
        if k not in self._items and k in self._builtin_map:
            self._items[k] = _lazy_import_object(self._builtin_map[k])
        if k not in self._items:
            raise KeyError(f"{self._name}: unknown key '{k}'")
        return self._items[k]

    def register(self, key: str, value: Any, *, overwrite: bool = False) -> None:
        """Add *value* under *key*. Raises ``KeyError`` if already registered and *overwrite* is ``False``."""
        k = key.strip()
        if not k:
            raise RouterRegistryError(f"{self._name}: registry key must be non-empty")
        if not overwrite and k in self._items:
            raise KeyError(f"{self._name}: '{k}' already registered")
        self._items[k] = value

    def unregister(self, key: str) -> bool:
        """Remove *key* from the registry; return ``True`` if it was present."""
        k = key.strip()
        return self._items.pop(k, None) is not None


# Initialize graph registry after Registry class is defined.
# All domain graphs are now YAML-template-driven
# and registered dynamically via RegisterManifest — no builtin_map needed.
graph_registry = Registry(name="graphs")

# ---- Component Registration (Dynamic Registries) ----

# Dynamic registries for hot-swapping components
_provider_registry: dict[str, Any] = {}
_connector_registry: dict[str, Any] = {}
_transformer_registry: dict[str, Any] = {}


def register_agent(name: str) -> Any:
    """Decorator: register an agent class under *name* in ``agent_registry``."""

    def decorator(cls: Any) -> Any:
        """Register *cls* and return it unchanged."""
        agent_registry.register(name, cls, overwrite=True)
        return cls

    return decorator


def register_connector(name: str) -> Any:
    """Decorator: register a connector class under *name* (accessible via ``select_connector``)."""

    def decorator(cls: Any) -> Any:
        """Register *cls* and return it unchanged."""
        _connector_registry[name] = cls
        ComponentFactory._connector_factories[name] = lambda **kwargs: cls(**kwargs)
        return cls

    return decorator


def register_provider(name: str) -> Any:
    """Decorator: register a storage provider class under *name* (accessible via ``select_provider``)."""

    def decorator(cls: Any) -> Any:
        """Register *cls* and return it unchanged."""
        _provider_registry[name] = cls
        ComponentFactory._provider_factories[name] = lambda **kwargs: cls(**kwargs)
        return cls

    return decorator


def register_transformer(name: str) -> Any:
    """Decorator: register a transformer class under *name* (accessible via ``select_transformer``)."""

    def decorator(cls: Any) -> Any:
        """Register *cls* and return it unchanged."""
        _transformer_registry[name] = cls
        ComponentFactory._transformer_factories[name] = lambda **kwargs: cls(**kwargs)
        return cls

    return decorator


# ---- Dynamic Selection Functions ----


def select_provider(name: str, **kwargs: Any) -> Any:
    """Instantiate a provider: check the dynamic registry first, fall back to ``ComponentFactory``."""
    if name in _provider_registry:
        return _provider_registry[name](**kwargs)
    return ComponentFactory.create_provider(name, **kwargs)


def select_connector(name: str, **kwargs: Any) -> Any:
    """Instantiate a connector: check the dynamic registry first, fall back to ``ComponentFactory``."""
    if name in _connector_registry:
        return _connector_registry[name](**kwargs)
    return ComponentFactory.create_connector(name, **kwargs)


def select_transformer(name: str, **kwargs: Any) -> Any:
    """Instantiate a transformer: check the dynamic registry first, fall back to ``ComponentFactory``."""
    if name in _transformer_registry:
        return _transformer_registry[name](**kwargs)
    return ComponentFactory.create_transformer(name, **kwargs)


# ---- Agent Registry ----
# Essential for cortex agent hot-swapping and dynamic graph assembly

BUILTIN_AGENTS: dict[str, str] = {}

agent_registry: Registry = Registry(name="agents", builtin_map=BUILTIN_AGENTS)

# ---- Plugin scanning -------------------------------------------------------

logger = get_contextunit_logger(__name__)


def scan(plugin_dir: Path) -> list[Any]:
    """Scan a directory for manifest-based plugins.

    Each plugin is a subdirectory containing a ``plugin.yaml`` manifest.
    Plugins are loaded via :func:`contextunity.router.core.plugins.load_plugin`
    and receive a capability-gated :class:`PluginContext`.

    Args:
        plugin_dir: Directory to scan for plugin subdirectories.

    Returns:
        List of loaded PluginContext instances.
    """
    if not plugin_dir.exists() or not plugin_dir.is_dir():
        logger.debug("Plugin directory does not exist: %s", plugin_dir)
        return []

    loaded: list[Any] = []

    for subdir in sorted(plugin_dir.iterdir()):
        if not subdir.is_dir():
            continue
        manifest_file = subdir / "plugin.yaml"
        if not manifest_file.exists():
            manifest_file = subdir / "plugin.yml"
        if not manifest_file.exists():
            continue

        try:
            from contextunity.router.core.plugins import load_plugin

            ctx = load_plugin(subdir)
            if ctx is not None:
                loaded.append(ctx)
        except Exception as e:
            logger.error("Failed to load plugin from %s: %s", subdir, e)

    return loaded


__all__ = [
    "ComponentFactory",
    "agent_registry",  # Essential for cortex agent hot-swapping
    "graph_registry",  # Dynamic graph registration
    "register_agent",  # For custom agents
    "register_connector",  # For custom connectors
    "register_graph",  # For inline/project graphs
    "register_provider",  # For custom providers
    "register_transformer",  # For custom transformers
    "select_provider",  # Dynamic provider selection
    "select_connector",  # Dynamic connector selection
    "scan",  # Plugin directory scanning
    "select_transformer",  # Dynamic transformer selection
]
