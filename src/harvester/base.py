from abc import ABC, abstractmethod
from typing import List, Any, Dict


class BaseFetcher(ABC):
    """Abstract base class for all data fetchers."""

    @abstractmethod
    async def fetch(self) -> List[Any]:
        """Fetch raw products from the source."""
        pass


class BaseTransformer(ABC):
    """Abstract base class for all data transformers."""

    @abstractmethod
    def transform(self, raw_item: Any) -> Dict[str, Any]:
        """Transform raw item into canonical DealerProductCurrent fields."""
        pass
