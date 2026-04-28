# Implementation Plan: High MCP Security Hardening (vuln-0002)

This plan addresses `vuln-0002` (Unauthenticated MCP Admin Interface in ContextView) ensuring that the FastMCP server is not exposed over HTTP by default, requires an authorization bearer token if enabled, and runs as an independent process rather than tying to the Django lifecycle.

## Goal Description

ContextView runs a background FastMCP server (`mcp/server.py`) that exposes sensitive observability and administrative tools without requiring authentication over HTTP. Moreover, it runs via Django's `AppConfig.ready()`, binding its lifecycle and threads to the webserver un-necessarily.

We will detach MCP from Django auto-start, create a dedicated Django management command for it, and require a bearer token over HTTP.

## Proposed Changes

### Components

#### [MODIFY] `services/view/src/contextunity/view/apps.py`
- Remove the `start_mcp_background()` call entirely from `ContextviewConfig.ready()`. FastMCP will no longer start automatically with the Django app.

#### [NEW] `services/view/src/contextunity/view/management/commands/run_mcp.py`
- Create a standard Django management command `run_mcp`.
- Inside the `handle()` method, invoke `start_mcp_background()` synchronously or simply execute the MCP event loop directly, tying the process lifetime to this command.

#### [MODIFY] `services/view/src/contextunity/view/mcp/server.py`
- Modify `instructions` parameter of `FastMCP(...)` to clarify it is an authenticated interface.
- Add an explicit `tenant_id` parameter to `_get_brain_client(tenant_id: str)` to prevent unauthenticated bridging into `None`.
- Add Bearer Token Auth logic using `fastmcp.server.auth.auth.TokenVerifier`.
  ```python
  from fastmcp.server.auth.auth import AccessToken, TokenVerifier
  class SimpleBearerVerifier(TokenVerifier):
      def __init__(self, expected_token: str):
          super().__init__()
          self.expected_token = expected_token
      async def verify_token(self, token: str) -> AccessToken | None:
          import secrets
          if secrets.compare_digest(token, self.expected_token):
              return AccessToken()
          return None
  ```
- Before running the server, verify `CONTEXTVIEW_MCP_BEARER_TOKEN` is present in the environment. Configure `FastMCP(auth=SimpleBearerVerifier(token))` if the token is present.
- Remove `start_mcp_background()` or refactor it into `run_mcp()` that is called by the new management command.

## Verification Plan
1. Validate `uv run manage.py runserver` no longer exposes port 8301.
2. Validate `uv run manage.py run_mcp` starts the MCP server but requires the Bearer token for requests.
3. Validate `/mcp` endpoints fail with `401 Unauthorized` without the token.
