"""
Harvester Fetchers Package.

Available fetchers:
- HttpFetcher: Standard HTTP/HTTPS file download
- BasicAuthFetcher: HTTP with Basic Authentication
- ApiKeyFetcher: HTTP with API key as query parameter
- FormLoginFetcher: HTML form login + download
- CookieSessionFetcher: Cookie-based session + ZIP extraction
- ImapFetcher: Download from email attachments via IMAP
"""

from .api_key_fetcher import ApiKeyFetcher
from .basic_auth_fetcher import BasicAuthFetcher
from .cookie_session_fetcher import CookieSessionFetcher
from .form_login_fetcher import FormLoginFetcher
from .http_fetcher import HttpFetcher
from .imap_fetcher import ImapFetcher

__all__ = [
    "HttpFetcher",
    "BasicAuthFetcher",
    "ApiKeyFetcher",
    "FormLoginFetcher",
    "CookieSessionFetcher",
    "ImapFetcher",
]
