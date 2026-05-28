"""Registry core -- provider instantiation, caching, and lookup by model identifier.

Provides the generic ``Registry`` and ``ModelKey`` classes used to instantiate
and retrieve models and embedding providers. Supports lazy importing from string paths
and wildcard mappings (e.g., matching ``openai/*`` dynamically).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Generic, TypeVar, cast

from contextunity.router.core.exceptions import RouterRegistryError

TItem = TypeVar("TItem")


class Registry(Generic[TItem]):
    """Generic registry for lazy-loaded system components.

    Maintains a cache of registered items and a map of built-in paths for dynamic,
    on-demand importing. Supports wildcard registration lookup.
    """

    def __init__(self, *, name: str, builtin_map: dict[str, str] | None = None) -> None:
        """Initialize the Registry instance.

        Args:
            name: Readable identifier of the registry (used in error messages).
            builtin_map: Optional dictionary mapping keys to importable Python paths
                (e.g., {"openai/*": "contextunity.router.modules.models.llm.openai:OpenAI"}).
        """
        self._name = name
        self._items: dict[str, TItem] = {}
        self._builtin_map: dict[str, str] = builtin_map or {}

    def get(self, key: str) -> TItem:
        """Retrieve a registered item by its key, resolving and loading it lazily if needed.

        Looks up exact matches first, then falls back to wildcard matching (e.g.,
        matching "openai/gpt-4o" with "openai/*") inside both the cache and the
        built-in import map.

        Args:
            key: The lookup string key.

        Returns:
            The instantiated registry item.

        Raises:
            KeyError: If the key is unknown and cannot be resolved or lazy-loaded.
        """
        import importlib

        k = key.strip()
        if k not in self._items:
            raw: str | None = None

            # Exact builtin
            if k in self._builtin_map:
                raw = self._builtin_map[k]
            else:
                # Wildcard provider registration: allow `provider/*` to match any `provider/<name>`.
                if "/" in k:
                    provider, _name = k.split("/", 1)
                    wildcard = f"{provider}/*"
                    if wildcard in self._items:
                        return self._items[wildcard]
                    if wildcard in self._builtin_map:
                        raw = self._builtin_map[wildcard]

            if raw is not None:
                # Lazy import
                if ":" in raw:
                    mod_name, attr = raw.split(":", 1)
                elif "." in raw:
                    mod_name, attr = raw.rsplit(".", 1)
                else:
                    mod_name = raw
                    attr = raw
                mod = importlib.import_module(mod_name)
                self._items[k] = cast(TItem, getattr(mod, attr))

        # If exact key is missing, retry wildcard from explicit registrations
        if k not in self._items and "/" in k:
            provider, _name = k.split("/", 1)
            wildcard = f"{provider}/*"
            if wildcard in self._items:
                return self._items[wildcard]

        if k not in self._items:
            raise KeyError(f"{self._name}: unknown key '{k}'")
        return self._items[k]

    def register(self, key: str, value: TItem, *, overwrite: bool = False) -> None:
        """Explicitly register an item in the registry.

        Args:
            key: Unique lookup key.
            value: The instance/item to register.
            overwrite: Whether to allow replacing an existing registered item.

        Raises:
            ValueError: If the key is empty.
            KeyError: If the key is already registered and overwrite is False.
        """
        k = key.strip()
        if not k:
            raise RouterRegistryError(f"{self._name}: registry key must be non-empty")
        if not overwrite and k in self._items:
            raise KeyError(f"{self._name}: '{k}' already registered")
        self._items[k] = value


@dataclass(frozen=True)
class ModelKey:
    """Parsed model provider and name identifiers.

    Enables safe structured passing of parsed provider keys throughout the LLM router.
    """

    provider: str
    name: str

    def as_str(self) -> str:
        """Format the key as a standard provider/name string.

        Returns:
            The combined string representation (e.g. "openai/gpt-4o").
        """
        return f"{self.provider}/{self.name}"
