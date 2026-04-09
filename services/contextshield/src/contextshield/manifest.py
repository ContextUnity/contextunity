"""Manifest parsing logic for ContextShield."""

from __future__ import annotations

SERVICE_PERMISSIONS_MAP = {
    "brain": ["brain:read", "brain:write"],
    "router": ["router:execute", "tools:register"],
    "worker": ["worker:execute", "worker:schedule"],
    "zero": ["zero:*"],
    "shield": ["shield:secrets:read", "shield:secrets:write"],
    "commerce": ["graph:commerce"],
    "medical": ["graph:medical"],
}


def extract_permissions_from_manifest(manifest_dict: dict) -> set[str]:
    """Parse a ContextUnityProject manifest and yield the required permissions."""
    permissions = set()
    services_dict = manifest_dict.get("services", {})

    if services_dict.get("brain", {}).get("enabled"):
        permissions.update(SERVICE_PERMISSIONS_MAP["brain"])
    if services_dict.get("router", {}).get("enabled"):
        permissions.update(SERVICE_PERMISSIONS_MAP["router"])
    if services_dict.get("zero", {}).get("enabled"):
        permissions.update(SERVICE_PERMISSIONS_MAP["zero"])
    if services_dict.get("worker", {}).get("enabled"):
        permissions.update(SERVICE_PERMISSIONS_MAP["worker"])
    # Shield is fundamentally required for reading secrets payload bounds
    permissions.update(SERVICE_PERMISSIONS_MAP["shield"])

    router = manifest_dict.get("router", {})

    # Extract tools from explicit tools list
    for tool_group in router.get("tools", []):
        # Handle both RouterTool and RouterToolGroup
        tools_list = tool_group.get("tools", [tool_group]) if "tools" in tool_group else [tool_group]
        for tool in tools_list:
            tool_name = tool.get("name")
            if tool_name:
                permissions.add(f"tool:{tool_name}")
                permissions.add(f"tool:{tool_name}_validate")

    # Extract inline tools from graph nodes
    graph = router.get("graph", {})
    for node in graph.get("nodes", []):
        if node.get("type") == "tool":
            tool_binding = node.get("tool_binding")
            if tool_binding:
                # Strip mode suffix if present e.g. "medical_sql:execute" -> "medical_sql"
                tool_name = tool_binding.split(":")[0] if ":" in tool_binding else tool_binding
                permissions.add(f"tool:{tool_name}")
                permissions.add(f"tool:{tool_name}_validate")

    # Derive graph from template mode
    graph = router.get("graph", {})
    template = graph.get("template")
    if template:
        if template in ["sql_analytics"] or "medical" in template:
            permissions.update(SERVICE_PERMISSIONS_MAP["medical"])
            # Requires Trace & Memory for historical states
            permissions.update(["trace:write", "trace:read", "memory:write", "memory:read", "graph:*"])
        elif template in ["news_writer", "product_writer"]:
            permissions.update(SERVICE_PERMISSIONS_MAP["commerce"])
            permissions.update(["trace:write", "trace:read", "memory:write", "memory:read", "graph:*"])
        else:
            permissions.add(f"graph:{template}")

    # Fallback missing things
    permissions.update(["graph:*"])  # Router generally needs access to dispatch various sub-graphs

    return permissions
