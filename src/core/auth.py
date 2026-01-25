"""Authorization utilities for ContextCommerce using ContextToken.

This module provides integration with ContextToken from contextcore
for capability-based access control in Django views and agents.
"""

from typing import Optional
from contextcore import ContextUnit, ContextToken


def get_token_from_request(request) -> Optional[ContextToken]:
    """Extract ContextToken from Django request.

    Looks for token in:
    1. request.META['HTTP_AUTHORIZATION'] (Bearer token)
    2. request.session.get('context_token')
    3. request.context_token (if set by middleware)

    Returns:
        ContextToken if found, None otherwise
    """
    # Check Authorization header
    auth_header = request.META.get("HTTP_AUTHORIZATION", "")
    if auth_header.startswith("Bearer "):
        token_str = auth_header[7:]
        # Parse token string to ContextToken (simplified - in production use proper parsing)
        # For now, create a basic token
        return ContextToken(token_id=token_str, permissions=())

    # Check session
    if hasattr(request, "session"):
        token_data = request.session.get("context_token")
        if token_data:
            return ContextToken(
                token_id=token_data.get("token_id", ""),
                permissions=tuple(token_data.get("permissions", [])),
                exp_unix=token_data.get("exp_unix"),
            )

    # Check request attribute (set by middleware)
    if hasattr(request, "context_token"):
        return request.context_token

    return None


def verify_unit_access(
    unit: ContextUnit, token: Optional[ContextToken], operation: str = "read"
) -> bool:
    """Verify ContextToken can access ContextUnit based on security scopes.

    Args:
        unit: ContextUnit to check access for
        token: ContextToken to verify (None = no restrictions if security disabled)
        operation: "read" or "write"

    Returns:
        True if access is allowed, False otherwise

    Raises:
        PermissionError: If token is required but missing or lacks permission
    """
    if token is None:
        # In development, allow if no token (security disabled)
        # In production, this should raise PermissionError
        return True

    if token.is_expired():
        raise PermissionError("Token expired")

    if not unit.security:
        return True  # No security scopes, allow access

    scopes = unit.security
    if operation == "read":
        return token.can_read(scopes)
    elif operation == "write":
        return token.can_write(scopes)
    else:
        raise ValueError(f"Invalid operation: {operation}")


def require_token_permission(permission: str):
    """Django decorator to require ContextToken with specific permission.

    Usage:
        @require_token_permission("catalog:read")
        def my_view(request):
            ...
    """

    def decorator(view_func):
        def wrapper(request, *args, **kwargs):
            token = get_token_from_request(request)
            if token is None:
                from django.http import HttpResponseForbidden

                return HttpResponseForbidden("Missing authorization token")

            if not token.has_permission(permission):
                from django.http import HttpResponseForbidden

                return HttpResponseForbidden(f"Missing permission: {permission}")

            request.context_token = token
            return view_func(request, *args, **kwargs)

        return wrapper

    return decorator
