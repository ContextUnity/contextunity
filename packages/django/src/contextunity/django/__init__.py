"""Typed ContextUnity client and lifecycle adapters for Django applications."""

from __future__ import annotations

from contextunity.core.sdk.client import ContextUnityClient

from .client import contextunity_client

__all__ = ["ContextUnityClient", "contextunity_client"]
