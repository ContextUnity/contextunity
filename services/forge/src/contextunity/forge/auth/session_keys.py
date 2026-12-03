"""Forge HTTP session keys; cookies contain no operator bearer."""

SESSION_AUTH_KEY = "forge_dashboard_auth"
SESSION_ID_KEY = "forge_session_id"
SESSION_CSRF_KEY = "forge_csrf_token"

__all__ = ["SESSION_AUTH_KEY", "SESSION_CSRF_KEY", "SESSION_ID_KEY"]
