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
        """Recursively unmask PII tokens in a list."""
        return [self._unmask_recursive(item) for item in data]

    def _unmask_recursive(self, obj: Any) -> Any:
        """Walk any structure and unmask string values."""
        if isinstance(obj, str):
            return self.unmask_text(obj)
        elif isinstance(obj, dict):
            return {k: self._unmask_recursive(v) for k, v in obj.items()}
        elif isinstance(obj, list):
            return [self._unmask_recursive(item) for item in obj]
        return obj

    def has_tokens(self, text: str) -> bool:
        """Check if text contains any PII tokens."""
        return bool(self._token_re.search(text))
