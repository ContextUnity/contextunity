"""Authorization utilities for ContextCommerce using ContextToken.

This module provides integration with ContextToken from contextcore
for capability-based access control in Django views and agents.

DEPRECATED: Use contextcore.extract_token_from_http_request() instead.
This module is kept for backward compatibility.
"""

from typing import Optional
from contextcore import ContextUnit, ContextToken, extract_token_from_http_request


# Re-export from contextcore for backward compatibility
def get_token_from_request(request) -> Optional[ContextToken]:
    """Extract ContextToken from Django request.
    
    DEPRECATED: Use contextcore.extract_token_from_http_request() instead.
    
    Returns:
        ContextToken if found, None otherwise
    """
    return extract_token_from_http_request(request)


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
