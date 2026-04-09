"""
Component Registry for Harvester.

Provides automatic discovery and registration of fetchers and transformers.
External modules can be registered via HARVESTER_MODULES env var.
"""

import importlib
from typing import Callable, Dict, List, Optional, Type

from cu.core import get_context_unit_logger

logger = get_context_unit_logger(__name__)


class Registry:
    """
    Central registry for harvester components.

    Components are registered via decorators:
        @Registry.register_fetcher("http")
        class HttpFetcher(BaseFetcher): ...

        @Registry.register_transformer("xlsx")
        class XlsxTransformer(BaseTransformer): ...

    External modules are discovered via HARVESTER_MODULES env var:
        HARVESTER_MODULES=projects.demo_project.harvester.fetchers,projects.demo_project.harvester.transformers
    """

    _fetchers: Dict[str, Type] = {}
    _transformers: Dict[str, Type] = {}
    _discovered: bool = False

    @classmethod
    def register_fetcher(cls, name: str) -> Callable:
        """Decorator to register a fetcher class."""

        def decorator(klass: Type) -> Type:
            cls._fetchers[name] = klass
            logger.debug(f"Registered fetcher: {name} -> {klass.__name__}")
            return klass

        return decorator

    @classmethod
    def register_transformer(cls, name: str) -> Callable:
        """Decorator to register a transformer class."""

        def decorator(klass: Type) -> Type:
            cls._transformers[name] = klass
            logger.debug(f"Registered transformer: {name} -> {klass.__name__}")
            return klass

        return decorator

    @classmethod
    def get_fetcher_class(cls, name: str) -> Optional[Type]:
        """Get fetcher class by name."""
        cls._ensure_discovered()
        return cls._fetchers.get(name)

    @classmethod
    def get_transformer_class(cls, name: str) -> Optional[Type]:
        """Get transformer class by name."""
        cls._ensure_discovered()
        return cls._transformers.get(name)

    @classmethod
    def list_components(cls) -> Dict[str, List[str]]:
        """List all registered components."""
        cls._ensure_discovered()
        return {
            "fetchers": list(cls._fetchers.keys()),
            "transformers": list(cls._transformers.keys()),
        }

    @classmethod
    def _ensure_discovered(cls):
        """Ensure autodiscover has been run."""
        if not cls._discovered:
            cls.autodiscover()

    @classmethod
    def autodiscover(cls):
        """
        Discover and import all component modules.

        1. First imports built-in components from cu.commerce.harvester
        2. Then imports external modules from HARVESTER_MODULES env var
        """
        if cls._discovered:
            return

        import sys
        from pathlib import Path

        # Add root projects directory to sys.path if not already there
        # root is parents[2] of src/harvester/registry.py (i.e. 'cu' folder)
        root = Path(__file__).resolve().parents[3]
        if root.exists() and str(root) not in sys.path:
            sys.path.insert(0, str(root))

        cls._discovered = True

        # Built-in modules in commerce (import package __init__ which imports all)
        builtin_modules = [
            "cu.commerce.harvester.fetchers",
            "cu.commerce.harvester.transformers",
        ]

        for module_path in builtin_modules:
            cls._import_module(module_path)

        # External modules from env var
        # Format: comma-separated list of module paths
        # Example: HARVESTER_MODULES=projects.demo_project.harvester.fetchers,projects.demo_project.harvester.transformers
        try:
            from django.conf import settings

            external_modules = getattr(settings, "HARVESTER_MODULES", "")
        except Exception:
            external_modules = ""

        if external_modules:
            for module_path in external_modules.split(","):
                module_path = module_path.strip()
                if module_path:
                    cls._import_module(module_path)

        logger.info(f"Registry: {len(cls._fetchers)} fetchers, {len(cls._transformers)} transformers")

    @classmethod
    def _import_module(cls, module_path: str):
        """Import a module to trigger component registration."""
        try:
            importlib.import_module(module_path)
            logger.debug(f"Imported: {module_path}")
        except ImportError as e:
            logger.warning(f"Could not import {module_path}: {e}")
        except Exception as e:
            logger.error(f"Error importing {module_path}: {e}")
