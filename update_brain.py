import sys

def main():
    file_path = "services/router/src/contextunity/router/cortex/graphs/compiler/platform_tools/brain.py"
    with open(file_path, "r") as f:
        content = f.read()

    # 1. Update _get_brain_client
    old_client_func = """# Per-tenant BrainClient cache — same pattern as modules/tools/brain_memory_tools.py
_brain_clients: dict[str, object] = {}


def _get_brain_client(tenant_id: str):
    \"\"\"Get or create BrainClient for a specific tenant.\"\"\"
    if tenant_id not in _brain_clients:
        from contextunity.core.sdk import BrainClient

        from contextunity.router.core.brain_token import get_brain_service_token

        _brain_clients[tenant_id] = BrainClient(
            tenant_id=tenant_id,
            token=get_brain_service_token(),
        )
    return _brain_clients[tenant_id]"""
    new_client_func = """def _get_brain_client(tenant_id: str, access_token):
    \"\"\"Get BrainClient for a specific tenant using the caller token.\"\"\"
    from contextunity.core.sdk import BrainClient

    return BrainClient(
        tenant_id=tenant_id,
        token=access_token,
    )"""
    content = content.replace(old_client_func, new_client_func)

    # 2. _brain_search_executor
    content = content.replace(
"""    tenant_id = resolve_tenant_from_state(state, binding="brain_search")

    client = _get_brain_client(tenant_id)""",
"""    tenant_id = resolve_tenant_from_state(state, binding="brain_search")
    access_token = state.get("__token__")

    client = _get_brain_client(tenant_id, access_token)"""
    )

    # 3. _brain_memory_read_executor
    content = content.replace(
"""    tenant_id = resolve_tenant_from_state(state, binding="brain_memory_read")
    user_id = config.user_id or state.get("user_id", "anonymous")

    client = _get_brain_client(tenant_id)""",
"""    tenant_id = resolve_tenant_from_state(state, binding="brain_memory_read")
    access_token = state.get("__token__")
    token_user_id = getattr(access_token, "user_id", None)
    if token_user_id is None:
        raise PermissionError("brain_memory_read requires a user-bound token")
    user_id = token_user_id

    client = _get_brain_client(tenant_id, access_token)"""
    )

    # 4. _brain_memory_write_executor
    content = content.replace(
"""    tenant_id = resolve_tenant_from_state(state, binding="brain_memory_write")
    user_id = config.user_id or state.get("user_id", "anonymous")
    session_id = state.get("session_id", "")""",
"""    tenant_id = resolve_tenant_from_state(state, binding="brain_memory_write")
    access_token = state.get("__token__")
    token_user_id = getattr(access_token, "user_id", None)
    if token_user_id is None:
        raise PermissionError("brain_memory_write requires a user-bound token")
    user_id = token_user_id
    session_id = state.get("session_id", "")"""
    )
    content = content.replace(
"""    client = _get_brain_client(tenant_id)

    episode_id = await client.add_episode(
        tenant_id=tenant_id,
        user_id=user_id,""",
"""    client = _get_brain_client(tenant_id, access_token)

    episode_id = await client.add_episode(
        tenant_id=tenant_id,
        user_id=user_id,"""
    )

    # 5. _brain_blackboard_write_executor
    content = content.replace(
"""    tenant_id = resolve_tenant_from_state(state, binding="brain_blackboard_write")

    # Collect content""",
"""    tenant_id = resolve_tenant_from_state(state, binding="brain_blackboard_write")
    access_token = state.get("__token__")

    # Collect content"""
    )
    content = content.replace(
"""        }

    client = _get_brain_client(tenant_id)

    result = await client.write_blackboard(""",
"""        }

    client = _get_brain_client(tenant_id, access_token)

    result = await client.write_blackboard("""
    )

    # 6. _brain_blackboard_read_executor
    content = content.replace(
"""    tenant_id = resolve_tenant_from_state(state, binding="brain_blackboard_read")

    client = _get_brain_client(tenant_id)""",
"""    tenant_id = resolve_tenant_from_state(state, binding="brain_blackboard_read")
    access_token = state.get("__token__")

    client = _get_brain_client(tenant_id, access_token)"""
    )

    # 7. _brain_kg_query_executor
    content = content.replace(
"""    tenant_id = resolve_tenant_from_state(state, binding="brain_kg_query")

    entity = config.entity or state.get("entity", "")

    client = _get_brain_client(tenant_id)""",
"""    tenant_id = resolve_tenant_from_state(state, binding="brain_kg_query")
    access_token = state.get("__token__")

    entity = config.entity or state.get("entity", "")

    client = _get_brain_client(tenant_id, access_token)"""
    )

    # 8. _brain_upsert_executor
    content = content.replace(
"""    tenant_id = resolve_tenant_from_state(state, binding="brain_upsert")

    content = state.get("final_output", "")
    if isinstance(content, dict):
        content = str(content)

    client = _get_brain_client(tenant_id)""",
"""    tenant_id = resolve_tenant_from_state(state, binding="brain_upsert")
    access_token = state.get("__token__")

    content = state.get("final_output", "")
    if isinstance(content, dict):
        content = str(content)

    client = _get_brain_client(tenant_id, access_token)"""
    )

    with open(file_path, "w") as f:
        f.write(content)

if __name__ == "__main__":
    main()
