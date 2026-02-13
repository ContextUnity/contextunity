"""
Core abstractions for Harvester system.
"""

from abc import ABC, abstractmethod
from typing import Any, Dict, Optional, TypeVar, Protocol
from pathlib import Path

TConfig = TypeVar("TConfig", bound=Dict[str, Any])


class FetcherContext(Protocol):
    """Context passed to fetcher."""

    supplier_code: str
    source_id: str
    config: Dict[str, Any]


class TransformerContext(Protocol):
    """Context passed to transformer."""

    dealer_id: int
    supplier_code: str
    source_id: str


class BaseFetcher(ABC):
    """
    Abstract base class for data fetchers.

    A Fetcher is responsible for retrieving raw data (files, API responses)
    from a source and returning a local path or raw data structure.
    """

    def __init__(self, config: Dict[str, Any] = None):
        self.config = config or {}

    @abstractmethod
    def fetch(self, url: str, dest_path: Path, **kwargs) -> Optional[str]:
        """
        Fetch data from source.

        Args:
            url: Source URL (or connection string)
            dest_path: Destination path for file-based fetches
            **kwargs: Additional runtime arguments

        Returns:
            Original filename/identifier if successful, None otherwise.
        """
        pass


class BaseTransformer(ABC):
    """
    Abstract base class for data transformers.

    A Transformer converts raw data (Excel rows, JSON objects)
    into normalized Product/Stock/Price structures.
    """

    def __init__(self, config: Dict[str, Any] = None):
        self.config = config or {}

        # For backwards compatibility with transformers that use self.context.config
        class SimpleContext:
            def __init__(self, config_dict):
                self.config = config_dict

        self.context = SimpleContext(self.config)

    @abstractmethod
    def transform(self, payload: Any, **kwargs) -> Dict[str, Any]:
        """
        Transform raw payload into normalized result.

        Args:
            payload: Raw data (file path for file-based, dict for API-based)
            **kwargs: Additional arguments

        Returns:
            Dict containing 'items' list, 'errors' list, and 'stats' dict.
        """
        pass
