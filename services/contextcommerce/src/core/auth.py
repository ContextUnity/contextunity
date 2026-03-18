"""Authorization utilities for ContextCommerce using ContextToken.

Provides capability-based access control in Django views and agents.
"""

from typing import Optional

from contextcore import ContextToken, ContextUnit, load_shared_config_from_env
from contextcore.token_utils import extract_and_verify_token_from_http_request


def get_token_from_request(request) -> Optional[ContextToken]:
    """Extract ContextToken from Django request.

    Returns:
        ContextToken if found, None otherwise
    """
    config = load_shared_config_from_env()
    return extract_and_verify_token_from_http_request(
        request,
        shield_url=config.shield_url,
        service_name="commerce",
    )


def verify_unit_access(unit: ContextUnit, token: Optional[ContextToken], operation: str = "read") -> bool:
    """Verify ContextToken can access ContextUnit based on security scopes.

    Args:
        unit: ContextUnit to check access for
        token: ContextToken to verify (None raises PermissionError — security is always enforced)
        operation: "read" or "write"

    Returns:
        True if access is allowed, False otherwise

    Raises:
        PermissionError: If token is required but missing or lacks permission
    """
    if token is None:
        raise PermissionError("Missing token: security is always enforced")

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
