"""Canonical permission registry and access tier profiles for ContextUnity.

Defines:
- Permissions: All permission string constants (domain:action format)
- UserNamespace: Access tier within a tenant (free/pro/admin/system)
- PERMISSION_INHERITANCE: Parent → children relationships
- NAMESPACE_PROFILES: User tier → default permission sets
- PROJECT_PROFILES: Common project configurations
- expand_permissions(): Resolve inherited permissions
"""

from __future__ import annotations


class Permissions:
    """Canonical permission constants for ContextUnity.

    Format: ``{domain}:{action}``

    Two modes of use:

    1. **Static constants** — predefined common permissions::

        token.has_permission(Permissions.BRAIN_READ)

    2. **Dynamic builders** — for concrete tool/graph names::

        Permissions.tool("my_sql_executor")   → "tool:my_sql_executor"
        Permissions.graph("rag_retrieval")    → "graph:rag_retrieval"
        Permissions.service("brain", "read")  → "brain:read"
    """

    # ── Service Access ──────────────────────────────────
    DISPATCHER_EXECUTE = "dispatcher:execute"
    ROUTER_INVOKE = "router:invoke"
    BRAIN_READ = "brain:read"
    BRAIN_WRITE = "brain:write"
    SHIELD_CHECK = "shield:check"
    ZERO_ALL = "zero:*"  # Wildcard — access to all Zero operations
    ZERO_ANONYMIZE = "zero:anonymize"
    ZERO_DEANONYMIZE = "zero:deanonymize"
    ZERO_CHECK_PII = "zero:check_pii"
    ZERO_AUDIT = "zero:audit"
    WORKER_SCHEDULE = "worker:schedule"

    # ── Graph Access ────────────────────────────────────
    GRAPH_RAG = "graph:rag"
    GRAPH_COMMERCE = "graph:commerce"
    GRAPH_NEWS = "graph:news"
    GRAPH_MEDICAL = "graph:medical"
    GRAPH_DISPATCHER = "graph:dispatcher"
    GRAPH_ALL = "graph:*"  # Wildcard — access to all graphs

    # ── Memory & Trace ──────────────────────────────────
    MEMORY_READ = "memory:read"
    MEMORY_WRITE = "memory:write"
    TRACE_WRITE = "trace:write"
    TRACE_READ = "trace:read"

    # ── Tool Access ─────────────────────────────────────
    # Common categories (shortcuts for well-known tools)
    TOOL_BRAIN_SEARCH = "tool:brain_search"
    TOOL_WEB_SEARCH = "tool:web_search"
    TOOL_MEMORY = "tool:memory"
    TOOL_SQL = "tool:sql"
    TOOL_FILE = "tool:file"
    TOOL_API = "tool:api"
    TOOL_ALL = "tool:*"  # Wildcard — access to all tools

    # ── Admin ───────────────────────────────────────────
    ADMIN_READ = "admin:read"
    ADMIN_WRITE = "admin:write"
    ADMIN_TRACE = "admin:trace"
    ADMIN_ALL = "admin:all"

    # ── Builders ────────────────────────────────────────

    @staticmethod
    def tool(name: str, scope: str | None = None) -> str:
        """Build a permission string for a specific tool, optionally scoped.

        Args:
            name: Exact tool name as registered in discover_all_tools().
                  Examples: "brain_search", "shield_scan", "execute_sql"
            scope: Optional operation scope within the tool.
                   Use :class:`ToolScope` constants: ``"read"``, ``"write"``, ``"admin"``.
                   If None, grants full access to all scopes of that tool.

        Returns:
            Permission string:
            - ``"tool:sql"``        — full access (all scopes)
            - ``"tool:sql:read"``   — read-only scope
            - ``"tool:sql:write"``  — write scope (includes read)
            - ``"tool:sql:admin"``  — admin scope (destructive ops)

        Example::

            # Full access to a tool
            Permissions.tool("sql")            # "tool:sql"

            # Scoped access
            Permissions.tool("sql", "read")    # "tool:sql:read"  — SELECT only
            Permissions.tool("sql", "write")   # "tool:sql:write" — + INSERT/UPDATE
            Permissions.tool("sql", "admin")   # "tool:sql:admin" — + DELETE/DROP

            # In token minting
            builder.mint_root(permissions=[
                Permissions.tool("sql", "read"),      # SELECT only
                Permissions.tool("brain_search"),      # full access
                Permissions.tool("execute_cmd", "read"),# ls, cat only
            ])
        """
        if scope:
            return f"tool:{name}:{scope}"
        return f"tool:{name}"

    @staticmethod
    def graph(name: str) -> str:
        """Build a permission string for a specific graph by name.

        Args:
            name: Graph key as registered in graph_registry.
                  Examples: "rag_retrieval", "commerce_search", "dispatcher_agent"

        Returns:
            Permission string like ``"graph:rag_retrieval"``

        Example::

            builder.mint_root(permissions=[
                Permissions.graph("rag_retrieval"),
                Permissions.graph("commerce_search"),
            ])
        """
        return f"graph:{name}"

    @staticmethod
    def service(domain: str, action: str) -> str:
        """Build a permission string from domain and action.

        Args:
            domain: Service or resource namespace (e.g. "brain", "memory")
            action: Specific operation (e.g. "read", "write")

        Returns:
            Permission string like ``"brain:read"``
        """
        return f"{domain}:{action}"


class UserNamespace:
    """Access tier within a tenant.

    Not a permission — a scope boundary that maps to a default set
    of permissions via :data:`NAMESPACE_PROFILES`.
    """

    DEFAULT = "default"
    FREE = "free"
    PRO = "pro"
    ADMIN = "admin"
    SYSTEM = "system"

    ALL = frozenset({"default", "free", "pro", "admin", "system"})


# ── Tool Scope & Policy System ──────────────────────────────────────


class ToolScope:
    """Operation scope within a tool.

    Permission format: ``tool:{name}:{scope}``
    Example: ``tool:sql:read``, ``tool:execute_cmd:write``

    Scope hierarchy: ``admin`` > ``write`` > ``read``
    Higher scope implies all lower scopes.
    """

    READ = "read"  # Safe, no side effects (SELECT, ls, cat)
    WRITE = "write"  # Modifications, reversible (INSERT/UPDATE, sed, mv)
    ADMIN = "admin"  # Destructive, irreversible (DELETE/DROP, rm -rf, chmod)

    # Hierarchy: higher scope implies lower scopes
    HIERARCHY = ("read", "write", "admin")


class ToolRisk:
    """Risk classification for a tool operation.

    Determines what happens when an operation at a given scope is attempted.
    """

    SAFE = "safe"  # Auto-execute without confirmation
    CONFIRM = "confirm"  # Requires human-in-the-loop approval
    DENY = "deny"  # Blocked entirely, even with permission


class ToolPolicy:
    """Defines risk classification per scope for a tool.

    Controls SHOULD (safety gate), not CAN (authorization).
    A token may grant ``tool:sql:write`` permission, but the policy
    can still require HITL confirmation for write operations.

    Args:
        tool_name: Name of the tool this policy applies to.
        scope_risk: Mapping of scope → risk level.
        denied_patterns: Regex patterns that always block (regardless of scope).

    Example::

        sql_policy = ToolPolicy(
            tool_name="sql",
            scope_risk={
                ToolScope.READ:  ToolRisk.SAFE,     # SELECT → auto-execute
                ToolScope.WRITE: ToolRisk.CONFIRM,  # INSERT/UPDATE → HITL
                ToolScope.ADMIN: ToolRisk.DENY,      # DELETE/DROP → blocked
            },
        )

        cmd_policy = ToolPolicy(
            tool_name="execute_cmd",
            scope_risk={
                ToolScope.READ:  ToolRisk.SAFE,     # ls, cat, grep
                ToolScope.WRITE: ToolRisk.CONFIRM,  # sed, mv, cp
                ToolScope.ADMIN: ToolRisk.DENY,      # rm, chmod, chown
            },
            denied_patterns=(r"rm\\s+-rf", r":\\(\\)\\{"),  # Always block
        )
    """

    __slots__ = ("tool_name", "scope_risk", "denied_patterns")

    def __init__(
        self,
        *,
        tool_name: str,
        scope_risk: dict[str, str] | None = None,
        denied_patterns: tuple[str, ...] = (),
    ) -> None:
        self.tool_name = tool_name
        self.scope_risk = scope_risk or {
            ToolScope.READ: ToolRisk.SAFE,
            ToolScope.WRITE: ToolRisk.CONFIRM,
            ToolScope.ADMIN: ToolRisk.DENY,
        }
        self.denied_patterns = denied_patterns

    def risk_for_scope(self, scope: str) -> str:
        """Get risk level for a given scope.

        Returns :attr:`ToolRisk.DENY` if scope is unknown.
        """
        return self.scope_risk.get(scope, ToolRisk.DENY)

    def __repr__(self) -> str:
        return f"ToolPolicy(tool_name={self.tool_name!r}, scope_risk={self.scope_risk!r})"


# ── Permission Inheritance ──────────────────────────────
# Parent permission implies all children.

PERMISSION_INHERITANCE: dict[str, tuple[str, ...]] = {
    Permissions.ADMIN_ALL: (
        Permissions.ADMIN_READ,
        Permissions.ADMIN_WRITE,
        Permissions.ADMIN_TRACE,
        Permissions.BRAIN_READ,
        Permissions.BRAIN_WRITE,
        Permissions.MEMORY_READ,
        Permissions.MEMORY_WRITE,
        Permissions.TRACE_READ,
        Permissions.TRACE_WRITE,
    ),
    Permissions.GRAPH_DISPATCHER: (
        Permissions.GRAPH_RAG,
        Permissions.GRAPH_COMMERCE,
        Permissions.GRAPH_NEWS,
        Permissions.GRAPH_MEDICAL,
    ),
    Permissions.MEMORY_WRITE: (Permissions.MEMORY_READ,),
    Permissions.BRAIN_WRITE: (Permissions.BRAIN_READ,),
    Permissions.ADMIN_TRACE: (Permissions.TRACE_READ,),
    Permissions.ZERO_ALL: (
        Permissions.ZERO_ANONYMIZE,
        Permissions.ZERO_DEANONYMIZE,
        Permissions.ZERO_CHECK_PII,
        Permissions.ZERO_AUDIT,
    ),
    Permissions.ZERO_ANONYMIZE: (
        Permissions.ZERO_DEANONYMIZE,
        Permissions.ZERO_CHECK_PII,
    ),
}


def expand_permissions(permissions: tuple[str, ...] | list[str]) -> tuple[str, ...]:
    """Expand permissions by resolving inheritance.

    If a token has ``admin:all``, this will expand it to include
    ``admin:read``, ``admin:write``, ``brain:read``, etc.

    Args:
        permissions: Raw permission strings from token or profile.

    Returns:
        Deduplicated, sorted tuple with all implied permissions.

    Example::

        >>> expand_permissions(("admin:all",))
        ('admin:all', 'admin:read', 'admin:trace', 'admin:write',
         'brain:read', 'brain:write', 'memory:read', 'memory:write',
         'trace:read', 'trace:write')
    """
    expanded: set[str] = set(permissions)
    queue = list(permissions)

    while queue:
        perm = queue.pop()
        children = PERMISSION_INHERITANCE.get(perm, ())
        for child in children:
            if child not in expanded:
                expanded.add(child)
                queue.append(child)

    return tuple(sorted(expanded))


# ── Namespace → Permission Profiles ─────────────────────

NAMESPACE_PROFILES: dict[str, tuple[str, ...]] = {
    UserNamespace.FREE: (
        Permissions.GRAPH_RAG,
        Permissions.BRAIN_READ,
    ),
    UserNamespace.DEFAULT: (
        Permissions.GRAPH_RAG,
        Permissions.BRAIN_READ,
        Permissions.MEMORY_READ,
        Permissions.TRACE_WRITE,
    ),
    UserNamespace.PRO: (
        Permissions.GRAPH_RAG,
        Permissions.BRAIN_READ,
        Permissions.MEMORY_READ,
        Permissions.MEMORY_WRITE,
        Permissions.TRACE_WRITE,
        Permissions.TOOL_WEB_SEARCH,
        Permissions.TOOL_MEMORY,
        Permissions.ZERO_ANONYMIZE,
    ),
    UserNamespace.ADMIN: (Permissions.ADMIN_ALL,),
    UserNamespace.SYSTEM: (
        Permissions.BRAIN_READ,
        Permissions.BRAIN_WRITE,
        Permissions.MEMORY_WRITE,
        Permissions.TRACE_WRITE,
        Permissions.WORKER_SCHEDULE,
        Permissions.ZERO_ANONYMIZE,
        Permissions.ZERO_AUDIT,
    ),
}


# ── Project Profiles ────────────────────────────────────

PROJECT_PROFILES: dict[str, tuple[str, ...]] = {
    "rag_readonly": (
        Permissions.GRAPH_RAG,
        Permissions.BRAIN_READ,
        Permissions.MEMORY_READ,
    ),
    "rag_full": (
        Permissions.GRAPH_RAG,
        Permissions.BRAIN_READ,
        Permissions.MEMORY_READ,
        Permissions.MEMORY_WRITE,
        Permissions.TRACE_WRITE,
    ),
    "commerce": (
        Permissions.GRAPH_COMMERCE,
        Permissions.BRAIN_READ,
        Permissions.BRAIN_WRITE,
    ),
    "medical": (
        Permissions.GRAPH_MEDICAL,
        Permissions.BRAIN_READ,
        Permissions.MEMORY_READ,
        Permissions.MEMORY_WRITE,
        Permissions.TRACE_WRITE,
        Permissions.ZERO_ANONYMIZE,
        Permissions.ZERO_AUDIT,
    ),
    "admin": (Permissions.ADMIN_ALL,),
}


# ── Wildcard & Name-based Permission Helpers ────────────


def has_tool_access(permissions: tuple[str, ...] | list[str], tool_name: str) -> bool:
    """Check if a permission set grants access to a specific tool.

    Checks in order:
    1. ``tool:*`` (wildcard — all tools)
    2. ``tool:{tool_name}`` (exact match)
    3. ``admin:all`` (superadmin)

    Args:
        permissions: Permission strings from a ContextToken.
        tool_name: Exact tool name (e.g. ``"brain_search"``, ``"shield_scan"``).

    Returns:
        True if access is granted.

    Example::

        token = builder.mint_root(permissions=[
            Permissions.tool("brain_search"),
            Permissions.tool("shield_scan"),
        ])
        has_tool_access(token.permissions, "brain_search")  # True
        has_tool_access(token.permissions, "sql_execute")   # False

        # Wildcard grants access to everything
        admin_token = builder.mint_root(permissions=[Permissions.TOOL_ALL])
        has_tool_access(admin_token.permissions, "anything")  # True
    """
    perm_set = set(permissions)
    return Permissions.TOOL_ALL in perm_set or Permissions.ADMIN_ALL in perm_set or f"tool:{tool_name}" in perm_set


def has_graph_access(permissions: tuple[str, ...] | list[str], graph_name: str) -> bool:
    """Check if a permission set grants access to a specific graph.

    Checks in order:
    1. ``graph:*`` (wildcard — all graphs)
    2. ``graph:{graph_name}`` (exact match)
    3. ``graph:dispatcher`` (implies all graphs via inheritance)
    4. ``admin:all`` (superadmin)

    Args:
        permissions: Permission strings from a ContextToken.
        graph_name: Graph key as registered in graph_registry
                    (e.g. ``"rag_retrieval"``, ``"commerce_search"``).

    Returns:
        True if access is granted.

    Example::

        token = builder.mint_root(permissions=[
            Permissions.graph("rag_retrieval"),
        ])
        has_graph_access(token.permissions, "rag_retrieval")    # True
        has_graph_access(token.permissions, "commerce_search")  # False
    """
    perm_set = set(permissions)
    return (
        Permissions.GRAPH_ALL in perm_set
        or Permissions.ADMIN_ALL in perm_set
        or Permissions.GRAPH_DISPATCHER in perm_set
        or f"graph:{graph_name}" in perm_set
    )


def extract_tool_names(permissions: tuple[str, ...] | list[str]) -> frozenset[str]:
    """Extract concrete tool names from a permission set.

    Useful for building the ``allowed_tools`` whitelist in
    ``security_guard_node()``.

    Returns ``None``-equivalent (empty frozenset with ``*``) if wildcard
    is present — caller should interpret as "all tools allowed".

    Args:
        permissions: Permission strings from a ContextToken.

    Returns:
        Frozenset of tool names (e.g. ``frozenset({"brain_search", "shield_scan"})``).
        Contains ``"*"`` if wildcard is granted.

    Example::

        perms = ("tool:brain_search", "tool:shield_scan", "brain:read")
        extract_tool_names(perms)  # frozenset({"brain_search", "shield_scan"})

        perms = ("tool:*", "brain:read")
        extract_tool_names(perms)  # frozenset({"*"})
    """
    if Permissions.TOOL_ALL in permissions or Permissions.ADMIN_ALL in permissions:
        return frozenset({"*"})

    return frozenset(
        perm.split(":", 1)[1] for perm in permissions if perm.startswith("tool:") and perm != Permissions.TOOL_ALL
    )


# ── Scoped Tool Permission Checking ────────────────────


def has_tool_scope_access(
    permissions: tuple[str, ...] | list[str],
    tool_name: str,
    scope: str,
) -> bool:
    """Check if a permission set grants access to a tool at a specific scope.

    Checks (in order of priority):
    1. ``admin:all`` — superadmin, everything allowed
    2. ``tool:*`` — wildcard for all tools, all scopes
    3. ``tool:{name}`` — full access to this tool (all scopes)
    4. ``tool:{name}:{scope}`` — exact scope match
    5. Scope hierarchy: ``tool:{name}:admin`` implies write and read;
       ``tool:{name}:write`` implies read.

    Args:
        permissions: Permission strings from a ContextToken.
        tool_name: Tool name (e.g. ``"sql"``, ``"execute_cmd"``).
        scope: Required scope (use :class:`ToolScope` constants).

    Returns:
        True if the token authorizes the operation.

    Example::

        perms = (Permissions.tool("sql", "read"),)
        has_tool_scope_access(perms, "sql", ToolScope.READ)   # True
        has_tool_scope_access(perms, "sql", ToolScope.WRITE)  # False

        perms = (Permissions.tool("sql", "write"),)
        has_tool_scope_access(perms, "sql", ToolScope.READ)   # True (write ⊃ read)
        has_tool_scope_access(perms, "sql", ToolScope.ADMIN)  # False

        perms = (Permissions.tool("sql"),)  # full access
        has_tool_scope_access(perms, "sql", ToolScope.ADMIN)  # True
    """
    perm_set = set(permissions)

    # Superadmin & wildcards
    if Permissions.ADMIN_ALL in perm_set or Permissions.TOOL_ALL in perm_set:
        return True

    # Full tool access (unscoped)
    if f"tool:{tool_name}" in perm_set:
        return True

    # Exact scope match
    if f"tool:{tool_name}:{scope}" in perm_set:
        return True

    # Hierarchy: higher scope implies lower scopes
    hierarchy = ToolScope.HIERARCHY
    try:
        required_idx = hierarchy.index(scope)
    except ValueError:
        return False  # Unknown scope

    # Check if any granted scope is >= required scope
    for granted_scope in hierarchy[required_idx + 1 :]:
        if f"tool:{tool_name}:{granted_scope}" in perm_set:
            return True

    return False


def check_tool_scope(
    permissions: tuple[str, ...] | list[str],
    tool_name: str,
    scope: str,
    policy: ToolPolicy | None = None,
) -> str:
    """Combined authorization + policy check for a tool operation.

    This is the main enforcement function. It answers both:
    - **CAN** the agent do this? (permission check)
    - **SHOULD** the agent do this? (risk classification / HITL)

    Returns a :class:`ToolRisk` value:
    - ``ToolRisk.SAFE`` → auto-execute
    - ``ToolRisk.CONFIRM`` → hold and request human approval
    - ``ToolRisk.DENY`` → block entirely

    Decision logic:
    1. If token lacks permission for this tool+scope → ``DENY``
    2. If policy says ``DENY`` for this scope → ``DENY``
    3. If policy says ``CONFIRM`` → ``CONFIRM``
    4. Otherwise → ``SAFE``

    Args:
        permissions: Permission strings from a ContextToken.
        tool_name: Tool name (e.g. ``"sql"``).
        scope: Operation scope (e.g. ``ToolScope.READ``).
        policy: Optional ToolPolicy. If None, uses default (read=safe, write=confirm, admin=deny).

    Returns:
        ToolRisk string (``"safe"``, ``"confirm"``, or ``"deny"``).

    Example::

        # Token allows read, policy is default
        check_tool_scope(perms, "sql", ToolScope.READ)   # "safe"
        check_tool_scope(perms, "sql", ToolScope.WRITE)  # "deny" (no permission)

        # Token allows write, policy requires confirmation
        perms = (Permissions.tool("sql", "write"),)
        check_tool_scope(perms, "sql", ToolScope.READ)   # "safe"
        check_tool_scope(perms, "sql", ToolScope.WRITE)  # "confirm"
        check_tool_scope(perms, "sql", ToolScope.ADMIN)  # "deny" (no permission)
    """
    # Step 1: Authorization check (CAN)
    if not has_tool_scope_access(permissions, tool_name, scope):
        return ToolRisk.DENY

    # Step 2: Policy check (SHOULD)
    effective_policy = policy or ToolPolicy(tool_name=tool_name)
    return effective_policy.risk_for_scope(scope)


# ── Default Tool Policies ──────────────────────────────
# Kept in contextcore as sensible defaults. Services can override.

DEFAULT_TOOL_POLICIES: dict[str, ToolPolicy] = {
    "sql": ToolPolicy(
        tool_name="sql",
        scope_risk={
            ToolScope.READ: ToolRisk.SAFE,  # SELECT → auto-execute
            ToolScope.WRITE: ToolRisk.CONFIRM,  # INSERT/UPDATE → HITL
            ToolScope.ADMIN: ToolRisk.DENY,  # DELETE/DROP → blocked
        },
    ),
    "execute_cmd": ToolPolicy(
        tool_name="execute_cmd",
        scope_risk={
            ToolScope.READ: ToolRisk.SAFE,  # ls, cat, grep → auto
            ToolScope.WRITE: ToolRisk.CONFIRM,  # sed, mv → HITL
            ToolScope.ADMIN: ToolRisk.DENY,  # rm, chmod → blocked
        },
        denied_patterns=(r"rm\s+-rf", r":\(\)\{"),
    ),
    "file": ToolPolicy(
        tool_name="file",
        scope_risk={
            ToolScope.READ: ToolRisk.SAFE,  # read file → auto
            ToolScope.WRITE: ToolRisk.CONFIRM,  # write file → HITL
            ToolScope.ADMIN: ToolRisk.DENY,  # delete file → blocked
        },
    ),
}


__all__ = [
    "Permissions",
    "UserNamespace",
    "ToolScope",
    "ToolRisk",
    "ToolPolicy",
    "PERMISSION_INHERITANCE",
    "NAMESPACE_PROFILES",
    "PROJECT_PROFILES",
    "DEFAULT_TOOL_POLICIES",
    "expand_permissions",
    "has_tool_access",
    "has_graph_access",
    "extract_tool_names",
    "has_tool_scope_access",
    "check_tool_scope",
]
