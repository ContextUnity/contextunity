"""
Harvester Fetchers Package.

Available fetchers:
- HttpFetcher: Standard HTTP/HTTPS file download
"""

from .http_fetcher import HttpFetcher

__all__ = ["HttpFetcher"]
