import sys

def main():
    file_path = "services/brain/src/contextunity/brain/service/helpers.py"
    with open(file_path, "r") as f:
        content = f.read()

    # Add SecurityError to imports
    content = content.replace(
        "from contextunity.core.exceptions import ContextUnityError",
        "from contextunity.core.exceptions import ContextUnityError, SecurityError"
    )

    # validate_token_for_read / validate_token_for_write uses of PERMISSION_DENIED
    content = content.replace(
        'raise ContextUnityError(code="PERMISSION_DENIED", message=decision.reason)',
        'raise SecurityError(message=decision.reason)'
    )

    # validate_tenant_access
    content = content.replace(
"""        raise ContextUnityError(
            code="PERMISSION_DENIED",
            message=f"Tenant access denied: {tenant_id}",
        )""",
"""        raise SecurityError(
            message=f"Tenant access denied: {tenant_id}",
        )"""
    )
    
    # validate_user_access
    content = content.replace(
"""            raise ContextUnityError(
                code="PERMISSION_DENIED",
                message="User-scoped access requires a user-bound token.",
            )""",
"""            raise SecurityError(
                message="User-scoped access requires a user-bound token.",
            )"""
    )
    
    content = content.replace(
"""        raise ContextUnityError(
            code="PERMISSION_DENIED",
            message="Tenant-wide access denied for user-bound token. Must specify matching user_id.",
        )""",
"""        raise SecurityError(
            message="Tenant-wide access denied for user-bound token. Must specify matching user_id.",
        )"""
    )
    
    content = content.replace(
"""        raise ContextUnityError(
            code="PERMISSION_DENIED",
            message=f"Cross-user access denied. Token user: {token.user_id}, Requested: {user_id}",
        )""",
"""        raise SecurityError(
            message=f"Cross-user access denied. Token user: {token.user_id}, Requested: {user_id}",
        )"""
    )

    with open(file_path, "w") as f:
        f.write(content)

if __name__ == "__main__":
    main()
