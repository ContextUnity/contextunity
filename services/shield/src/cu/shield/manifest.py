"""Manifest parsing logic for cu.shield."""

from __future__ import annotations

SERVICE_PERMISSIONS_MAP = {
    "brain": ["brain:read", "brain:write", "trace:read", "trace:write", "memory:read", "memory:write"],
    "router": ["router:execute", "tools:register"],
    "worker": ["worker:execute", "worker:schedule"],
    "zero": ["zero:*"],
    "shield": ["shield:secrets:read", "shield:secrets:write"],
}


def extract_permissions_from_manifest(manifest_dict: dict) -> set[str]:
    """Parse a ContextUnityProject manifest and yield the required permissions.

    Permission derivation:
    1. Service-level: enabled services → standard read/write permissions
    2. Graph-level: router.graph.template → graph:{template} (scoped, not wildcard)
    3. Tool-level: each registered tool → tool:{name} + tool:{name}_validate
    4. Shield is always included (secrets access required for bootstrap)
    """
    permissions = set()
    services_dict = manifest_dict.get("services", {})

    for service, perms in SERVICE_PERMISSIONS_MAP.items():
        if service == "shield":
            # Shield is always required for secrets/bootstrap
            permissions.update(perms)
        elif services_dict.get(service, {}).get("enabled"):
            permissions.update(perms)

    router = manifest_dict.get("router", {})

    # ── Graph access: scoped to the template declared in manifest ──
    graph = router.get("graph", {})
    template = graph.get("template")
    if template:
        permissions.add(f"graph:{template}")

    # ── Tool access: explicit tools list ──
    for tool_group in router.get("tools", []):
        tools_list = tool_group.get("tools", [tool_group]) if "tools" in tool_group else [tool_group]
        for tool in tools_list:
            tool_name = tool.get("name")
            if tool_name:
                permissions.add(f"tool:{tool_name}")
                permissions.add(f"tool:{tool_name}_validate")

    # ── Tool access: inline tools from graph nodes ──
    for node in graph.get("nodes", []):
        if node.get("type") == "tool":
            tool_binding = node.get("tool_binding")
            if tool_binding:
                # Strip mode suffix if present e.g. "medical_sql:execute" -> "medical_sql"
                tool_name = tool_binding.split(":")[0] if ":" in tool_binding else tool_binding
                permissions.add(f"tool:{tool_name}")
                permissions.add(f"tool:{tool_name}_validate")

    return permissions
