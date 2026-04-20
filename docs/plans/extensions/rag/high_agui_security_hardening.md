# Implementation Plan: AG-UI Object-Level Authorization Bypass (vuln-0003)

This plan addresses `vuln-0003` (Object-Level Authorization Bypass in `/agui` Allows Cross-User Session Message Injection), ensuring that the `agui_endpoint` strictly verifies session ownership or tightly scopes auto-created sessions to the authenticated caller.

## Goal Description

ContextView extension `rag` exposes a `POST /agui` endpoint that receives an arbitrary `threadId` parameter. The endpoint trusts this identifier, maps it directly to Rome's `session_id`, and subsequently persists agent stream chunks to the database via `session_store.save_message`. 

If a user guesses an active `threadId` belonging to another user, they can inject assistant responses into the victim's session because this specific write-path doesn't perform a `verify_session_ownership()` check.

## Proposed Changes

### Components

#### [MODIFY] `extensions/rag/src/contextunity/rag/api/main.py`

- In the `agui_endpoint` handler, right after extracting the `session_id` and pulling the context (`ctx = get_app_context()`), add code to lookup the session.
- Import `verify_session_ownership` from `contextunity.rag.core.auth` if not already imported within the closure.
- If the session already exists, call `verify_session_ownership(session_id, current_user, ctx=ctx)`. This will cleanly enforce object ownership and reject the request with `PERMISSION_001` if it's a cross-session spoof.
- If the session does *not* exist and is not `"default"`, call `ctx.session_store.update_session(session_id, {"user_id": current_user.user_id, "title": "New Chat"})` *before* the streaming task emits its first result. This safely claims the session early. It prevents the implicit fallback where `session_store.save_message` randomly auto-creates an unbound (headless) session with an empty `user_id`.

#### [Optional Notes]
These changes naturally protect the SQLite, Postgres, and any future session store by fixing it at the router level, which is consistent with the other HTTP routes.

## Verification Plan
1. Local sanity check running test clients (if possible locally) logging in as two distinct users.
2. Verify one user cannot submit `threadId` matching the other's session.
3. Validate that a randomly provided `threadId` in `/agui` successfully generates a valid mapped session under the active user's `user_id`.
