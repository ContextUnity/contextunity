"""PIIUnmasker — unmask PII tokens back to real values.
Server-side only: real values never leave the server.
The LLM response contains tokens like DOC_7f3a which are replaced
with actual values before showing to the user.
"""

from __future__ import annotations

import re
from typing import Any

from contextunity.core import get_contextunit_logger

from contextunity.router.cortex.privacy.masking.store import TOKEN_PATTERN, MappingStore

logger = get_contextunit_logger(__name__)


class PIIUnmasker:
    """Unmask PII tokens in LLM responses.

    Args:
        store: MappingStore containing the token→value mappings.
    """

    def __init__(self, store: MappingStore) -> None:
        """Create a new PII unmasker.

        Pre-compiles the ``TOKEN_PATTERN`` regex for efficient scanning.

        Args:
            store: The mapping store holding token ↔ real-value mappings
                for the current session.
        """
        self._store = store
        self._token_re = re.compile(TOKEN_PATTERN)

    def unmask_text(self, text: str) -> str:
        """Find and replace all PII tokens in text with real values.

        Tokens not found in the store are left as-is.

        Args:
            text: Text containing PII tokens.

        Returns:
            Text with tokens replaced by real values.
        """
        if not text:
            return text
        return self._store.resolve_all_tokens(text)

    def unmask_dict(self, data: dict[str, Any]) -> dict[str, Any]:
        """Recursively unmask PII tokens in a dict.

        Handles nested dicts and lists.

        Args:
            data: Dict potentially containing PII tokens in string values.

        Returns:
            New dict with tokens replaced by real values.
        """
        return self._unmask_recursive(data)

    def unmask_list(self, data: list[Any]) -> list[Any]:
        """Recursively unmask PII tokens in a list structure.

        Handles nested dicts, lists, and plain strings at any depth.

        Args:
            data: List potentially containing token strings or nested
                structures with token strings.

        Returns:
            New list with all recognized tokens replaced by real values.
        """
        return [self._unmask_recursive(item) for item in data]

    def _unmask_recursive(self, obj: Any) -> Any:
        """Walk an arbitrary structure and unmask all string values.

        Dispatches to ``unmask_text`` for strings, recurses into dicts
        and lists, and returns other types unchanged.

        Args:
            obj: Any Python object (str, dict, list, or passthrough).

        Returns:
            The object with all recognized tokens replaced.
        """
        if isinstance(obj, str):
            return self.unmask_text(obj)
        elif isinstance(obj, dict):
            return {k: self._unmask_recursive(v) for k, v in obj.items()}
        elif isinstance(obj, list):
            return [self._unmask_recursive(item) for item in obj]
        return obj

    def has_tokens(self, text: str) -> bool:
        """Check whether text contains any PII masking tokens.

        Args:
            text: The text to scan.

        Returns:
            ``True`` if at least one ``TOKEN_PATTERN`` match is found.
        """
        return bool(self._token_re.search(text))
