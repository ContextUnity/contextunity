---
id: P-310
title: Django MCP Security, Async Tool Dispatch, and ASGI/WSGI Lifespan Hardening
spec: contract
doc_type: contract
status: completed
services:
- django
release: '0.6'
depends_on: []
guidance:
  hitl: pro
owners:
- packages/django/README.md
- packages/django/AGENTS.md
- packages/django/src/contextunity/django/tools/auth.py
- packages/django/src/contextunity/django/tools/cli.py
- packages/django/src/contextunity/django/tools/mcp_server.py
- packages/django/src/contextunity/django/tools/dispatcher.py
- packages/django/src/contextunity/django/management/commands/cu_tools.py
- packages/django/src/contextunity/django/asgi.py
- packages/django/src/contextunity/django/wsgi.py
- packages/django/src/contextunity/django/client.py
- packages/django/tests/test_tools_mcp_server.py
- packages/django/tests/test_lifecycle.py
- packages/django/tests/test_mcp_security_and_contracts.py
- packages/django/tests/test_dispatcher_async_and_lifespan.py
invariants:
- 'INV-DJANGO-MCP-EXPLICIT-AUTH: Django MCP HTTP endpoints require Content-Type: application/json on POST, reject unauthenticated non-loopback requests, never accept raw CU_PROJECT_SECRET as a static HTTP bearer (ADR-0017), and never authenticate state-changing MCP calls via ambient session cookies without CSRF/Origin/Host validation.'
- 'INV-DJANGO-ASYNC-SAFE-DISPATCH: Synchronous Django tool handlers and ASGI/WSGI lifespan hooks never block the ASGI event loop or execute synchronous Django ORM operations directly on the loop.'
- 'INV-DJANGO-HONEST-LIFESPAN-AND-OUTCOMES: ASGI/WSGI shutdown surfaces runtime teardown failure instead of acknowledging completion, lifespan forwards events to wrapped ASGI apps, and cu_tools CLI and MCP share one strict typed boolean outcome and JSON-RPC 2.0 request-id contract.'
acceptance_criteria:
- 'AC-1: GIVEN a Django MCP HTTP POST carrying only an ambient sessionid cookie, missing/non-JSON Content-Type, a cross-origin Origin/Host header, raw CU_PROJECT_SECRET, or an unauthenticated non-loopback request WHEN handled by the MCP server THEN the request is rejected fail-closed with 401/403/415 and zero tool execution; packages/django/README.md documents the updated auth posture and unauthenticated GET /health accurately; test_tools_mcp_server.py is updated with zero type: ignore suppressions (AUD-001 DEF-019; AUD-002 U2-006, U2-007; 0 hits on AUDIT-SEC-NO-RAW-PROJECT-SECRET-ENV).'
- 'AC-2: GIVEN a synchronous Django tool callable (including one touching Django ORM) invoked through ToolDispatcher.invoke_async, ToolDispatcher.invoke_sync, or MCP handle_message_async WHEN executed THEN synchronous handlers run via thread-sensitive sync_to_async without raising SynchronousOnlyOperation and without blocking the ASGI event loop (AUD-002 U2-030).'
- 'AC-3: GIVEN a tool returning a missing ok key, ok=''false'' string, or a JSON-RPC 2.0 request with a non-scalar/boolean id WHEN dispatched via cu_tools or MCP THEN both transports agree on one strict typed outcome boolean and MCP rejects invalid JSON-RPC request ids with Invalid Request and null id (AUD-002 U2-075, U2-092; 0 hits on AUDIT-DJANGO-NO-UNTYPED-ENVELOPE-OK-BOOL).'
- 'AC-4: GIVEN ASGI/WSGI lifespan startup, shutdown, oversized HTTP/stdio/CLI request payloads, or callback errors WHEN processed THEN close_contextunity_runtimes()==False emits lifespan.shutdown.failed and surfaces WSGI teardown failure, lifespan events forward cleanly to the wrapped ASGI app, sync startup/client callbacks offload off the event loop with PreparedProject cached, callback errors map cleanly to JSON-RPC -32603, and oversized HTTP/stdio/CLI payloads fail closed (AUD-002 U2-043, U2-049; 0 hits on AUDIT-DJANGO-NO-DISCARDED-RUNTIME-SHUTDOWN).'
required_skills:
- acdd
- contract-planning
- test-suite-rules
- code-quality
closure:
  status: completed
  closed_at: 2027-01-02T12:14:10.229Z
  target_base: main
  target_base_commit: df43376712960b418eb5bbd438e146f443a62a02
  task_receipts:
    django-asgi-wsgi-lifespan-and-bounded-reads:
      run_id: P-310-20270101223051-3509991-1
      node_cursor: root:django-asgi-wsgi-lifespan-and-bounded-reads.deliver
      gate_id: deliver
      worker_id: p310-deliver-t3
      claim_revision: 1
      contract_revision: 3
      candidate_tree: 95f7d76579e1695551c8c2750c99918273359d22
      committed_oid: 511a891bca4201d7e27bc3492a8aa0510481d9b9
      accepted_at: 2027-01-02T08:09:46.220Z
      rollup:
        verified_invariants:
          applicable:
          - INV-DJANGO-ASYNC-SAFE-DISPATCH
          - INV-DJANGO-HONEST-LIFESPAN-AND-OUTCOMES
          verified: []
        review_summary: Delivered django-asgi-wsgi-lifespan-and-bounded-reads with candidate tree unchanged.
    django-async-dispatcher-and-outcome-contract:
      run_id: P-310-20270101223051-3509991-1
      node_cursor: root:django-async-dispatcher-and-outcome-contract.deliver
      gate_id: deliver
      worker_id: p310-deliver-t2
      claim_revision: 1
      contract_revision: 1
      candidate_tree: e2cc0ee260f9d8d3b8a8247c9e1a0921ce6c9cd4
      committed_oid: 4506505914d956f5a40a87b65c759a4cf0d52d48
      accepted_at: 2027-01-02T03:10:13.822Z
      rollup:
        verified_invariants:
          applicable:
          - INV-DJANGO-ASYNC-SAFE-DISPATCH
          - INV-DJANGO-HONEST-LIFESPAN-AND-OUTCOMES
          verified: []
    django-mcp-auth-and-jsonrpc-hardening:
      run_id: P-310-20270101223051-3509991-1
      node_cursor: root:django-mcp-auth-and-jsonrpc-hardening.deliver
      gate_id: deliver
      worker_id: p310-deliver-t1
      claim_revision: 1
      contract_revision: 1
      candidate_tree: 6d0ce91992dbc2efde25d874664d56016bef76f2
      committed_oid: eec938010a329793b0c08654ef44863bdbb74246
      accepted_at: 2027-01-02T00:56:33.633Z
      rollup:
        verified_invariants:
          applicable:
          - INV-DJANGO-MCP-EXPLICIT-AUTH
          - INV-DJANGO-HONEST-LIFESPAN-AND-OUTCOMES
          verified: []
  rollup:
    verified_invariants:
      applicable:
      - INV-DJANGO-MCP-EXPLICIT-AUTH
      - INV-DJANGO-HONEST-LIFESPAN-AND-OUTCOMES
      - INV-DJANGO-ASYNC-SAFE-DISPATCH
      verified: []
    decisions:
    - |-
      P-310 Architectural Decisions:
      1. MCP Auth & JSON-RPC (Task 1 — DEF-019, U2-006, U2-007, U2-092): Remove all CU_PROJECT_SECRET reads from django/tools/auth.py (0 hits AUDIT-SEC-NO-RAW-PROJECT-SECRET-ENV; ADR-0017). Introduce dedicated CU_DJANGO_MCP_BEARER (Django setting -> get_env, constant-time compare, rejecting settings.SECRET_KEY); retain McpJsonRpcServer(auth_verifier=...) for custom signed ContextToken hosts without cross-family fallback. Centralize HTTP/ASGI POST guards in tools/auth.py shared by _Handler.do_POST and as_asgi_app: Host allowlist (ALLOWED_HOSTS or loopback default -> 403), strict Content-Type: application/json (-> 415), Origin/Sec-Fetch-Site validation (-> 403), mandatory Django CSRF cookie+header verification for cookie-session auth with no failed-Authorization fallback to cookies (-> 403 on missing/bad CSRF, 401 on invalid auth/session), and loopback-only --no-auth/require_auth=False at both bind (cu_tools/make_http_server) and request client-IP level via contextunity.core.operator_credentials.is_loopback_host. Validate JSON-RPC 2.0 id before dispatch (absent=notification; str|int(not bool)|finite float|None valid; bool/dict/list -> -32600 with id:null). Route mcp_server.py JSON decode through contextunity.core.parsing.json_loads. Update packages/django/README.md (clarify unauthenticated GET /health + new auth posture) and remove # type: ignore in test_tools_mcp_server.py.
      2. Async-Safe Dispatcher & Typed Outcome (Task 2 — U2-030, U2-075): FederatedToolkit.discover_tools wraps every method in an async def wrapper that runs sync bodies inside the running event loop; ToolDispatcher must inspect unwrapped entry.definition.implementation, execute sync tools via sync_to_async(..., thread_sensitive=True) in invoke_async (and directly in invoke_sync) with instance.ctx bound (supporting stateful toolkits), and await async tools natively. Introduce hardened Pydantic ToolOutcome(ok: StrictBool, payload: dict[str, object], frozen=True, extra='forbid') in tools/dispatcher.py with invoke_outcome_async/invoke_outcome_sync shared by cu_tools and McpJsonRpcServer (0 hits AUDIT-DJANGO-NO-UNTYPED-ENVELOPE-OK-BOOL). Preserve dict return on invoke_async/invoke_sync and TypeError on non-dict returns for out-of-scope test_tools_registry_dispatcher.py; reject missing/non-bool ok fail-closed as ValueError (CommandError in cu_tools, JSON-RPC -32603 in MCP, never -32602).
      3. ASGI/WSGI Lifespan, Caching, Bounded Reads & Callbacks (Task 3 — U2-043, U2-049): Cache PreparedProject in client.py keyed by (CU_MANIFEST_PATH, BASE_DIR, router_url) with explicit invalidation on shutdown and never caching errors. Offload ASGI lifespan startup via asyncio.to_thread (clearing perf.no_io_in_loop), forward lifespan events to wrapped ASGI apps per ASGI Lifespan 2.0 (treating pre-receive() exception/return such as Django ASGIHandler ValueError or test_django_sdk_client_inproc AssertionError as lifespan-unsupported while failing closed on post-receive() crashes), and propagate close_contextunity_runtimes()==False to ASGI lifespan.shutdown.failed and WSGI RuntimeError (updating test_lifecycle.py; 0 hits AUDIT-DJANGO-NO-DISCARDED-RUNTIME-SHUTDOWN). Enforce configurable max_body_bytes/max_bytes across ASGI (413), HTTP (413/400), stdio (-32600), and cli.load_json_arguments (ValueError/CommandError). Run MCP sync resource/prompt callbacks via thread-sensitive sync_to_async and map unexpected callback/dispatch exceptions to redacted JSON-RPC -32603.
      4. Audit Adoption & Co-Evolution: All 8 active P-310 findings (DEF-019, U2-006, U2-007, U2-030, U2-043, U2-049, U2-075, U2-092) mapped 1:1 to Tasks 1-3. Cross-repo planned findings U2-071, U2-082 (keeping cli.py JSONDecodeError for out-of-scope test_tools_cli.py while clearing mcp_server.py json_loads), and U2-084 (keeping client.py PermissionError for out-of-scope test_client.py) retained in backlog. Update packages/django/AGENTS.md invariant #3 during reconcile gate.
    - |-
      P-310 Task 1 Rearchitect Recovery Decisions (resolving #349 architectural_drift; stay within max_net_loc <= 420 with zero BUDGET_OVERRIDE and zero packages/core edits):

      1. Authoritative custom auth_verifier (Finding 1, mcp_server.py): Select the default verifier strictly by `self._auth_verifier is None` (never truthiness `or`) so explicitly configured falsey callable verifiers stay authoritative with zero fallback to built-in bearer/session auth. Prove falsey-callable parity on both HTTP and ASGI transports.

      2. Single Host authority without proxy-header bypass (Finding 2, auth.py): Neither P-310 nor AUD-002 U2-006 admits a trusted-proxy X-Forwarded-Host override on standalone MCP HTTP/ASGI endpoints. Validate the actual HTTP `Host` header consistently in both ALLOWED_HOSTS modes inside `_McpPostRequest.get_host()` using Django's canonical `split_domain_port` + `validate_host(domain, ALLOWED_HOSTS)` (when ALLOWED_HOSTS is non-empty) or `is_loopback_host(domain)` (when empty), rejecting missing/malformed/disallowed `Host` fail-closed (403) even when `USE_X_FORWARDED_HOST=True` and a spoofed `X-Forwarded-Host` matches `ALLOWED_HOSTS`. Because `CsrfViewMiddleware` calls `request.get_host()`, Origin/Referer checks inherit the exact same Host authority.

      3. Single framework-owned Origin + HTTPS Referer + CSRF owner & README accuracy (Finding 3, auth.py & README.md): Delete the duplicated `is_origin_trusted` matching logic (and `urlsplit`/`is_same_domain` imports) in `auth.py` (~-10 LOC). Keep `Sec-Fetch-Site` validation in `check_mcp_post` before Origin, and delegate Origin verification (when `Origin` is present), HTTPS `Referer` enforcement (on cookie-session auth when `Origin` is absent), and CSRF token validation solely to Django's `CsrfViewMiddleware.process_view`: capture the rejection reason in `_McpCsrfMiddleware._reject` and discriminate bad Origin via Django's public `REASON_BAD_ORIGIN % origin` using an in-memory empty `SessionBase()` (zero DB I/O even under `CSRF_USE_SESSIONS=True`) during the pre-Content-Type Origin guard, preserving guard order `CLIENT (403) -> HOST (403) -> ORIGIN/Sec-Fetch-Site (403) -> CONTENT_TYPE (415) -> CSRF (403) / UNAUTHORIZED (401)` and avoiding double token work when `csrf_processing_done` is set. Update `packages/django/README.md` to (a) distinguish credential-only `tools.auth` helpers from the MCP HTTP/ASGI transport's Host/Origin/Content-Type/CSRF guards, (b) note actual-Host validation (ignoring `X-Forwarded-Host`), and (c) document that HTTPS cookie-session POSTs without an `Origin` header require a matching HTTPS `Referer` header per Django `CsrfViewMiddleware` (whereas Bearer POSTs do not).

      4. Reconciled canonical JSON decode boundary — superseding the blueprint's wire non-finite distinction (Finding 4, mcp_server.py): Per P-310's strict Django-only scope (no `packages/core/**` edits; concurrent Wave-0 P-311 owns core) and `AUDIT-PARSING-JSON-LOADS-SINGLE-OWNER`, decode wire bytes strictly through `contextunity.core.parsing.json_loads` followed by canonical L2 narrowing `contextunity.core.types.is_json_value` + `is_object_dict` — deleting the wasted full-body `json.dumps(..., allow_nan=False)` re-serialization and adding zero MCP-local shadow JSON parsers. Reconciled contract (fully satisfying P-310 AC-1/AC-3 and AUD-002 U2-092): on the wire (`_decode_jsonrpc_body` across HTTP, ASGI, and stdio), malformed JSON, invalid UTF-8, and any non-finite float value (`NaN`, `Infinity`, `-Infinity`, or IEEE-754 overflow literals such as `1e999`) fail closed at the L1->L2 boundary with JSON-RPC `-32700` (`id: null`, HTTP 400); valid non-object JSON fails closed with `-32600` (`id: null`, HTTP 400); on decoded dicts (`handle_message` / `handle_message_async`, covering wire `bool`/`dict`/`list` IDs and direct Python calls with `float('inf')`/`float('nan')`), `_validate_envelope` rejects invalid IDs before dispatch with JSON-RPC `-32600` and `id: null` (HTTP 200 on HTTP/ASGI).

      5. Mutation-killing proof & LOC budget (Finding 5, test_mcp_security_and_contracts.py): Fold compact parametrized rows into existing matrices (no new bloat; stay <= 420 net LOC) proving: (a) combined invalid `Origin` + non-JSON `Content-Type` -> 403 (and valid `Origin` + non-JSON -> 415) on both HTTP and ASGI, killing the Origin/Content-Type swap mutation; (b) falsey callable `auth_verifier` on both HTTP and ASGI; (c) `USE_X_FORWARDED_HOST=True` spoofed `X-Forwarded-Host` with disallowed/malformed `Host` -> 403 on both transports; (d) HTTPS cookie-session POST without Origin/Referer -> 403, with Origin or HTTPS Referer -> 200, HTTPS Bearer without Origin/Referer -> 200, and `CSRF_USE_SESSIONS=True` with valid/invalid Origin; (e) wire `1e999` -> `-32700` (HTTP 400 / ASGI 400 / stdio) alongside `NaN`/`Infinity` and direct/wire invalid IDs -> `-32600` (`id: null`).
    - '{"approved_max_net_loc":500,"reason":"Coordinator decision: candidate is 419/420 after trimming and de-duplication; findings #368 need guard fixes plus matrix rows (form-media precedence, HTTPS Referer port, stdio decode error, non-object JSON). Cap only, not a target."}'
    - |-
      P-310 Task 1 Rearchitect Recovery Decisions (Round 2, resolving #368 architectural_drift; preserves #359 settled contracts and stays well under #369 cap approved_max_net_loc=500 with zero scope expansion):

      Root Causes Behind Repeated Drift (#349 -> #368):
      - (A) Leaky synthetic ASGIRequest + entangled two-phase CsrfViewMiddleware.process_view() in tools/auth.py: calling full process_view() pre-415 (discriminating Origin via REASON_BAD_ORIGIN string match + dummy SessionBase) caused valid Origins to fall into _check_token -> request.POST -> HttpRequest._load_post_and_files() (raising uncaught MultiPartParserError/BadRequest on form media before 415), while omitting server metadata left SERVER_PORT="0" (breaking Django HTTPS Referer cookie-domain matching).
      - (B) Artificial bytes-only narrowing on _decode_jsonrpc_body in tools/mcp_server.py forced serve_stdio to call stripped.encode("utf-8") outside core.parsing.json_loads (which natively accepts bytes | str), letting UnicodeEncodeError escape on surrogateescaped stdin lines.
      - (C) Missing orthogonal branch rows in the transport matrices left mutations surviving (-32600 vs -32700 on valid non-object JSON; plus potential csrf_processing_done or server-port drop mutations).

      Required Seam Corrections for build:
      1. Decoupled Django-owned Origin vs CSRF phases & header-only request adapter (tools/auth.py):
         - Keep Django CsrfViewMiddleware as single owner of Origin, HTTPS Referer, and CSRF token policy, but isolate Phase 1 (pre-415 Origin check) from POST form parsing, cookie/session reads, token checks, and csrf_processing_done mutation via a narrow Origin-only CsrfViewMiddleware subclass whose _check_token short-circuits via a private internal sentinel exception (permitted by AUDIT-CONTRACTS-NO-STDLIB-EXCEPTION-SUBCLASS) so process_view stops immediately once Django _origin_verified succeeds without running _check_token or _accept. Delete SessionBase dummy, REASON_BAD_ORIGIN string-comparison, and mutable reason state.
         - Make _McpPostRequest(ASGIRequest) strictly header-only by overriding _load_post_and_files to populate empty QueryDict/MultiValueDict so request.POST/FILES can never parse form bodies or read Content-Length in any phase.

      2. Effective server-port preservation with actual-Host authority (tools/auth.py + tools/mcp_server.py):
         - Pass real transport server metadata (tuple[str, int | None] | None) into check_mcp_post and _McpPostRequest: _Handler.do_POST passes (host, httpd.server_port) (IPv4/IPv6 safe) and as_asgi_app passes scope.get("server") (normalizing empty scheme to "http"). Populate ASGI scope["server"] when port is a positive int.
         - Keep actual-Host validation in _McpPostRequest.get_host() (ignoring X-Forwarded-Host), and implement _McpPostRequest.get_port() with Django-faithful effective-port precedence: (a) USE_X_FORWARDED_PORT + X-Forwarded-Port via super().get_port(), (b) positive transport server port when transport scheme matches self.scheme (direct TLS/HTTP), (c) validated Host header port via split_domain_port, else (d) scheme default ("443" when is_secure() else "80"). This preserves direct-TLS non-default ports (e.g. ASGI https on 8443), handles proxied HTTPS behind SECURE_PROXY_SSL_HEADER without leaking ephemeral/backend listener ports when Host omits port, and restores Django HTTPS Referer matching under both CSRF_COOKIE_DOMAIN and SESSION_COOKIE_DOMAIN.

      3. Single bytes | str JSON decode seam across HTTP, ASGI, and stdio (tools/mcp_server.py):
         - Widen _decode_jsonrpc_body to accept bytes | str directly (matching contextunity.core.parsing.json_loads) and pass stripped directly from serve_stdio (removing .encode("utf-8")). Surrogateescaped stdin lines fail inside json_loads as ValidationError -> JSON-RPC -32700 with id:null while keeping the stdio loop alive for subsequent messages.

      4. Branch-level mutation-killing matrix rows (test_mcp_security_and_contracts.py + test_tools_mcp_server.py; stay well under #369 500 net-LOC cap, no standalone bug-fix test files):
         - Form-media & Origin/CSRF isolation (paired HTTP+ASGI): valid Origin + csrftoken cookie + multipart/form-data (no boundary) and application/x-www-form-urlencoded; charset=latin-1 -> 415 with zero dispatch; invalid Origin + multipart/form-data + csrftoken cookie -> 403 before 415; valid Origin + application/json + wrong X-CSRFToken -> 403 (kills csrf_processing_done leakage).
         - HTTPS Referer + cookie domain + port (paired HTTP+ASGI + direct ASGI): CSRF_COOKIE_DOMAIN=".example.com" (and SESSION_COOKIE_DOMAIN under CSRF_USE_SESSIONS=True) with matching default-port Referer -> 200, explicit :8443 Host+Referer -> 200, mismatched port / foreign domain Referer -> 403; plus direct ASGI scheme="https" with server=("127.0.0.1", 8443) and Host without port -> matching :8443 Referer 200 and default-port Referer 403 (kills dropping scope["server"] or hardcoding "443").
         - Non-object JSON (paired HTTP+ASGI): add valid non-object JSON ("[]") to test_jsonrpc_request_id_matrix expecting HTTP 400 / -32600 / id:null (kills -32600 -> -32700 mutation).
         - Stdio decode recovery: add surrogateescaped line ("\udcff") followed by a valid ping request (id: 6) in test_stdio_lifecycle_and_tool_call_envelopes, asserting -32700 with id:null followed by the valid ping response.
         - Verify via self-mutation (copy-aside + SHA-256 restore) on all four seams before submitting build; keep zero Any/cast()/type: ignore and zero errors on ruff, basedpyright --warnings, and acdd lint --categories arch,docs.
    - '{"approved_max_net_loc":540,"reason":"Coordinator decision: candidate at 500/500; #390 needs a singleton-header guard, matrix rows and a README correction. Supersedes #369. Cap only; drop redundant code (the unreachable _load_post_and_files override noted in #386) where decisions allow."}'
    - |-
      P-310 Task 1 Rearchitect Recovery Decisions (Round 3, settling #390 architectural_drift and the entire singleton-header cardinality class; preserves #359/#379 contracts and stays comfortably under Coordinator #391 cap approved_max_net_loc=540 with zero scope expansion and zero mcp_server.py/cu_tools.py edits):

      Root Cause Behind #390 (Whole Class):
      - Django ASGIRequest.__init__ collapses every repeated header field into a comma-joined META string, destroying the 3-state singleton header model (absent / singular / repeated-ambiguous). That lossy state model causes silent comma-join bypasses across BOTH ThreadingHTTPServer (_Handler.do_POST) and ASGI (as_asgi_app) — not only for Content-Type (cited in #390), but for five security-critical singleton guard headers:
        (1) Content-Type: `application/json; charset=utf-8` + `text/plain` (or `multipart/form-data`) passes bare `.partition(";")[0]` as `application/json` instead of 415.
        (2) Origin: under wildcard `CSRF_TRUSTED_ORIGINS` (e.g. `https://*.ok.example`), `https://evil.example` + `@a.ok.example` or `https://a.ok.example/x` + `https://evil.example` passes Django `CsrfViewMiddleware._origin_verified` instead of 403.
        (3) Referer: on HTTPS cookie-session POSTs without Origin, `https://127.0.0.1/app` + `https://evil.example/` comma-joins with `urlsplit().netloc == "127.0.0.1"` and passes Django `_check_referer` instead of 403.
        (4) Authorization: repeated `Authorization` fields comma-join and are passed to custom `auth_verifier` instead of failing closed with 401 and zero cookie fallback.
        (5) Configured `SECURE_PROXY_SSL_HEADER[0]` (e.g. `X-Forwarded-Proto`): `http` + `https` comma-joins so Django `HttpRequest.scheme` takes leftmost `"http"`, downgrading `is_secure()` to bypass HTTPS Referer enforcement and flip Origin scheme matching.
        The remaining four singleton guard headers (`Host`, `Sec-Fetch-Site`, configured `CSRF_HEADER_NAME`, and `X-Forwarded-Port` when `USE_X_FORWARDED_PORT=True`) must be governed by the same single-owner cardinality model rather than relying on incidental comma-join parse failures. (`Cookie` is intentionally NOT a singleton header per RFC 9113 §8.2.3 HTTP/2 / ASGI rules and has no bypass because both `sessionid` and CSRF secret/token must independently validate; HTTP/1.1 `Content-Length` framing stays with Task 3.)

      Required Seam Corrections for build:
      1. Single-owner header cardinality boundary & dead-override removal (packages/django/src/contextunity/django/tools/auth.py):
         - In `_McpPostRequest.__init__`, run ONE single pass over incoming `headers` (materializing iterables once, lowercasing latin-1 wire names, skipping underscore names to match `ASGIRequest.__init__`, and mapping to Django META keys via Django canonical `HttpHeaders.to_wsgi_name`) before calling `super().__init__` with the normalized header list, recording duplicated META keys in `self._duplicate_meta: frozenset[str]`.
         - Enforce singleton fail-closed rejection at each guard phase in strict order `CLIENT (403) -> HOST (403) -> ORIGIN (403) -> CONTENT_TYPE (415) -> CREDENTIALS (401) / CSRF (403)` without weakening defense-in-depth or reintroducing form/parameter parsing:
           * Phase 2 (HOST -> 403): reject duplicate `HTTP_HOST` in `_McpPostRequest.get_host()`.
           * Phase 3 (ORIGIN -> 403): reject duplicate `HTTP_SEC_FETCH_SITE`; when `HTTP_ORIGIN` is present, reject duplicate `HTTP_ORIGIN` or configured `SECURE_PROXY_SSL_HEADER[0]` before invoking `_McpOriginMiddleware` (preserving Origin 403 precedence over Content-Type 415).
           * Phase 4 (CONTENT_TYPE -> 415): in `_McpPostRequest._set_content_type_params`, treat duplicate `CONTENT_TYPE` as empty/invalid media type while preserving single valid parameterized `application/json` (including hostile MIME parameters without invoking Django param parsing).
           * Phase 5 (CREDENTIALS -> 401 / CSRF -> 403): when `Authorization` is present, reject duplicate `HTTP_AUTHORIZATION` as 401 immediately before invoking `auth_verifier` and with zero session-cookie fallback; in the cookie-session CSRF path (after confirming `session_key` is present), reject duplicate `settings.CSRF_HEADER_NAME` or configured `SECURE_PROXY_SSL_HEADER[0]` as 403 before calling `request.is_secure()` or `SessionStore`, and when `HTTP_ORIGIN` is absent and `request.is_secure()` is true, reject duplicate `HTTP_REFERER` (and duplicate `HTTP_X_FORWARDED_PORT` when `USE_X_FORWARDED_PORT` is enabled) as 403.
         - Delete the unreachable `_McpPostRequest._load_post_and_files` override (and now-unused `QueryDict`/`MultiValueDict` imports) per #386 and #391: Phase 3 isolates Origin from `_check_token` and Phase 4 enforces `application/json` before Phase 5, so Django `HttpRequest._load_post_and_files` always takes its non-form empty branch.
         - Update `McpHttpRejection.CSRF` detail message so it accurately covers both default cookie-backed and `CSRF_USE_SESSIONS=True` session-backed CSRF verification (and HTTPS Referer/CSRF header failures).

      2. Stdio parse-error ID proof (packages/django/tests/test_tools_mcp_server.py):
         - Strengthen line 223 in `test_stdio_lifecycle_and_tool_call_envelopes` to assert BOTH explicit `"id"` key equal to `None` (`r["id"] is None`, not `.get("id")`) AND error code `-32700` on all three malformed inputs (`{not-json`, `1e999`, `\udcff`) while retaining the `id: 6` ping recovery assertion. Confirm via self-mutation that replacing the stdio error response `id` with `0` at `mcp_server.py:289` is killed.

      3. README accuracy (packages/django/README.md):
         - Update the Credentials row (and surrounding paragraph) under `MCP Server & HTTP/ASGI Authentication` to document both default cookie-backed CSRF secrets and session-backed CSRF secrets under `CSRF_USE_SESSIONS=True` (with `X-CSRFToken` / configured `CSRF_HEADER_NAME`), state exact `Sec-Fetch-Site` allowance (`same-origin`/`same-site`/`none` or absent), and note briefly that repeated singleton guard headers fail closed at their guard phase.

      4. Paired-transport singleton-header matrix & self-mutation proof (packages/django/tests/test_mcp_security_and_contracts.py):
         - Widen `_post_http` and `_post_asgi` to accept header pair sequences (sending literal duplicate wire headers on both `HTTPConnection` -> `ThreadingHTTPServer` and ASGI `scope["headers"]`) and fold compact rows into `test_post_guard_matrix` (plus one duplicate-Authorization check in `test_falsey_custom_verifier_stays_authoritative`) proving both transports for:
           * Duplicate `Content-Type`: `application/json; charset=utf-8` + `text/plain` -> 415; valid Origin + `application/json; charset=utf-8` + `multipart/form-data` + staff cookies -> 415 (no form parse); invalid Origin + duplicate `Content-Type` -> 403 (Origin precedes 415).
           * Duplicate `Origin`: wildcard `CSRF_TRUSTED_ORIGINS` (`https://evil.example` + `@a.ok.example` -> 403; `https://a.ok.example/x` + `https://evil.example` + `text/plain` -> 403 before 415).
           * Duplicate `Referer`: HTTPS staff session without Origin (`https://127.0.0.1/app` + `https://evil.example/` -> 403).
           * Duplicate `SECURE_PROXY_SSL_HEADER` (`X-Forwarded-Proto: http` + `https`): Origin phase (`Origin: http://127.0.0.1` + bearer -> 403) and CSRF phase (no Origin/Referer + staff -> 403).
           * Duplicate `Authorization`: with staff cookies -> 401 (no cookie fallback), and with `_FalseyVerifier` -> 401 with zero verifier invocations.
           * Duplicate `Host` (under `ALLOWED_HOSTS=["*"]` -> 403), `Sec-Fetch-Site` (`same-origin` x2 -> 403), `X-CSRFToken` (x2 -> 403), and `X-Forwarded-Port` (`8443` + `443` under `USE_X_FORWARDED_PORT=True` -> 403).
         - Verify via self-mutation (copy-aside + SHA-256 restore) that disabling duplicate tracking or removing any of the five comma-join bypass guards (`CONTENT_TYPE`, `HTTP_ORIGIN`, `HTTP_REFERER`, `HTTP_AUTHORIZATION`, `SECURE_PROXY_SSL_HEADER` in Origin and CSRF) AND the `mcp_server.py:289` stdio error-ID mutation are all killed. Keep net LOC <= 540, zero `Any`/`cast()`/`type: ignore`, and clean ruff / basedpyright --warnings / acdd lint.
    - |-
      P-310 Task 1 Rearchitect Recovery Decisions (Round 4 — final full-guard audit settling #403 and all remaining ambiguities; preserves #359/#379/#395 settled contracts, keeps mcp_server.py and cu_tools.py unchanged, and consolidates within #391 cap approved_max_net_loc=540 with zero BUDGET_OVERRIDE):

      Full-Guard Audit Findings:
      1. Confirmed #403 (incomplete remediation of #390/#395 in tools/auth.py):
         - get_host() and Phase 3 Sec-Fetch-Site omitted explicit is_repeated("HTTP_HOST") and is_repeated("HTTP_SEC_FETCH_SITE") checks, and _McpPostRequest's docstring still justified relying on comma-join parse failure.
         - Both Origin and CSRF phases unpacked the entire 2-tuple *(django_settings.SECURE_PROXY_SSL_HEADER or ()) (passing the expected value string like "https" alongside the META header name) instead of index 0 only.
         - _check_credentials omitted django_settings.CSRF_HEADER_NAME from the pre-session singleton check AND evaluated request.is_secure() before rejecting ambiguous SECURE_PROXY_SSL_HEADER[0]. Under CSRF_USE_SESSIONS=True with a repeated configured CSRF header and an unavailable SessionStore, execution entered SessionStore.load() and returned 401 + store errors instead of 403 before session access.
         - packages/django/README.md overclaimed "A repeated header other than Cookie fails the check that reads it", overstating non-guard headers and implying repeated Cookie headers are accepted (Django ASGIRequest comma-joins Cookie and fails closed).
      2. Consistency seam caught in full audit:
         - Standalone is_mcp_request_authorized_sync and is_mcp_request_authorized (tools/auth.py:117-129) still fell back to session_key when an explicit auth_header was supplied and rejected, diverging from check_mcp_post and the frozen no-fallback negative boundary.
      3. Verified settled and MUST stay untouched:
         - tools/mcp_server.py and management/commands/cu_tools.py (unchanged from rev 4 per #395/#403).
         - _McpPostRequest.__new__ (required by django-stubs HttpRequest.__new__ -> _MutableHttpRequest under basedpyright --warnings).
         - Local SessionStore / get_user imports inside auth.py functions (required so test monkeypatches bind).
         - All 7 re-exported auth signatures, 0 hits on AUDIT-SEC-NO-RAW-PROJECT-SECRET-ENV, JsonRpcId / core.parsing.json_loads / stdio id:null recovery, Host/Origin/Content-Type precedence, and effective get_port precedence.

      Required Seam Corrections for Final Build (one cardinality cluster, target <= 538 net LOC / 540 cap):
      1. Single-owner cardinality & phase order (packages/django/src/contextunity/django/tools/auth.py):
         - Add one private helper _proxy_ssl_header() returning (setting[0],) when django_settings.SECURE_PROXY_SSL_HEADER is set, else () — never unpacking index 1 into is_repeated().
         - Enforce recorded cardinality explicitly at every singleton guard phase in strict order CLIENT (403) -> HOST (403) -> ORIGIN/Sec-Fetch-Site (403) -> CONTENT_TYPE (415) -> CREDENTIALS (401) / CSRF (403):
           * Phase 2 (HOST): reject self.is_repeated("HTTP_HOST") directly in _McpPostRequest.get_host() before host parsing.
           * Phase 3 (ORIGIN): reject request.is_repeated("HTTP_SEC_FETCH_SITE") directly alongside unsafe Sec-Fetch-Site values; when "Origin" in request.headers, reject request.is_repeated("HTTP_ORIGIN", *_proxy_ssl_header()) before _McpOriginMiddleware.
           * Phase 4 (CONTENT_TYPE): retain self.is_repeated("CONTENT_TYPE") in _McpPostRequest._set_content_type_params.
           * Phase 5 (CREDENTIALS / CSRF): retain request.is_repeated("HTTP_AUTHORIZATION") -> UNAUTHORIZED (401) before auth_verifier with zero cookie fallback. In the cookie-session branch (after extracting session_key), FIRST reject request.is_repeated(django_settings.CSRF_HEADER_NAME, *_proxy_ssl_header()) -> CSRF (403) BEFORE calling request.is_secure() and BEFORE instantiating/loading SessionStore; SECOND, only after that passes (proxy scheme unambiguous), when "Origin" not in request.headers and request.is_secure(), reject request.is_repeated("HTTP_REFERER", *(["HTTP_X_FORWARDED_PORT"] if django_settings.USE_X_FORWARDED_PORT else [])) -> CSRF (403) BEFORE SessionStore; THEN delegate Origin/Referer/CSRF secret+token validation authoritatively to _McpCsrfMiddleware.process_view.
         - Align is_mcp_request_authorized_sync and is_mcp_request_authorized so explicit auth_header is not None returns is_valid_bearer_token(auth_header) directly without falling back to session_key (0 net LOC).
         - Consolidate in-place to reclaim LOC: remove redundant local HttpRequest import in is_staff_session_authorized_sync (-1), condense obsolete 5-line _McpPostRequest docstring to 1 accurate line (-4), and replace the 7-line origin_verified flag dance with try _McpOriginMiddleware...; return McpHttpRejection.ORIGIN except _OriginVerified: pass (-2).

      2. README accuracy (packages/django/README.md):
         - Replace the overbroad "A repeated header other than Cookie..." sentence with the exact singleton guard header guarantee: repeated singleton guard headers (Host, Sec-Fetch-Site, Origin, Content-Type, Authorization, CSRF_HEADER_NAME, Referer, SECURE_PROXY_SSL_HEADER, or X-Forwarded-Port when enabled) fail closed at the guard phase that reads them.

      3. Paired-transport precedence proof & LOC consolidation (packages/django/tests/test_mcp_security_and_contracts.py + test_tools_mcp_server.py):
         - In test_mcp_security_and_contracts.py: track SessionStore.load invocations for "brokensession" in session_backend and assert zero store errors on every non-UNAUTHORIZED row in test_post_guard_matrix (and assert store errors fire on the brokensession UNAUTHORIZED row). Add paired HTTP+ASGI rows proving:
           (a) CSRF_USE_SESSIONS=True + custom CSRF_HEADER_NAME="HTTP_X_CUSTOM_CSRF" + cookie "sessionid=brokensession" + repeated x-custom-csrf -> 403 (CSRF), zero dispatch, zero store errors (kills both dropping CSRF_HEADER_NAME and hardcoding HTTP_X_CSRFTOKEN);
           (b) CSRF_USE_SESSIONS=True + SECURE_PROXY_SSL_HEADER + cookie "sessionid=brokensession" + x-csrftoken + repeated x-forwarded-proto (http/https) -> 403 (CSRF), zero dispatch, zero store errors (proves pre-scheme, pre-session rejection alongside the existing healthy-session downgrade row).
         - Consolidate redundant single-use test constants and multi-line dict/override_settings boilerplate in test_mcp_security_and_contracts.py WITHOUT dropping or weakening any existing matrix row or assertion, keeping total net LOC across all 6 admitted files <= 540 (target <= 538).
         - In test_tools_mcp_server.py: add 1 row ("Bearer wrong-secret", "staff-active", False) to test_auth_matrix_sync_and_async proving standalone helpers also never fall back from a supplied Authorization header to session cookies.

      4. Mandatory Verification Before Build Submit:
         - Keep mcp_server.py and cu_tools.py untouched; verify exact net LOC <= 540; zero Any/cast()/type: ignore; green pytest (packages/django/tests), ruff check, basedpyright --project pyrightconfig.json --warnings packages/django, acdd delta + acdd lint --categories arch,docs, and acdd verify using --db /tmp/acdd-wave0-p310-django-mcp-auth-and-jsonrpc-hardening.sqlite.
         - Verify via self-mutation (isolated copy / clean restore) that omitting django_settings.CSRF_HEADER_NAME, hardcoding HTTP_X_CSRFTOKEN, omitting proxy-header checks in Origin or CSRF, nesting CSRF proxy-header check under is_secure(), or omitting CONTENT_TYPE/HTTP_ORIGIN/HTTP_AUTHORIZATION/HTTP_REFERER/HTTP_X_FORWARDED_PORT repeat checks are all KILLED. (Note: HTTP_HOST and HTTP_SEC_FETCH_SITE is_repeated checks are explicit single-owner cardinality guards whose removal is an equivalent mutant against Django comma-join + split_domain_port / _SAFE_FETCH_SITES, retained deliberately per #395/#403.)
    - '{"approved_max_net_loc":400,"reason":"Coordinator decision: candidate at 320/320; #418 needs per-invocation ctx isolation, strict JSON output validation and overlap/legacy-API proofs. Fixture consolidation (R1-5) should offset part. Cap only, not a target."}'
    - |-
      P-310 Task 2 Rearchitect Recovery Decisions (resolving #418 architectural_drift R1-1..R1-5 and settling the whole class behind each finding; preserves #327 contracts and stays well within Coordinator #419 cap approved_max_net_loc=400 with zero BUDGET_OVERRIDE and zero packages/core edits):

      Root Causes Settled Across Whole Classes:
      - (R1-1, non_atomic_mutation): Binding `setattr(instance, "ctx", context)` on a shared `stateful=True` instance mutates one shared slot across concurrent calls (sync off-loop + native async, overlapping native async, sync returning awaitable + native async, concurrent OS threads in `invoke_sync`/`ThreadingHTTPServer`, and re-entrant calls), and leaks stale context after calls return. Dynamic subclassing is rejected because `FederatedToolkit.__init_subclass__` mutates global `FederatedToolkit._registry`.
      - (R1-2, lossy_state_model): Reading `raw.get("ok")` separately from non-strict `payload: dict[str, object]` allows Pydantic key coercion (`bytes`, `memoryview`, or custom `str` subclasses) and lying `dict` subclasses to overwrite `"ok"` or construct contradictory `ToolOutcome(ok=False, payload={"ok": True})` / missing-`ok` instances.
      - (R1-3, isolated_bug / INV-TYPE-BOUNDARIES-STRICT-SEAMS): `mcp_server.py` and `cu_tools.py` serialize open Python `outcome.payload` dicts via `json.dumps` without recursive L2 JSON validation, UTF-8 surrogate validation, or `allow_nan=False`, allowing bare `NaN`/`Infinity`, nested non-`str` keys, or transport-crashing lone surrogates to bypass fail-closed `-32603`/`CommandError`.
      - (R1-4 & R1-5, proof & fixture hygiene): Legacy dict methods (`invoke_sync`, `invoke_async`) were omitted from malformed-outcome assertions (allowing `invoke_sync` bypass to survive), while the 39-row matrix spun up fresh registries and TCP loopback HTTP servers per row and left module-global `_calls`/`_release` dirty.

      Required Seam Corrections for build (all 4 admitted Task 2 files only; target <= 385 net LOC / 400 cap):

      1. Per-Invocation `self.ctx` Isolation for Shared Stateful Toolkits (`packages/django/src/contextunity/django/tools/dispatcher.py`):
         - Add one module-level `_ACTIVE_CTX: ContextVar[tuple[tuple[int, FederatedToolCallContext], ...]]` (keyed by `id(instance)` so user `FederatedToolkit.__eq__`/`__hash__` is never invoked, including by `asgiref.sync.restore_context`, and supporting LIFO re-entrant nesting).
         - Add one stateless private data descriptor `_ScopedCtxDescriptor` (singleton `_SCOPED_CTX_DESCRIPTOR`) installed on each `stateful=True` `toolkit_cls` in `ToolDispatcher.__init__` BEFORE instantiating `toolkit_cls()` (when not already installed via `isinstance(getattr(toolkit_cls, "ctx", None), _ScopedCtxDescriptor)`), leaving `FederatedToolkit` base class and `FederatedToolkit._registry` untouched.
         - Descriptor `__get__`: for `instance is None` return `self`; walk `reversed(_ACTIVE_CTX.get())` for `bound_id == id(instance)` and return `bound_ctx`; otherwise read `"ctx"` from `_instance_dict(instance)` (via `object_attr(instance, "__dict__")` + `is_object_dict` for zero `Any`/`Unknown` under `basedpyright --warnings`), raising `AttributeError` if absent. Descriptor `__set__`: write `_instance_dict(instance)["ctx"] = value`. This stays 100% transparent for non-dispatcher callers (`FederatedToolkit.discover_tools()`, `tk.ctx = ...`) while preventing any concurrent call or post-call read from observing another call's context.
         - Add `@contextmanager def _bind_instance_ctx(instance: FederatedToolkit | None, context: FederatedToolCallContext) -> Generator[None]:` (note `Generator[None]`, not deprecated `Iterator[None]`, for `basedpyright --warnings`) pushing `(id(instance), context)` and resetting its `Token` in `finally` (keeping a strong ref to `instance` for the entire call and never suppressing `CancelledError`).
         - Return `(stateful_instance_or_None, call, is_async)` from `_bind_call`:
           * For `stateful=True` toolkits: pass the existing `self._stateful[toolkit_cls]` as `stateful_instance`, do NOT call `setattr(instance, "ctx", context)` inside `call()`, and wrap BOTH `invoke_outcome_async` (covering sync `sync_to_async(call, thread_sensitive=True)`, native `async def`, AND `await await_object(raw)`!) AND `invoke_outcome_sync` (covering sync `call()` AND `async_to_sync(await_object)(raw)`!) in `with _bind_instance_ctx(stateful_instance, context):`.
           * For `stateful=False` toolkits: pass `None` as `stateful_instance`, keep `instance = toolkit_cls()` and `setattr(instance, "ctx", context)` INSIDE `call()` so stateless `__init__` still runs off-loop on the worker thread for sync tools with zero sharing across calls.
         - Update `ToolDispatcher`'s class docstring to accurately reflect live per-invocation `self.ctx` isolation on shared `stateful=True` instances.

      2. Single-Source Strict `ToolOutcome` & Zero Key Coercion (`packages/django/src/contextunity/django/tools/dispatcher.py`):
         - Type `ToolOutcome.payload` as `dict[StrictStr, object]` (`ConfigDict(extra="forbid", frozen=True)`, `ok: StrictBool`).
         - Add `@field_validator("payload", mode="before")` rejecting any mapping key with `type(key) is not str` (using `is_object_mapping(value)` so `basedpyright --warnings` stays clean; blocks `bytes`, `memoryview`, `int`, and colliding `str` subclasses before Pydantic coercion/normalization).
         - Add `@model_validator(mode="after")` enforcing `self.payload.get("ok") is self.ok` (making missing `"ok"`, non-bool `"ok"`, and contradictory `ToolOutcome(ok=False, payload={"ok": True})` unrepresentable for both `_validate_outcome` and direct `ToolOutcome` callers).
         - In `_validate_outcome(tool_name, raw)`: check `is_object_dict(raw)` -> `TypeError(... expected dict[str, object])`, materialize `payload = dict(raw)` (plain `dict` without key coercion, neutralizing `dict` subclasses overriding `.get`), then validate `ToolOutcome.model_validate({"ok": payload.get("ok"), "payload": payload})`, converting `ValidationError` -> `ValueError(f"Tool {tool_name!r} must return string keys and a boolean 'ok'") from None`.

      3. Single-Owner L2 JSON Output Validation Across MCP & `cu_tools` (`dispatcher.py`, `mcp_server.py`, `cu_tools.py`):
         - Keep `ToolDispatcher`'s open Python `dict[str, object]` contract intact (e.g. `set`, `NaN`, nested non-`str` keys succeed at `ToolDispatcher` and fail closed at JSON wire boundaries).
         - Add `ToolOutcome.dump_json(self, *, indent: int | None = None) -> str` as the single canonical JSON output boundary: validate `is_json_dict(self.payload)` (catching `RecursionError` as invalid -> `ValueError("Tool outcome payload is not valid JSON")`), serialize via `json.dumps(self.payload, ensure_ascii=False, indent=indent, allow_nan=False)`, and verify UTF-8 encodability (`_ = encoded.encode("utf-8")`) so lone UTF-16 surrogates (`"\ud800"`) fail closed as `UnicodeEncodeError` (`ValueError` subclass) before reaching any transport writer.
         - `mcp_server.py:_format_tool_result`: replace `json.dumps(outcome.payload, ...)` with `outcome.dump_json()` (inside `handle_message_async`'s `try ... except (TypeError, ValueError):` -> redacted JSON-RPC `-32603` across `handle_message_async`, `handle_message`, stdio, HTTP, ASGI). Add defense-in-depth `allow_nan=False` to `json.dumps` in `_send_asgi_json`, `serve_stdio`, and `_Handler._send_json`. (Leave resource/prompt callback error mapping untouched — owned by Task 3.)
         - `cu_tools.py:_handle_call`: replace `json.dumps(outcome.payload, ...)` on the JSON output branch with `outcome.dump_json(indent=2)` (inside existing `try ... except (..., ValueError, ..., TypeError):` BEFORE `self.stdout.write` and BEFORE `if not outcome.ok:`, so non-JSON/non-finite/surrogate envelopes print nothing to stdout and raise `CommandError` even when `ok=False`). Keep `--format table` using `format_envelope_table(outcome.payload)`, and add `allow_nan=False` to `json.dumps` in `_handle_list` and `_handle_schema`.

      4. Consolidated Shared-Setup Test Suite & Mutation-Killing Proofs (`packages/django/tests/test_dispatcher_async_and_lifespan.py`):
         - Reuse ONE shared immutable `ToolRegistry([DispatchToolkit])`, `ToolDispatcher`, and `McpJsonRpcServer` across logical matrices (`test_outcome_agreement_matrix`, `test_rejected_arguments`) — zero per-row registry/server/TCP socket churn.
         - Add an `autouse` `yield` fixture resetting `_calls`, `_release`, and any overlap synchronization events before and after every test (`BEFORE == AFTER`).
         - In `test_outcome_agreement_matrix` (in-process seams: ALL FOUR dispatcher methods `invoke_outcome_async`, `invoke_outcome_sync`, `invoke_async`, `invoke_sync` + `cu_tools` + MCP `handle_message_async` & `handle_message`):
           * Assert exact `type(error) is expected` and `reason` on malformed envelopes across all 4 dispatcher methods (killing R1-4 survivor `invoke_sync` bypass AND `invoke_async` bypass) and valid dict returns on `invoke_async`/`invoke_sync`.
           * Add rows for colliding `bytes` key (`{"ok": False, b"ok": True}`), colliding `str`-subclass key (`{"ok": False, _SubStr("ok"): True}`), non-finite floats (`{"ok": True, "value": float("nan")}` and nested `{"ok": False, "items": [{"x": float("inf")}]}`), nested non-`str` key (`{"ok": True, "nested": {1: "a"}}`), and lone surrogate (`{"ok": True, "text": "\ud800"}`) alongside `"set"`.
         - Keep ONE compact transport-wiring parity smoke test opening ONE shared loopback `ThreadingHTTPServer` across representative `ok=True`, `ok=False`, malformed `ok` (`-32603`), and non-finite `NaN` (`-32603`) cases across stdio, HTTP, and ASGI, verifying identical wire responses AND strict `contextunity.core.parsing.json_loads` + `is_json_value` acceptance of raw wire bytes.
         - Add deterministic barrier-synchronized (`threading.Event` / `asyncio.Event`, zero `time.sleep`, zero wall-clock upper bounds) stateful overlap proof using `StatefulDispatchToolkit` covering: (a) sync off-loop tool overlapping native `async def` tool, (b) sync tool returning an `Awaitable` overlapping native `async def` tool (asserting `self.ctx is ctx` in sync body, before `await`, and after `await`), (c) concurrent OS threads calling `invoke_sync`, and (d) shared `self.count` increment, post-call `instance.ctx is None`, and non-dispatcher `tk.ctx` transparency.
         - Update `test_tool_outcome_is_a_strict_frozen_model` to verify `ValidationError` on contradictory `ok` vs `payload["ok"]`, missing/non-bool `payload["ok"]`, and colliding `bytes`/`str`-subclass keys, and `frozen` on valid `ToolOutcome(ok=False, payload={"ok": False})`.

      5. Mandatory Verification Before Build Submit:
         - Stay strictly inside the 4 admitted files and <= 400 net LOC (target <= 385); zero `Any`/`cast()`/`# type: ignore`; green `pytest packages/django/tests`, `ruff check`, `basedpyright --project pyrightconfig.json --warnings packages/django`, `acdd delta` + `acdd lint --categories arch,docs`, 0 hits on `AUDIT-DJANGO-NO-UNTYPED-ENVELOPE-OK-BOOL`, and `acdd verify` using `--db /tmp/acdd-wave0-p310-django-async-dispatcher-and-outcome-contract.sqlite`.
         - Verify via isolated self-mutation (copy-aside + SHA-256 restore) that: (a) reverting stateful `self.ctx` to shared `setattr`, (b) omitting `_require_exact_str_keys` or `_require_consistent_ok`, (c) bypassing `is_json_dict` or `.encode("utf-8")` in `dump_json`, (d) bypassing `dump_json` in `mcp_server.py` or `cu_tools.py`, and (e) bypassing `_validate_outcome` in `invoke_sync` or `invoke_async` are ALL KILLED.
    - '{"approved_max_net_loc":440,"reason":"Coordinator decision, supersedes #419: builder trimmed 534 to 434 (160 production, 274 tests); the rest is proof required by #423. Cap only."}'
    - |-
      P-310 Task 2 Rearchitect Recovery Decisions (Round 2 — supersedes #423 and replaces all three broken constructions from #435 with minimal, single-owner designs that make each defect class unrepresentable; preserves P-310 AC-2/AC-3, AUD-002 U2-030/U2-075, INV-DJANGO-ASYNC-SAFE-DISPATCH, INV-DJANGO-HONEST-LIFESPAN-AND-OUTCOMES, INV-TYPE-BOUNDARIES-STRICT-SEAMS, and Task 3 outgoing seam; shrinks production code and stays comfortably below Coordinator #428 cap approved_max_net_loc=440 with zero BUDGET_OVERRIDE and zero out-of-scope edits):

      Root-Cause Diagnosis of #435 (Why #423 Must Be Replaced, Not Patched):
      1. Class-patched ctx descriptor + ContextVar (R2-1, R2-2, R1-1): Patching a descriptor onto toolkit_cls globally breaks existing writable ctx properties on non-dispatcher instances (R2-2), while asyncio.create_task copies ContextVar tuples so child tasks keep reading a completed call's ctx after return (R2-1). Concurrent self.ctx isolation on one shared stateful=True instance cannot be achieved cleanly within P-310 scope: packages/core FederatedToolkit is out of scope, patching user classes breaks encapsulation/descriptors, dynamic subclassing mutates global FederatedToolkit._registry, and cross-thread/cross-loop lock queues deadlock on re-entrancy or cancellation. Neither P-310 nor AUD-002 U2-030 requires concurrent stateful self.ctx sharing; they require off-loop sync execution without SynchronousOnlyOperation and preserving sequential stateful instance reuse without ctx corruption.
      2. Dual status storage on mutable ToolOutcome (R2-3, R1-2): Holding ok: StrictBool alongside mutable payload: dict[StrictStr, object] stores status in two places and allows post-construction item assignment (outcome.payload["ok"] = False) or tool-retained dict mutation to contradict outcome.ok.
      3. Tool-owned mutable containers escaping to MCP adapters (R2-4, R1-3): Formatting text via dump_json() while placing raw outcome.payload into structuredContent allows delayed event-loop callbacks (e.g. loop.call_soon(items.append, float("nan"))) to mutate nested containers after validation, causing text/structuredContent divergence and adapter-level ValueError outside the -32603 boundary. No out-of-scope caller requires ToolDispatcher to pass non-JSON Python objects; enforcing strict UTF-8 JSON directly in ToolOutcome eliminates the dual-boundary split completely.

      Required Replacement Designs for build (strictly inside the 4 admitted Task 2 files; target production net LOC <= 145, total net LOC <= 420 / 440 cap):

      1. Fail-Closed Single-Flight Per stateful=True Instance (packages/django/src/contextunity/django/tools/dispatcher.py):
         - DELETE _ACTIVE_CTX, _instance_dict, _ScopedCtxDescriptor, _SCOPED_CTX_DESCRIPTOR, _bind_instance_ctx, the contextvars import, and setattr(toolkit_cls, "ctx", ...) in ToolDispatcher.__init__. Never mutate any toolkit_cls.
         - In ToolDispatcher.__init__, store self._stateful: dict[type[FederatedToolkit], tuple[FederatedToolkit, threading.Lock]] containing (toolkit_cls(), threading.Lock()) for each stateful=True toolkit class (leaving toolkit_cls and any custom ctx property/descriptor completely untouched).
         - Add _MISSING = object() and contextmanager _bind_stateful(entry: tuple[FederatedToolkit, threading.Lock] | None, context: FederatedToolCallContext) -> Generator[None]:
           * If entry is None (stateful=False): yield and return (zero locking; _bind_call creates a fresh entry.toolkit_cls() and calls setattr(instance, "ctx", context) inside call() so stateless sync __init__ runs off-loop with unrestricted concurrency).
           * If entry is not None (stateful=True): call lock.acquire(blocking=False). If False, immediately raise RuntimeError(f"Stateful toolkit {type(instance).__name__!r} does not allow concurrent or re-entrant invocations") without blocking the event loop or touching instance.ctx.
           * Once acquired, inside try: capture previous_ctx = getattr(instance, "ctx", _MISSING), call setattr(instance, "ctx", context), set bound = True, and yield. In finally:, wrap ctx restoration in an inner try ... finally: lock.release() so if bound is True, setattr(instance, "ctx", previous_ctx) restores the exact prior value (or when previous_ctx is _MISSING, delattr(instance, "ctx") with AttributeError fallback to setattr(instance, "ctx", None)) BEFORE lock.release() on normal return, exception, or CancelledError.
         - Wrap invoke_outcome_async (covering sync_to_async(call, thread_sensitive=True)(), native async def, and await await_object(raw)) and invoke_outcome_sync (covering call() and async_to_sync(await_object)(raw)) in with _bind_stateful(stateful_entry, context):. Do not call setattr(instance, "ctx", context) inside call() for stateful instances.
         - Update ToolDispatcher's class docstring to document this exact contract: sequential calls on a stateful=True toolkit reuse one per-dispatcher instance with self.ctx restored on exit, concurrent or re-entrant calls on the same busy stateful instance fail closed with RuntimeError, and stateless toolkits instantiate fresh per call with unrestricted concurrency.
         - In mcp_server.py:handle_message_async, catch RuntimeError alongside (TypeError, ValueError) so concurrent MCP calls on a busy stateful toolkit log and return redacted JSON-RPC -32603 (Django SynchronousOnlyOperation inherits Exception, not RuntimeError, so sync-on-loop errors are never masked). In cu_tools.py:_handle_call, catch RuntimeError alongside the existing exception tuple -> CommandError.

      2. Single-Owner Immutable JSON ToolOutcome (packages/django/src/contextunity/django/tools/dispatcher.py — amends #327/#423):
         - DELETE dual fields (ok: StrictBool, payload: dict[StrictStr, object]), _require_exact_str_keys, and _require_consistent_ok.
         - Define ToolOutcome(BaseModel) with model_config: ClassVar[ConfigDict] = ConfigDict(extra="forbid", frozen=True) and ONE single stored field: json_text: StrictStr (no second status field, no PrivateAttr, no mutable dict).
         - Add one canonical normalizer _normalize_outcome_json(value: object) -> str wired to field_validator("json_text", mode="before"):
           1) If isinstance(value, str): parse via contextunity.core.parsing.json_loads(value) (converting ValidationError -> ValueError("Tool outcome is not valid JSON") from None). Else if is_object_mapping(value): materialize plain dict parsed = dict(value) (neutralizing dict subclasses overriding get/items/keys/__getitem__). Else raise ValueError("Tool outcome must be a dict or JSON object string").
           2) Validate is_json_dict(parsed) (catching RecursionError as False); if False, raise ValueError("Tool outcome payload is not valid JSON"). This single canonical L2 check rejects non-objects, non-exact-str keys (bytes, int, str subclasses including equal-comparing str subclasses), nested non-str keys, non-JSON values (set, tuple, arbitrary objects), NaN/Inf, and cyclic references.
           3) Validate isinstance(parsed.get("ok"), bool) (exact bool only; zero bool(...) coercion); if False, raise ValueError("Tool outcome must include a boolean 'ok'").
           4) Encode encoded = json.dumps(parsed, ensure_ascii=False, allow_nan=False).
           5) Round-trip validate _ = json_loads(encoded) (converting ValidationError -> ValueError("Tool outcome payload is not valid JSON") from None), which rejects both lone UTF-16 surrogates ("\ud800") and excessive nesting depth (e.g. 256-deep lists exceeding pydantic_core's recursion limit) at construction so to_dict() and ok can never fail with ValidationError later. Return encoded.
         - Expose on ToolOutcome:
           * classmethod from_envelope(cls, envelope: Mapping[str, object]) -> Self: returns cls.model_validate({"json_text": envelope}).
           * property ok(self) -> bool: returns self.to_dict()["ok"] is True (single source of truth from json_text; setattr(outcome, "ok", ...) raises Pydantic ValidationError matching "frozen").
           * to_dict(self) -> dict[str, object]: decodes json_loads(self.json_text), narrows via is_object_dict, returns a fresh detached dict[str, object].
           * dump_json(self, *, indent: int | None = None) -> str: returns self.json_text when indent is None, else json.dumps(self.to_dict(), ensure_ascii=False, indent=indent, allow_nan=False).
         - In _validate_outcome(tool_name: str, raw: object) -> ToolOutcome: check if not is_object_dict(raw): raise TypeError(f"Tool {tool_name!r} returned {type(raw).__name__}, expected dict[str, object]"); then call ToolOutcome.from_envelope(raw), converting ValidationError as exc -> ValueError(f"Tool {tool_name!r} returned an invalid JSON outcome: {exc.errors()[0]['msg']}") from None (exact ValueError, never ValidationError).
         - ToolDispatcher.invoke_async and invoke_sync return (await self.invoke_outcome_async(...)).to_dict() and self.invoke_outcome_sync(...).to_dict() (fresh detached dict[str, object] validated through ToolOutcome, preserving out-of-scope test_tools_registry_dispatcher.py).

      3. Detached Single-Snapshot Wire Publication (packages/django/src/contextunity/django/tools/mcp_server.py and cu_tools.py):
         - In mcp_server.py:_format_tool_result(msg_id, outcome): publish "content": [{"type": "text", "text": outcome.json_text}], "structuredContent": outcome.to_dict(), and "isError": not outcome.ok. All three derive from one immutable validated JSON snapshot; zero tool-owned mutable containers escape _validate_outcome or reach serve_stdio, _Handler._send_json, or _send_asgi_json. Keep allow_nan=False defense-in-depth on all three transport writers.
         - In cu_tools.py:_handle_call: pass outcome.to_dict() to format_envelope_table for --format table and outcome.dump_json(indent=2) for --format json inside the try block before stdout.write, then check if not outcome.ok: raise CommandError(f"Tool {tool_name!r} returned ok=False"). Keep allow_nan=False in _handle_list and _handle_schema.

      4. Consolidated, Leak-Free Test Matrix & Mutation-Killing Proofs (packages/django/tests/test_dispatcher_async_and_lifespan.py):
         - Fix R2-6: Keep shared immutable _REGISTRY/_DISPATCHER/_SERVER for stateless matrices and keep autouse yield fixture resetting _calls before and after every test (BEFORE == AFTER). Delete module-global mutable _STATEFUL and global _overlap barrier; construct fresh stateful ToolDispatcher and per-test synchronization events inside each stateful test case.
         - Fix R2-5: Add _LyingGetDict (valid {"ok": True, "rows": [1]} whose get() returns "not-a-bool" -> valid ok=True across all 4 dispatcher methods, cu_tools, and MCP) and _LyingTrueDict (invalid {"ok": "false"} whose get() returns True -> ValueError / CommandError / -32603) to test_outcome_agreement_matrix.
         - Simplify test_outcome_agreement_matrix: since ToolOutcome enforces strict UTF-8 JSON uniformly, all malformed rows (missing ok, non-bool ok, b"ok", _SubStr("ok"), equal-comparing _EqSubStr("ok"), _LyingTrueDict, {1, 2}, float("nan"), float("inf"), {1: "a"}, "\ud800", 256-deep nested list) fail closed uniformly with exact ValueError across all 4 dispatcher methods, CommandError with empty stdout in cu_tools, and redacted -32603 in MCP (handle_message_async and handle_message); non-dict rows raise exact TypeError matching "expected dict[str, object]".
         - Prove R2-2 / R2-1 / R1-1 replacement for stateful=True:
           (a) Custom writable ctx property on a stateful=True toolkit: a standalone instance created BEFORE ToolDispatcher construction continues invoking its custom ctx setter after ToolDispatcher creation, and sequential dispatcher calls reuse one shared instance (count increments), bind self.ctx through the custom property, and restore prior ctx on exit.
           (b) Spawned child task released only AFTER invoke_outcome_async returns, and a second case where invoke_outcome_async is cancelled while awaiting an event: in both cases the child observes self.ctx is None (zero post-call leak), and a subsequent sequential call succeeds on the same shared instance (lock cleanly released on cancellation).
           (c) Overlapping/concurrent calls on a busy stateful instance (sync off-loop + async, sync-returning-awaitable + async, async + async, two OS threads via invoke_sync, and re-entrant call) immediately raise RuntimeError (and emit redacted -32603 via MCP) without blocking the loop while the in-flight call finishes with its uncorrupted self.ctx; stateless overlapping calls remain unrestricted.
         - Prove R2-3 replacement in test_tool_outcome_is_a_strict_frozen_model: verify ToolOutcome.from_envelope and ToolOutcome(json_text=...) accept valid envelopes, reject missing/non-bool ok, non-exact-str keys (b"ok", _SubStr, _EqSubStr), non-JSON/NaN/surrogate/256-deep/cyclic values, invalid JSON strings, and extra/duplicate "ok" kwargs; verify frozen ValidationError on setattr(outcome, "ok", ...) and setattr(outcome, "json_text", ...); verify mutating the original input dict or dicts returned by to_dict()/invoke_sync()/invoke_async() cannot alter outcome.ok, outcome.to_dict(), or outcome.dump_json().
         - Prove R2-4 replacement in test_transports_send_identical_strict_json: add an async mutate_after_return tool that schedules asyncio.get_running_loop().call_soon(items.append, float("nan")) before returning {"ok": True, "items": items}; assert stdio, HTTP, and ASGI all return 200 with identical strict JSON (is_json_value(json_loads(wire))), content[0]["text"] == '{"ok": true, "items": [1]}', structuredContent == {"ok": True, "items": [1]}, isError is False, and zero adapter ValueError.

      5. Verification & Self-Mutation Checklist Before Submitting build:
         - Strictly inside the 4 admitted files; production code shrinks (target <= 145 prod net LOC) and total net LOC stays comfortably under 440 (#428); zero Any/cast()/# type: ignore.
         - Green focused pytest (test_dispatcher_async_and_lifespan.py, test_tools_registry_dispatcher.py, test_tools_cli.py, test_tools_mcp_server.py), ruff check packages/django/src packages/django/tests, basedpyright --project pyrightconfig.json --warnings packages/django, acdd delta, acdd lint --categories arch,docs (0 errors, 0 hits on AUDIT-DJANGO-NO-UNTYPED-ENVELOPE-OK-BOOL), duplicates/dead_tails clean, and acdd verify using --db /tmp/acdd-wave0-p310-django-async-dispatcher-and-outcome-contract.sqlite.
         - Isolated self-mutation proof (copy-aside + sha256sum restore) killing: (1) bypassing sync_to_async or thread_sensitive=False, (2) dropping _bind_stateful non-blocking lock or ctx restore in finally, (3) reading value.get("ok") instead of dict(value), (4) skipping is_json_dict, isinstance(..., bool), or json_loads(encoded) round-trip, (5) bypassing _validate_outcome in invoke_sync or invoke_async, (6) passing raw mutable dict instead of outcome.to_dict() in _format_tool_result, (7) flipping not outcome.ok in cu_tools.py or -32603 -> -32602 in mcp_server.py.
    - 'Amendment to #444 item 1 (coordinator): for stateful sync tools the single-flight lock and bound ctx must live until the worker thread has actually finished, so a cancelled async caller waits for the worker before restoring ctx, releasing the lock and re-raising CancelledError. Reason: the builder reproduced a running tenant-a tool reading tenant-b ctx after cancellation under the literal #444 text. Conditions: (1) repeated cancellation during the wait must not release early; (2) a worker exception during the wait must not replace CancelledError or leave the lock held; (3) deterministic test with events, no sleeps, that fails without the wait; (4) the delayed-cancellation cost is stated in the ToolDispatcher docstring; (5) stateless tools unchanged; cap stays 440.'
    - '{"approved_max_net_loc":570,"reason":"Coordinator decision, supersedes #428: 193 production + 371 tests = 564 after trimming; the growth is the proof set required by #444 and #446. The #444 production target of 145 is waived because #446 added the cancellation wait. Cap only."}'
    - 'Coordinator constraint for the round-3 rearchitect (#450). Facts checked in source: no toolkit in this workspace or in the commerce, kb and traverse siblings uses stateful=True; it exists only in a packages/core README example and one core test. P-310, AC-2 and AUD-002 U2-030 ask only that sync tools run off-loop without SynchronousOnlyOperation. Isolating a shared writable self.ctx is a requirement we added ourselves, and it has produced findings in all three reviews (R1-1, R2-1, R2-2, R3-2, R3-3, R3-4, R3-5). Remove the mechanism instead of repairing it: ToolDispatcher must never write call context onto a shared stateful instance, and the lock, ctx restore and cancellation wait (#444 item 1, #446) are withdrawn. Choose the smallest fail-closed contract for stateful toolkits (for example: context only through a declared ctx parameter, or refusal at construction), justify it against the documented core contract, and document it in the docstring. For outcomes, validate and publish one single materialized view so no second read of a tool-owned object exists. Delete code and tests that only served the withdrawn mechanism; the total should drop well below the 570 cap (#447).'
    - |-
      P-310 Task 2 Rearchitect Recovery Decisions (Round 3 — enforces Coordinator #452, closes #450 R3-1..R3-6, deletes all withdrawn stateful ctx-isolation machinery, and replaces shallow outcome copying with single-pass actual-entry materialization; preserves P-310 AC-2/AC-3, AUD-002 U2-030/U2-075, INV-DJANGO-ASYNC-SAFE-DISPATCH, INV-DJANGO-HONEST-LIFESPAN-AND-OUTCOMES, INV-TYPE-BOUNDARIES-STRICT-SEAMS, INV-SINGLE-OWNER, and Task 3's outgoing seam):

      ### Explicit Supersession of Earlier Decisions
      - **#452 (Coordinator Round-3 constraint)**: ENFORCED IN FULL.
      - **#446 (Coordinator amendment: `_finish_in_thread` delayed cancellation wait for stateful sync tools)**: WITHDRAWN / SUPERSEDED — delete `_finish_in_thread` and all delayed-cancellation tests.
      - **#444 (Round-2 rearchitect by `p310-architect-2`)**:
        - Item 1 (stateful single-flight lock, `self.ctx` binding/restoration, `RuntimeError` busy handling in `dispatcher.py`/`cu_tools.py`/`mcp_server.py`): WITHDRAWN / SUPERSEDED by fail-closed `ValueError` refusal at `ToolDispatcher.__init__` below.
        - Item 2 (`ToolOutcome` single-field `json_text: StrictStr`): AMENDED AT NORMALIZER SEAM — retain frozen single-field `ToolOutcome` (`json_text`, `from_envelope`, `ok`, `to_dict`, `dump_json`, `_validate_outcome`), and replace shallow `dict(value)` in `_normalize_outcome_json` with recursive single-pass actual-entry materialization below (closes R3-1).
        - Item 3 (detached wire publication in `mcp_server.py` and `cu_tools.py`): PRESERVED, except remove `RuntimeError` from `mcp_server.py:handle_message_async` and `cu_tools.py:_handle_call`, and wrap `McpJsonRpcServer(...)` in `cu_tools.py:_handle_mcp` to map `ValueError` -> `CommandError`.
        - Items 4–5 (test suite & verification checklist): SUPERSEDED by Sections 4–5 below.
      - **#423 (Round-1 rearchitect)**: REMAINS FULLY SUPERSEDED.
      - **#327 (Blueprint synthesis, item 2 — Task 2)**: PARTIALLY AMENDED — the blueprint clause requiring `stateful=True` instance reuse / `self.ctx` binding (and the corresponding `pre_task_slice.edge_cases` bullet) is SUPERSEDED by #452 and Section 1 below; dual-field `ToolOutcome` remains superseded by single-field `ToolOutcome(json_text: StrictStr)`. All other #327 item 2 requirements stand unchanged (off-loop `sync_to_async(..., thread_sensitive=True)`, native async await, awaitable return via `await_object`, direct sync dispatch in `invoke_sync`/`invoke_outcome_sync`, dict compatibility on `invoke_async`/`invoke_sync`, `TypeError` on non-dict return, 0 hits on `AUDIT-DJANGO-NO-UNTYPED-ENVELOPE-OK-BOOL`, and Task 3's outgoing seam).
      - **#447 (`approved_max_net_loc: 570`, superseding #428 and #419)**: Active hard cap; deleting the withdrawn stateful mechanism and tests drops total net LOC well below 570 (target: production net LOC <= 165, total net LOC <= 470).

      ### Finding-by-Finding Root-Cause Disposition (#450)
      - **R3-1 (`lossy_state_model`)**: Fixed at the canonical outcome seam in `dispatcher.py` by single-pass recursive actual-entry materialization (Section 2).
      - **R3-2, R3-3, R3-4, R3-5 (`non_atomic_mutation` / `spec_boundary_mismatch`)**: Eliminated by deleting the withdrawn shared-stateful `self.ctx` lock, restore, and cancellation-wait mechanism and refusing `stateful=True` toolkits at `ToolDispatcher.__init__` (Section 1).
      - **R3-6 (`isolated_bug`, surviving stateless delayed-cancellation mutation + `20x asyncio.sleep(0)` + fake sync contention) & non-blocking `Task exception was never retrieved` observation**: Eliminated by deleting `_finish_in_thread`, `_Held`, and all stateful contention/cancellation test scaffolding, replaced with minimal event-driven stateless proofs and stateful-refusal tests (Section 4).

      ---

      ### 1. Fail-Closed Refusal of `stateful=True` Toolkits & Pure Stateless Dispatch (`packages/django/src/contextunity/django/tools/dispatcher.py`)
      - **Justification against documented core contract**:
        - `packages/core/README.md` ("Federated Toolkits") documents `stateful=True` toolkits as relying on automatic per-call `self.ctx` injection on the shared instance (`self.ctx is automatically injected`), and `packages/core/src/contextunity/core/sdk/toolkit.py:FederatedToolkit.discover_tools` implements that by overwriting `instance.ctx` on one shared instance without concurrency isolation.
        - Zero toolkits in this workspace or sibling repositories (`commerce`, `kb`, `traverse`) use `stateful=True`; it exists only in `packages/core/README.md` and one core bootstrap identity test.
        - Per #452, `ToolDispatcher` must never write call context onto a shared stateful instance. Allowing `stateful=True` with `ctx`-parameter-only would silently break core's documented `self.ctx` contract (delivering `self.ctx = None` / dropping tenant attribution instead of failing closed) and would instantiate `toolkit_cls()` synchronously inside `ToolDispatcher.__init__` (risking `SynchronousOnlyOperation` on ASGI event loops, violating `INV-DJANGO-ASYNC-SAFE-DISPATCH`).
        - Therefore, **fail-closed refusal at `ToolDispatcher.__init__`** is the smallest strictly fail-closed contract: zero shared mutable state, zero silent `self.ctx = None`, zero event-loop toolkit instantiation, and zero locks/restoration/cancellation-wait code.
      - **Required changes in `dispatcher.py`**:
        - DELETE `_StatefulEntry`, `_MISSING`, `_bind_stateful`, `_finish_in_thread`, `self._stateful`, and imports used only by them (`asyncio`, `threading`, `contextmanager`, `Awaitable`, `Generator`).
        - In `ToolDispatcher.__init__(self, registry: ToolRegistry) -> None`: iterate deterministically over `registry.list_specs()`, fetch `toolkit_cls = registry.get_entry(spec.name).toolkit_cls`, and if `object_attr(toolkit_cls, "_stateful") is True`, immediately raise `ValueError(f"ToolDispatcher does not support stateful=True toolkit {toolkit_cls.__name__!r}; use a stateless FederatedToolkit (stateful=False)")`. Never instantiate any toolkit in `__init__`.
        - In `ToolDispatcher._bind_call`: return `(call, inspect.iscoroutinefunction(implementation))`. Preserve missing-implementation `TypeError`, `_prepare_arguments`, reserved caller `"ctx"` argument `TypeError`, and conditional `call_args["ctx"] = context` when `"ctx"` is in `inspect.signature(implementation).parameters`. Inside `call()`, instantiate a fresh `instance = entry.toolkit_cls()`, bind `setattr(instance, "ctx", context)`, and call `implementation(instance, **call_args)`.
        - In `ToolDispatcher.invoke_outcome_async`: run `raw = call()` when `is_async` is True, otherwise `raw = await sync_to_async(call, thread_sensitive=True)()` (so stateless sync `__init__`, any custom `ctx` setter, and the sync tool body all execute off the event loop in Django's thread-sensitive worker thread with standard immediate cancellation). Then `return _validate_outcome(tool_name, await await_object(raw))`.
        - In `ToolDispatcher.invoke_outcome_sync`: run `raw = call()`, then `return _validate_outcome(tool_name, async_to_sync(await_object)(raw) if inspect.isawaitable(raw) else raw)`.
        - Keep `invoke_async` and `invoke_sync` returning `.to_dict()` from `invoke_outcome_async` / `invoke_outcome_sync` (preserving out-of-scope `test_tools_registry_dispatcher.py`).
        - Update `ToolDispatcher`'s class docstring to state explicitly: only stateless `FederatedToolkit` subclasses (`stateful=False`) are supported; `ToolDispatcher.__init__` fails closed with `ValueError` for `stateful=True` toolkits because `ToolDispatcher` never writes call context onto a shared instance (whereas `FederatedToolkit`'s documented `stateful=True` contract relies on mutable `self.ctx`); each invocation creates a fresh per-call toolkit instance with `self.ctx` bound (and `ctx` passed when declared), runs sync tools off-loop via thread-sensitive `sync_to_async` in async dispatch (and directly in sync dispatch), and allows unrestricted concurrency without cross-call context leakage.

      ---

      ### 2. Single-Pass Actual-Entry Materialized `ToolOutcome` (`packages/django/src/contextunity/django/tools/dispatcher.py` — closes R3-1)
      - Keep frozen single-field `ToolOutcome(BaseModel)` (`ConfigDict(extra="forbid", frozen=True)`, field `json_text: StrictStr`, `from_envelope`, `ok` property, `to_dict()`, `dump_json(indent=...)`, and `_validate_outcome` raising `TypeError` matching `"expected dict[str, object]"` for non-`dict` and exact `ValueError` for Pydantic `ValidationError`).
      - Replace shallow `dict(value)` in `_normalize_outcome_json` with one recursive single-pass actual-entry materializer (`_materialize_mapping` + `_materialize_json`) so **no tool-owned object is ever read twice and no subclass view override can spoof validation or inject coerced keys into `json.dumps`**:
        1. **JSON string input (`isinstance(value, str)`)**: extract exact string (`value if type(value) is str else str.__str__(value)`), parse via `contextunity.core.parsing.json_loads`, require `is_object_dict(decoded)` (else `ValueError`).
        2. **Mapping input (`is_object_mapping(value)`)**: recursively materialize once into fresh plain built-in containers (`dict`, `list`) and exact built-in primitives (`None`, `bool`, `str`, `int`, `float`) while tracking currently-open ancestor container `id`s in an `active: set[int]` (add before recursing, discard in `finally`) to reject cycles immediately with `ValueError` while allowing benign shared DAG references:
           - For any `dict` or `dict` subclass (`is_object_dict(node)`): read actual stored C `dict` entries ONCE via unbound `dict.items(node)` (bypassing overridden `get`, `keys`, `values`, `items`, `__iter__`, `__getitem__`).
           - For a top-level non-`dict` `Mapping` passed to `ToolOutcome.from_envelope`: read `node.items()` ONCE. (Nested non-`dict` `Mapping` objects are NOT coerced to dicts and fail `is_json_dict`, matching `packages/core/src/contextunity/core/types.py:is_json_value`.)
           - For every `(key, item)` pair: require exact `str` key (`type(key) is str`, rejecting `bytes`, `int`, `bool`, `None`, and all `str` subclasses including equal-comparing `str` subclasses) and reject duplicate keys (`key in result`) before storing into a fresh plain `dict[str, object]`.
           - For nested values: check `value is None or isinstance(value, bool)` FIRST (before `int`!), normalize `str`/`int`/`float` subclasses via unbound `str.__str__`/`int.__int__`/`float.__float__`, materialize any `list` or `list` subclass (`is_object_list`) ONCE via unbound `list.__iter__(node)` into a fresh plain `list`, recurse into any `dict` or `dict` subclass via `_materialize_mapping`, and leave all other objects (`tuple`, `set`, nested non-`dict` `Mapping`, `bytes`, custom objects) untouched for `is_json_dict` to reject.
        3. **Canonical L2 validation & single encoding on the materialized plain `dict[str, object]`** (which contains zero tool-owned objects):
           - Require `is_json_dict(materialized)` (canonical `INV-TYPE-BOUNDARIES-STRICT-SEAMS` owner: rejects non-finite floats `NaN`/`±Inf`, tuples, sets, nested non-`dict` mappings, arbitrary objects).
           - Require `isinstance(materialized.get("ok"), bool)` (exact `bool` only, zero `bool(...)` coercion).
           - Encode `encoded = json.dumps(materialized, ensure_ascii=False, allow_nan=False)`.
           - Round-trip verify `_ = json_loads(encoded)` (rejects lone UTF-16 surrogates and nesting too deep to decode again).
           - Map `(RecursionError, ValidationError)` -> `ValueError("Tool outcome payload is not valid JSON") from None`.
      - **Explicit semantics for divergent container subclasses (zero ambiguity)**:
        - Top-level `dict` subclass with stored `{"ok": "false"}` and overridden `__iter__`/`keys`/`__getitem__` returning `ok=True` -> actual stored `"ok": "false"` is read -> REJECTED (`ValueError` / `CommandError` / `-32603`).
        - Nested `dict` subclass with stored `{1: "x"}` and overridden `__iter__`/`values()` pretending `{"a": 1}` -> actual stored key `1` is read -> REJECTED (`ValueError` / `CommandError` / `-32603`).
        - Nested `dict` subclass with stored `{"a": 1}` and overridden `items()` returning `[(1, "x")]` (and/or overridden `values()`) -> actual stored `{"a": 1}` is read once, `items()` is never called, `1` is never coerced to `"1"`, and all transports publish the exact single materialized view `{"ok": True, "nested": {"a": 1}}`.
        - `list` subclass with stored `[float("nan")]` and overridden `__iter__` yielding `[1]` -> actual stored `nan` is read via `list.__iter__` -> REJECTED (`ValueError` / `CommandError` / `-32603`).
        - Authorized `_LyingGetDict(ok=True, rows=[1])` -> accepted as `{"ok": True, "rows": [1]}`; `_LyingGetDict(ok="false")` -> REJECTED (`ValueError` / `CommandError` / `-32603`).

      ---

      ### 3. Transport Cleanup (`packages/django/src/contextunity/django/tools/mcp_server.py` and `packages/django/src/contextunity/django/management/commands/cu_tools.py`)
      - `mcp_server.py`: keep `_format_tool_result` publishing `outcome.json_text`, `outcome.to_dict()`, and `not outcome.ok`, and keep `allow_nan=False` on stdio/HTTP/ASGI. In `handle_message_async`, remove `RuntimeError` from the catch tuple -> `except (TypeError, ValueError):` (broad unexpected dispatch/callback error redaction stays in Task 3 per #327 item 3).
      - `cu_tools.py`:
        - In `_handle_call`: keep `outcome.to_dict()` for table format, `outcome.dump_json(indent=2)` for JSON format, and `if not outcome.ok: raise CommandError(...)`; remove `RuntimeError` from the `except` tuple (`except (KeyError, ValidationError, ValueError, OSError, json.JSONDecodeError, TypeError) as exc:`).
        - In `_handle_mcp`: wrap `server = McpJsonRpcServer(registry, tenant=tenant, user_id=user)` in `try ... except ValueError as exc: raise CommandError(str(exc)) from exc` so both `cu_tools call` and `cu_tools mcp` fail closed with `CommandError` when `CONTEXTUNITY_TOOLKITS` includes a `stateful=True` toolkit.

      ---

      ### 4. Consolidated, Event-Driven Test Suite (`packages/django/tests/test_dispatcher_async_and_lifespan.py`)
      - **Delete** all withdrawn stateful isolation scaffolding and tests: `_Held`, `PlainStatefulToolkit`, `_ctx_writes`, `_write_ctx`, `setattr(StatefulDispatchToolkit, "ctx", ...)`, `test_busy_stateful_toolkit_refuses_other_calls`, `test_cancelled_sync_tool_keeps_its_toolkit_until_the_thread_ends`, `_invoke_nested`, `test_ctx_is_restored_through_the_accessor_of_the_toolkit`, and the `RuntimeError("busy")` row from `test_rejected_calls`. Zero `asyncio.sleep` loops anywhere in the file.
      - **Keep / add focused contract proofs**:
        1. `test_tools_run_on_the_right_side_of_the_event_loop`: keep sync Django ORM (`_query`) + async (`_probe`) across `invoke_async`, `invoke_sync`, `McpJsonRpcServer.handle_message_async`, and `McpJsonRpcServer.handle_message`.
        2. `test_stateless_sync_setup_offloads_and_isolates_concurrent_calls` (purely event-driven with `threading.Event`/`asyncio.Event`, zero sleeps):
           - Prove a stateless toolkit with a Django `async_unsafe`-guarded `__init__` / `ctx` setter succeeds under `invoke_async` and `McpJsonRpcServer.handle_message_async` (proves instantiation and `self.ctx` binding happen off-loop).
           - Prove overlapping calls (event-held sync tool + concurrent async tool, plus a detached async child task released while a second call runs) get distinct toolkit instances with isolated `self.ctx`, and a failing stateless `ctx` setter leaves zero state leaked to a subsequent call.
        3. `test_stateful_toolkit_is_rejected_fail_closed`:
           - Using a minimal `StatefulDispatchToolkit(FederatedToolkit, stateful=True)` with an instantiation counter: assert `ToolDispatcher(stateful_registry)` raises `ValueError` (matching `stateful=True`) without incrementing the counter during `ToolDispatcher.__init__`, `McpJsonRpcServer(stateful_registry, ...)` raises `ValueError`, and both `cu_tools call` and `cu_tools mcp` raise `CommandError` with empty stdout.
        4. `test_outcome_agreement_matrix`:
           - Compare rendered outputs against explicit expected plain `dict` (never `json.dumps(raw)` on lying subclasses).
           - Retain `_LyingGetDict(ok=True, rows=[1])` (valid) and `_LyingGetDict(ok="false")` (rejected).
           - Add valid single-materialized-view rows: `{"ok": True, "nested": _LyingItemsDict({"a": 1})}` (where `items()` returns `[(1, "x")]` and tracks calls — assert `items()` is never called and all 4 dispatcher methods + `cu_tools` + MCP publish `{"ok": True, "nested": {"a": 1}}`), shared benign DAG list (`{"ok": True, "a": row, "b": row}`), and primitive subclasses (`_EvilStr`, `_EvilInt`, `_EvilFloat` returning exact JSON primitives).
           - Add R3-1 invalid rows (all -> exact `ValueError` across all 4 dispatcher methods, `CommandError` + empty stdout in `cu_tools`, redacted `-32603` in MCP): `_TopLyingLookupDict({"ok": "false"})` (overridden `__iter__`/`keys`/`__getitem__` returning `ok=True`), `{"ok": True, "nested": _NestedHiddenBadKeyDict({1: "x"})}` (overridden `__iter__`/`values()` pretending `{"a": 1}`), `{"ok": True, "items": _LyingList([float("nan")])}` (overridden `__iter__` returning `[1]`), `{"ok": True, "t": (1, 2)}` (tuple — kills deleting `is_json_dict`), `{"ok": True, "m": MappingProxyType({"a": 1})}`, and `{"ok": True, "f": _EvilFloat(float("nan"))}`.
           - Add `MappingProxyType({"ok": True})` to non-dict tool return rows (`TypeError` matching `"expected dict[str, object]"`).
        5. Keep `test_transports_send_identical_strict_json` (post-return mutation via `call_soon` across stdio, HTTP, ASGI), `test_rejected_calls` (3 rows: `ValidationError`, `KeyError`, reserved `ctx` `TypeError`), and `test_tool_outcome_is_a_strict_frozen_model` (add list cycle, valid `MappingProxyType({"ok": True})`, duplicate-key `Mapping` rejection, and direct `from_envelope` rejection of `_TopLyingLookupDict`/`_NestedHiddenBadKeyDict`/`_LyingList`).

      ---

      ### 5. Verification & Isolated Self-Mutation Checklist Before Submitting `build`
      - Strictly inside the 4 admitted files; zero `Any`, `cast()`, `# type: ignore`, or `asyncio.sleep` loops; production net LOC <= 165 and total net LOC well below 570 (#447; target <= 470).
      - Run sequentially (short RAM): focused pytest (`test_dispatcher_async_and_lifespan.py`, `test_tools_registry_dispatcher.py`, `test_tools_cli.py`, `test_tools_mcp_server.py`, `test_mcp_security_and_contracts.py`), `ruff check packages/django/src packages/django/tests`, `basedpyright --project pyrightconfig.json --warnings packages/django`, `acdd delta`, `acdd lint packages/django --categories arch,docs --db <db>` (0 errors, 0 hits on `AUDIT-DJANGO-NO-UNTYPED-ENVELOPE-OK-BOOL`), `duplicates`/`dead_tails`, and `acdd verify` with `--run wave0-p310 --db <db>`.
      - Copy-aside self-mutation proof (with `sha256sum` restore) killing every seam: (1) bypassing `sync_to_async` or `thread_sensitive=True -> False`, (2) removing `stateful=True` refusal in `ToolDispatcher.__init__`, (3) using `dict(value)` instead of `dict.items(value)`, (4) skipping nested `dict` or `list.__iter__` materialization, (5) removing `is_json_dict(materialized)` (killed by tuple / `NaN`), (6) removing `isinstance(materialized.get("ok"), bool)` or `json_loads(encoded)` round-trip, (7) bypassing `_validate_outcome` in `invoke_sync` or `invoke_async`, (8) passing raw dict instead of `outcome.to_dict()` in `_format_tool_result`, (9) flipping `not outcome.ok` in `cu_tools.py` or `-32603 -> -32602` in `mcp_server.py`.
    - '{"approved_max_net_loc":460,"reason":"Coordinator decision: 446 after trimming (207 production, 7 README, 232 tests); cutting further would drop decided coverage. Cap only."}'
    - '{"approved_max_net_loc":560,"reason":"Coordinator decision, supersedes #462. Findings #467 need production fixes and proofs. Scope: packages/django/src/contextunity/django/tools/dispatcher.py is a P-310 owner path and may be admitted with acdd extend-scope by the builder, only to give argument/lookup errors and tool-body errors one classification owner (R2-F2); the #456 contract stays. Prefer deletion and single ownership over added machinery: one byte-budget rule applied to raw bytes at every input, one teardown owner for every lifespan exit, no re-validation of already detached outcomes, and the simplest truthful cache contract."}'
    - |-
      P-310 Task 3 Rearchitect Recovery Decisions (enforces Coordinator #468, settles all 9 defect classes in #467 R2-F1..R2-F9 with single-owner minimal constructions, preserves #456 Task 2 contracts, #327 item 3, P-310 AC, AUD-002 U2-043/U2-049, INV-DJANGO-ASYNC-SAFE-DISPATCH, INV-DJANGO-HONEST-LIFESPAN-AND-OUTCOMES, INV-TYPE-BOUNDARIES-STRICT-SEAMS, and INV-SINGLE-OWNER; stays within Coordinator #468 cap approved_max_net_loc=560 with zero BUDGET_OVERRIDE):

      ### Explicit Supersession of Earlier Decisions
      - **#468 (Coordinator Round-2 constraint)**: ENFORCED IN FULL. Hard cap `approved_max_net_loc = 560` (target <= 545). Builder MUST run `acdd extend-scope django-asgi-wsgi-lifespan-and-bounded-reads --path packages/django/src/contextunity/django/tools/dispatcher.py --reason "Single owner for tool input lookup/validation vs tool-body error classification (R2-F2, #468)" --run wave0-p310 --db <db>` right after claiming `build`, touching `dispatcher.py` ONLY for R2-F2.
      - **#462 (`approved_max_net_loc: 460`)**: SUPERSEDED by #468 (`560`).
      - **#456 (Task 2 Round-3 rearchitect contract for `dispatcher.py`, `ToolOutcome`, and `_format_tool_result`)**: PRESERVED IN FULL — keep fail-closed `stateful=True` refusal in `ToolDispatcher.__init__`, single-pass actual-entry materialized `ToolOutcome`, `invoke_outcome_async`/`invoke_outcome_sync`/`invoke_async`/`invoke_sync` signatures and exact exception contracts (`KeyError`, `ValidationError`, `TypeError`, `ValueError`), `dispatcher.__all__`, and `_format_tool_result` publishing `outcome.json_text`, `outcome.to_dict()`, and `not outcome.ok`.
      - **#327 (Blueprint synthesis item 3 — Task 3) & `pre_task_slice`**: PRESERVED AND ENFORCED LITERALLY — no weakening of `CU_MANIFEST_PATH` invalidation, resolved `BASE_DIR` key, CLI `stat` + bounded read, bounded raw-byte reads, ASGI lifespan shutdown/cancellation guarantees, or out-of-scope compatibility (`cu_tools.py`, `test_tools_cli.py` `json.JSONDecodeError`, `test_client.py` `PermissionError`, `test_tools_registry_dispatcher.py`, `test_mcp_security_and_contracts.py`, `test_tools_mcp_server.py`, `test_django_sdk_client_inproc.py`).
      - **R2 candidate constructions (`31d9ecaaf...`) in `asgi.py`, `mcp_server.py`, `cli.py`, `client.py`, and their broken assertions (e.g. `test_lifecycle.py:177` asserting no close on cancel)**: SUPERSEDED by Sections 1–7 below.

      ### Finding-by-Finding Root-Cause Disposition (#467)
      - **R2-F1 (`lossy_state_model`, `asgi.py`)**: Settled by one uninterruptible off-loop executor helper `_run_off_loop` + one idempotent runtime teardown owner (`_LifespanRelay.close_runtime`) invoked from both normal `finish()` and an outer `try ... finally:` covering every post-start exit (Section 1).
      - **R2-F2 (`split_owner`, `dispatcher.py` + `mcp_server.py`)**: Settled by deleting duplicate registry lookup and Pydantic validation from `mcp_server.py:_handle_tool_call` and exposing single-pass `ToolDispatcher.prepare_async` in `dispatcher.py` (Section 2).
      - **R2-F3 (`isolated_bug`, `mcp_server.py`)**: Settled by moving strict-JSON snapshot/detachment to the untrusted callback boundary (`_run_callback`) so `_jsonrpc_result` wraps already-detached `ToolOutcome` and server-literal payloads directly with zero redundant `json.dumps`/`json_loads` passes (Section 3).
      - **R2-F4 (`spec_boundary_mismatch`, `mcp_server.py`) + R2-F6 (`ad_hoc_parser`, `mcp_server.py`) + R2-F9 (`spec_boundary_mismatch`, `mcp_server.py`)**: Settled together on the HTTP/ASGI ingress seam via single-source significant-digit `_parse_content_length`, check-before-extend `_read_asgi_body` returning closed `_ReadAbort` enum (`TOO_LARGE`, `DISCONNECTED`, `INCOMPLETE`), explicit ASGI disconnect/length-mismatch handling, and HTTP `Transfer-Encoding` rejection + premature-EOF non-dispatch (Section 4).
      - **R2-F7 (`spec_boundary_mismatch`, `mcp_server.py`)**: Settled by deleting `stdin.reconfigure(errors="surrogateescape")` and reading raw bytes directly from `stdin.buffer` for `TextIOWrapper` (with shared PEP 695 `_read_bounded_lines` and 1:1 `surrogateescape` byte accounting for pure-text `TextIO`), keeping oversize (`-32600`) independent of malformed UTF-8/JSON (`-32700`) (Section 5).
      - **R2-F5 (`spec_boundary_mismatch`, `cli.py`)**: Settled by enforcing one UTF-8 byte budget on raw bytes/bounded chunks across inline text (`len > max_bytes` + ASCII fast path + chunked encode), stdin (`stream.buffer` raw bytes for `TextIOWrapper`, `max(1, remaining // 4)` byte-bounded text loop for pure `TextIO`), and file (`open("rb")` + `os.fstat(file.fileno())` `S_ISREG` size preflight + retained `_read_bounded_bytes`), preserving `json.JSONDecodeError` for malformed in-limit JSON (Section 6).
      - **R2-F8 (`spec_boundary_mismatch`, `client.py` + `README.md`)**: Settled by keying the single-entry cache by `(raw stripped CU_MANIFEST_PATH, resolved BASE_DIR or None, get_core_config().router_url)`, evicting the previous entry on cache miss BEFORE calling `prepare_project(base_dir=base_dir)` (removing unused `resolve_manifest_path` import), never caching errors, and aligning `client.py` docstring + `README.md` (Section 7).

      ---

      ### 1. Single Lifespan Teardown Owner & Non-Orphaning Off-Loop Worker (`packages/django/src/contextunity/django/asgi.py` — closes R2-F1)
      - Add one private helper `_run_off_loop(func: Callable[[], None]) -> None`:
        - Schedule `future = asyncio.get_running_loop().run_in_executor(None, contextvars.copy_context().run, func)`. Because `run_in_executor` returns a raw `asyncio.Future` (not an `asyncio.Task`), `asyncio.all_tasks()` never contains an orphan task and loop-wide cancellation never cancels `future` out from under the running worker thread.
        - Wait until `future.done()` in `while not future.done():`:
          - `try: await asyncio.shield(future)`
          - `except asyncio.CancelledError as exc: cancelled = exc` (survives single AND repeated cancellations without abandoning the worker thread; satisfies `AUDIT-CONC-NO-SUPPRESS-CANCELLED-ERROR` because `cancelled` is always re-raised).
          - `except Exception: if cancelled is None: raise` (normal exceptions propagate immediately; exceptions racing cancellation never replace `CancelledError` and are still retrieved).
        - After the loop: if `cancelled is not None`, inspect `future.exception()` (when `not future.cancelled()`) to prevent unretrieved-future warnings, log any worker error via `logger.error(..., exc_info=err)`, and `raise cancelled`. Otherwise call `future.result()`.
      - Give `_LifespanRelay` ONE idempotent teardown owner `close_runtime(self) -> str | None`:
        - Track `self.closed = False`. If `self.closed`: return `None`. Set `self.closed = True` BEFORE `await _run_off_loop(close_project_runtimes)` so cancellation racing shutdown never double-closes.
        - Catch `Exception as exc`: log via `logger.exception("ContextUnity runtime shutdown failed")` and return `str(exc)` (so teardown failure inside a cancellation `finally` never replaces `CancelledError`, while `finish()` turns the returned text into `lifespan.startup.failed` / `lifespan.shutdown.failed`).
        - In `finish(self, *errors: str) -> None`: guard `if self.finished: return`, set `self.finished = True`, call `close_error = await self.close_runtime()`, combine `all_errors = (*errors, close_error) if close_error is not None else errors` (preserving empty-string `("",)` truthiness for `shutdown.unexplained`), and send `startup.failed` / `shutdown.failed` / `shutdown.complete`.
        - In `send(self, message)`: for `lifespan.startup.complete`, `await self._send(message)` then set `self.started = True`.
      - In `ContextUnityASGILifespan.__call__`:
        - After `relay = _LifespanRelay(await receive(), receive, send)`, track `runtime_started = False` and wrap the ENTIRE post-startup body (startup, wrapped app await, non-lifespan `startup.complete` send, `await receive()` shutdown wait, and `await relay.finish(...)`) in one `try: ... finally: if runtime_started and not relay.closed: _ = await relay.close_runtime()`.
        - Set `runtime_started = True` immediately BEFORE `await _run_off_loop(start_project_runtime)`.
        - Effect across EVERY exit:
          1. Cancel before startup (`await receive()`): `runtime_started=False`, no close, `CancelledError` propagates.
          2. Cancel during `start_project_runtime`: `_run_off_loop` waits for the startup thread to finish (even under repeated cancel), raises `CancelledError`, `finally:` runs `relay.close_runtime()` off-loop (strictly AFTER startup finished, zero race, zero orphan thread), `CancelledError` propagates (even if `close_project_runtimes()` returns `False` or raises!).
          3. Cancel while wrapped app is serving OR during wrapped app's `lifespan.shutdown` cleanup OR while waiting for `lifespan.shutdown`: `self._application` receives `CancelledError` directly, `finally:` runs `relay.close_runtime()` off-loop (no bogus `shutdown.complete` sent to a cancelled server), `CancelledError` propagates.
          4. Cancel inside `relay.finish()` during `close_project_runtimes`: `_run_off_loop` finishes closing, `relay.closed` is already `True`, `finally:` does not double-close, `CancelledError` propagates.
          5. Normal startup/shutdown, non-lifespan wrapped app, wrapped app failure, `close_contextunity_runtimes()==False`, and late post-finish app errors retain 100% of existing ordering and `startup.failed`/`shutdown.failed` semantics.

      ---

      ### 2. Single Classification Owner for Tool Lookup/Input Validation vs Tool-Body Errors (`dispatcher.py` + `mcp_server.py` — closes R2-F2)
      - In `packages/django/src/contextunity/django/tools/dispatcher.py` (admitted via `acdd extend-scope` per #468 ONLY for this seam; keep all #456 contracts untouched):
        - Add one method on `ToolDispatcher`:
          ```python
          def prepare_async(
              self,
              tool_name: str,
              *,
              context: FederatedToolCallContext,
              arguments: Mapping[str, object] | None = None,
          ) -> Callable[[], Awaitable[ToolOutcome]]:
          ```
        - `prepare_async` calls `call, is_async = self._bind_call(tool_name, context, arguments)` ONCE (performing registry lookup -> `KeyError`, single-pass Pydantic `input_model.model_validate` -> `ValidationError`, and missing-implementation / reserved-`"ctx"` check -> `TypeError`), and returns an async closure `run() -> ToolOutcome` that executes `raw = call() if is_async else await sync_to_async(call, thread_sensitive=True)()` and `return _validate_outcome(tool_name, await await_object(raw))`.
        - Simplify `invoke_outcome_async` to `return await self.prepare_async(tool_name, context=context, arguments=arguments)()`. Leave `invoke_outcome_sync`, `invoke_async`, `invoke_sync`, `ToolOutcome`, `__init__`, and `__all__` unchanged.
      - In `packages/django/src/contextunity/django/tools/mcp_server.py:_handle_tool_call`:
        - DELETE the duplicate `self._registry.get_entry(name)` and `input_model.model_validate(dict(arguments))` block (lines 259-267).
        - Call `invoke = self._dispatcher.prepare_async(name, context=self._build_context(name), arguments=arguments)` inside `try ... except (KeyError, ValidationError) as error: return _jsonrpc_error(msg_id, _JSONRPC_INVALID_PARAMS, str(error))`.
        - Outside that `try`, call `return _format_tool_result(msg_id, await invoke())`.
        - Result: registry lookup and Pydantic input validation run **EXACTLY ONCE** per `tools/call`; unknown tool / invalid input map to `-32602`; reserved `"ctx"` `TypeError` and ALL tool-body exceptions (including `KeyError` and `ValidationError` raised inside the tool body) flow to `handle_message_async` -> logged + redacted `-32603`.

      ---

      ### 3. Detach Only Untrusted Callback Results; Do Not Re-Validate `ToolOutcome` (`mcp_server.py` — closes R2-F3)
      - Simplify `_jsonrpc_result(msg_id: JsonRpcId, result: dict[str, object]) -> dict[str, object]` to return `{"jsonrpc": "2.0", "id": msg_id, "result": result}` directly (zero `json.dumps` / `json_loads`).
      - Keep `_format_tool_result(msg_id: JsonRpcId, outcome: ToolOutcome)` wrapping `{"content": [{"type": "text", "text": outcome.json_text}], "structuredContent": outcome.to_dict(), "isError": not outcome.ok}` via `_jsonrpc_result` (honoring #456 item 3 with zero redundant JSON dump/parse passes in `mcp_server.py`).
      - Move strict-JSON validation and snapshot detachment to `_run_callback` (the sole untrusted callback boundary for `list_resources`, `read_resource`, `list_prompts`, `get_prompt`):
        - Keep `if not is_json_dict(result): raise ValueError("MCP callback must return a JSON object")`.
        - Detach right there: `detached = json_loads(json.dumps(result, ensure_ascii=False, allow_nan=False))`; verify `is_object_dict(detached)` (else `ValueError`), and return `detached`. This rejects lone surrogates, deep nesting, reference cycles, and post-return `call_soon` mutations at the callback boundary without touching `tools/call` or `initialize`/`ping`/`tools/list`.

      ---

      ### 4. Bounded Raw-Byte HTTP/ASGI Framing & Exact `Content-Length` Grammar (`mcp_server.py` — closes R2-F4, R2-F6, R2-F9)
      - Reject boolean `max_body_bytes` as well as `< 1`: `if isinstance(max_body_bytes, bool) or max_body_bytes < 1: raise ValueError("max_body_bytes must be at least 1.")`.
      - Replace `_reject_content_length` with single-source `_parse_content_length(values: Sequence[str], max_body_bytes: int) -> tuple[int | None, tuple[int, dict[str, object]] | None]`:
        - Empty `values` -> `(None, None)`.
        - For each header value, strip HTTP OWS (`raw.strip(" \t")`), require `value.isascii() and value.isdigit()` (else `400` `"Invalid Content-Length."`), and normalize leading zeros via `value.lstrip("0") or "0"`.
        - More than one distinct normalized digit string -> `400` `"Invalid Content-Length."`.
        - Compare the single significant-digit string `digits` against `limit_digits = str(max_body_bytes)` WITHOUT calling `int()` first: if `len(digits) > len(limit_digits) or (len(digits) == len(limit_digits) and digits > limit_digits)` -> `(None, (413, _oversized_error(max_body_bytes)))`.
        - Otherwise `digits` has `<= len(limit_digits)` digits, so `return int(digits), None` is safe from big-int DoS and accepts arbitrarily zero-padded in-limit values (e.g. `"0" * 5000 + "2"` -> `2`, `"0" * 5000` -> `0`).
      - Define closed enum `class _ReadAbort(Enum): TOO_LARGE = "too_large"; DISCONNECTED = "disconnected"; INCOMPLETE = "incomplete"`.
      - Update `_read_asgi_body(receive: ASGIReceiveCallable, max_body_bytes: int, expected_length: int | None = None) -> bytes | _ReadAbort`:
        - Read `message = await receive()`. If `message["type"] != "http.request"` (including `"http.disconnect"` before `more_body=False`): return `_ReadAbort.DISCONNECTED` immediately (never parse or dispatch).
        - Read `chunk = message.get("body", b"")`.
        - Check BEFORE extending `chunks`: `if len(chunk) > max_body_bytes - len(chunks): return _ReadAbort.TOO_LARGE` (zero allocation/copy of an oversize chunk; never call `receive()` again).
        - If `expected_length is not None and len(chunk) > expected_length - len(chunks): return _ReadAbort.INCOMPLETE` (do not misclassify a `Content-Length` mismatch below `max_body_bytes` as 413, and do not buffer past declared length).
        - If `not message.get("more_body", False)`: finalize `body = chunk if not chunks else bytes(chunks + chunk)` (avoid extra copy on single-chunk requests; or `chunks += chunk; body = bytes(chunks)` when multi-chunk). If `expected_length is not None and len(body) != expected_length`: return `_ReadAbort.INCOMPLETE`. Return `body`.
        - Else: `chunks += chunk`.
      - In `as_asgi_app`:
        - Parse `content_length, refused = _parse_content_length([v.decode("latin-1") for k, v in scope["headers"] if k.lower() == b"content-length"], limit)`.
        - If `refused is not None`: `await _send_asgi_json(send, *refused); return`.
        - `body = await _read_asgi_body(receive, limit, expected_length=content_length)`.
        - If `body is _ReadAbort.DISCONNECTED`: `return` (client already gone; do NOT send, parse, or dispatch).
        - If `body is _ReadAbort.TOO_LARGE`: `await _send_asgi_json(send, 413, _oversized_error(limit)); return`.
        - If `body is _ReadAbort.INCOMPLETE`: `await _send_asgi_json(send, 400, _jsonrpc_error(None, _JSONRPC_INVALID_REQUEST, "Incomplete request body.")); return`.
      - In `_Handler.do_POST` (`ThreadingHTTPServer`):
        - If `self.headers.get_all("Transfer-Encoding")`: send `400` (`_jsonrpc_error(None, _JSONRPC_INVALID_REQUEST, "Transfer-Encoding is not supported.")`) and `return` (HTTP/1.0 server does not decode chunked encoding; prevents silent 0-byte read or smuggling).
        - Call `content_length, refused = _parse_content_length(self.headers.get_all("Content-Length", []), mcp_server._max_body_bytes)` — pass the validated `int` directly (DELETE the second `int(lengths[0])` call!).
        - If `refused is not None`: `self._send_json(*refused); return`.
        - Read `expected = 0 if content_length is None else content_length`; `raw_body = self.rfile.read(expected) if expected else b""`.
        - If `len(raw_body) != expected`: set `self.close_connection = True`, send `400` (`"Incomplete request body."`) inside `with suppress(OSError):` (handles both half-closed and fully-closed sockets cleanly without thread tracebacks), and `return` WITHOUT parsing or dispatching!

      ---

      ### 5. Raw-Byte Stdio Framing Without `surrogateescape` Amplification (`mcp_server.py` — closes R2-F7)
      - DELETE `stdin.reconfigure(errors="surrogateescape")` in `serve_stdio` (never mutate caller's `TextIOWrapper`, and never count escaped bytes as 3 UTF-8 bytes via `surrogatepass`).
      - Replace `_read_stdio_lines` with ONE shared generic line reader `_read_bounded_lines[T: (bytes, str)](readline: Callable[[int], T], nl: T, crlf: T, limit: int) -> Iterator[T | None]` (`size = limit + 2`):
        - `if chunk.endswith(nl): yield chunk[:-2] if chunk.endswith(crlf) else chunk[:-1]`
        - `elif len(chunk) < size: yield chunk` (EOF without trailing newline)
        - `else:` drain `while chunk and not chunk.endswith(nl): chunk = readline(size)` and `yield None` (strictly oversize; never strips a non-CRLF trailing `\r`).
      - Add `_read_stdio_frames(stdin: TextIO, max_body_bytes: int) -> Iterator[bytes | str | None]`:
        - If `isinstance(stdin, TextIOWrapper)`: read raw bytes directly via `_read_bounded_lines(stdin.buffer.readline, b"\n", b"\r\n", max_body_bytes)` and `yield raw if raw is not None and len(raw) <= max_body_bytes else None`. (Measures exact wire bytes before decoding: `b"\xff\n"` at limit 1 -> `len == 1 <= 1` -> `_decode_jsonrpc_body(b"\xff")` -> `-32700`; `b"\xff\xff\n"` at limit 1 -> `None` -> `-32600`.)
        - Else (pure-text `TextIO` like `io.StringIO` or `Mock(wraps=io.StringIO(...))`): read via `_read_bounded_lines(stdin.readline, "\n", "\r\n", max_body_bytes)`; reject `text is None or len(text) > max_body_bytes` as `None` without encoding; else encode with `text.encode("utf-8", "surrogateescape")` (so surrogate-escaped bytes count 1:1, normal UTF-8 counts exact bytes), catching `UnicodeEncodeError` (non-escape lone surrogate within char limit) to yield `text` for `_decode_jsonrpc_body` (`-32700`), else yield `encoded if len(encoded) <= max_body_bytes else None`.
      - In `serve_stdio`: iterate `for frame in _read_stdio_frames(stdin, self._max_body_bytes):`, skip `frame is not None and not frame.strip()` (works identically for `bytes` and `str`), and pass `frame` directly to `_decode_jsonrpc_body(frame)` (which already accepts `bytes | str` and preserves `test_mcp_security_and_contracts.py` byte-for-byte).

      ---

      ### 6. Uniform Raw-Byte Budget Across CLI Inline, Stdin, and File Inputs (`packages/django/src/contextunity/django/tools/cli.py` — closes R2-F5)
      - Validate `if isinstance(max_bytes, bool) or max_bytes < 1: raise ValueError("max_bytes must be at least 1.")`.
      - Enforce the exact UTF-8 byte budget `max_bytes` at EVERY input seam with zero full-input copy on oversize:
        1. **Shared binary bounded reader `_read_bounded_bytes(stream: BufferedIOBase, max_bytes: int) -> bytes`**: loop reading `limit - len(chunks)` (`limit = max_bytes + 1`) until EOF or `len(chunks) >= limit`; if `len(chunks) > max_bytes`, raise `ValueError(f"Tool arguments exceed {max_bytes} bytes.")`; return `bytes(chunks)`.
        2. **Inline `json_text` (`json_text is not None and json_text != "-"`)**: `_check_inline_budget(text: str, max_bytes: int) -> str`:
           - First `if len(text) > max_bytes: raise ValueError(...)` (0 bytes allocated for oversized inline text).
           - `if text.isascii(): return text` (0 bytes allocated for valid ASCII inline JSON).
           - Else step through slices of size `min(max(max_bytes // 4, 1), 4096)` summing `len(slice.encode("utf-8"))` and raising `ValueError(...)` immediately once `total > max_bytes` (bounds peak allocation even on multi-byte Unicode and fails closed on lone surrogates via `UnicodeEncodeError`, a `ValueError` subclass).
        3. **Stdin (`json_text == "-"`)**:
           - If `isinstance(stream, TextIOWrapper)`: read raw bytes directly via `_read_bounded_bytes(stream.buffer, max_bytes).decode("utf-8")` (strictly capped at `max_bytes + 1` raw bytes, never characters!).
           - Else (pure-text `TextIO` like `io.StringIO`): `_read_bounded_text(stream, max_bytes)` loops reading `piece = stream.read(max(1, (max_bytes + 1 - total) // 4))`, accumulating `total += len(piece.encode("utf-8"))` and raising `ValueError(...)` as soon as `total > max_bytes` (never reads `4 * max_bytes` bytes on 4-byte emoji streams; worst-case read is `max_bytes + 4` bytes and `O(log max_bytes)` calls on ASCII).
        4. **File (`file_path is not None`)**:
           - `with Path(file_path).open("rb") as file:`:
             - Call `info = os.fstat(file.fileno())` (zero TOCTOU between stat and read, respects file permissions first).
             - If `stat.S_ISREG(info.st_mode) and info.st_size > max_bytes`: immediately `raise ValueError(f"Tool arguments exceed {max_bytes} bytes.")` (0 bytes read!).
             - Retain `text = _read_bounded_bytes(file, max_bytes).decode("utf-8")` for non-regular streams (FIFOs, pipes, `/dev/zero`), `/proc` pseudo-files, or concurrently growing regular files.
        5. Keep `parsed: object = json.loads(text)` (do NOT switch to `json_loads`; preserves out-of-scope `test_tools_cli.py:80` `json.JSONDecodeError` per Global Negative Boundaries and #327 item 4) and `is_object_dict(parsed)` check.

      ---

      ### 7. Exact Cache Key & Transition Contract (`packages/django/src/contextunity/django/client.py` + `packages/django/README.md` — closes R2-F8)
      - DELETE the unused `resolve_manifest_path` import from `client.py`.
      - Key `_PREPARED: dict[tuple[str, str | None, str], PreparedProject]` by `(manifest_env, resolved_base_dir, router_url)` where:
        - `manifest_env = (get_env("CU_MANIFEST_PATH", "") or "").strip()` (raw configured `CU_MANIFEST_PATH`, so changing `CU_MANIFEST_PATH` even to an alias/symlink resolving to the same file ALWAYS invalidates the cache, matching #327, `pre_task_slice`, and README).
        - `base_dir = configured_base_dir()` (signature and semantics unchanged: `None` when `CU_MANIFEST_PATH` is set or settings lack `BASE_DIR`).
        - `resolved_base_dir = str(Path(base_dir).expanduser().resolve()) if base_dir is not None else None` (matches `pre_task_slice` `"resolved BASE_DIR"` and `preparation.py:79`; `str` vs `Path` / `..` resolving to the same `BASE_DIR` share one key).
        - `router_url = get_core_config().router_url`.
      - Inside `with _CACHE_LOCK:` in `get_prepared_project()`:
        - Compute `key = (manifest_env, resolved_base_dir, router_url)`.
        - If `(project := _PREPARED.get(key)) is not None`: return `project`.
        - **Evict FIRST**: `_PREPARED.clear()` BEFORE calling `project = prepare_project(base_dir=base_dir)` — so a failing intervening configuration immediately invalidates any prior cached entry and never caches the error (switching back reloads fresh).
        - Store `_PREPARED[key] = project` and return `project` (lookup key and store key are identical).
      - Update `get_prepared_project` docstring in `client.py` and tighten 1 phrase in `packages/django/README.md` lines 61-63 (`"a change of CU_MANIFEST_PATH, resolved BASE_DIR (when CU_MANIFEST_PATH is unset), or the Router URL"`) so code, docstring, slice, and README match verbatim.

      ---

      ### 8. Compact Folded Proofs, Budget Discipline & Self-Mutation Checklist
      - **Budget target**: Stay comfortably inside Coordinator #468 cap `approved_max_net_loc = 560` (aim <= 545 net LOC total: ~265 prod + 7 README + ~270 tests; zero `BUDGET_OVERRIDE`, zero `Any`/`cast()`/`# type: ignore`, zero `asyncio.sleep` loops, zero wall-clock asserts). Fold every new proof into existing tests/matrices rather than spawning standalone per-finding test functions:
        1. `test_lifecycle.py`:
           - Update `_Host.prepare` to match `prepare_project(*, base_dir, manifest_path="")` (computing resolved manifest path when `manifest_path == ""`).
           - In `test_asgi_lifespan_propagates_late_errors_and_cancellation`: assert runtime closure (`"close"` in `host.log`, NOT `host.log[-1] == startup.complete`) across (a) cancel while serving, (b) cancel while wrapped app received `lifespan.shutdown` and cleanup is pending (with `host.closed=False` proving `CancelledError` wins and `"close"` ran!), and (c) double-cancel racing `start_project_runtime` held on a `threading.Event` (proving wrapper waits for startup thread to finish, then runs `"close"` strictly after `_START`, then raises `CancelledError`, with `asyncio.all_tasks() == {asyncio.current_task()}`).
           - In `test_client_loads_the_manifest_once_per_configuration`: cover (a) `BASE_DIR` as `str` vs `Path` / `..` resolving to same dir hits cache (no extra load), (b) changing `CU_MANIFEST_PATH` to an alias resolving to the same file invalidates and reloads, (c) failing intervening config evicts the prior entry so switching back reloads.
        2. `test_dispatcher_async_and_lifespan.py`:
           - R2-F2 + R2-F3: register/reuse a tool with a Pydantic `model_validator` that counts validations and fails if invoked > 1 time; call it through `McpJsonRpcServer.handle_message_async` while spying on `mcp_server.json_loads` and `mcp_server.json.dumps`; assert validator count == 1 (succeeds!), `mcp_server.json_loads` call count == 0, `mcp_server.json.dumps` call count == 0, while invalid args still give `-32602`, unknown tool gives `-32602`, and tool-body `ValidationError`/`KeyError` still give redacted `-32603` (and `resources/list` callback still rejects lone surrogate + post-return `call_soon` mutation).
           - R2-F4 + R2-F6 + R2-F7 + R2-F9 in `test_request_size_is_bounded`:
             - Zero-padded `Content-Length`: `b"0" * 5000 + b"%d" % len(_PING)` -> `200` on BOTH HTTP & ASGI; `b"0" * 5000` -> `400` `_NOT_JSON`.
             - Bounded ASGI memory (`tracemalloc`): preallocated 262,144-byte chunk at `max_body_bytes=1024` returns `413` with peak delta < 32,768 bytes and does not read `_UNREAD`.
             - Stdio raw bytes (`TextIOWrapper(BytesIO(...), encoding="utf-8")`): at `max_body_bytes=1`, `b"\xff\n"` -> `-32700` (parse error), `b"\xff\xff\n"` -> `-32600` (oversize), followed by valid recovery frame on larger limit.
             - Interrupted/incomplete bodies (0 tool dispatches!): ASGI partial valid notification (`more_body=True`) + `http.disconnect` (no `send`, `_calls == []`), ASGI `Content-Length` mismatch (`400`, `_calls == []`), HTTP truncated body (`Content-Length` > bytes sent before `SHUT_WR`, `400`, `_calls == []`), and HTTP `Transfer-Encoding: chunked` (`400`, `_calls == []`).
           - R2-F5 in `test_cli_arguments_are_bounded(tmp_path)`:
             - Real `tmp_path` regular file > `max_bytes` -> `ValueError` with **0 `read()` calls** (proves `os.fstat` preflight!).
             - Real `tmp_path` file with `os.fstat` reporting `st_size=0` (or `os.pipe()` via `/dev/fd`) -> `ValueError` stopping at `<= max_bytes + 1` bytes (proves retained bounded read!).
             - Real `TextIOWrapper(BytesIO(("😀" * 50).encode()), encoding="utf-8")` AND `io.StringIO("😀" * 50)` at `max_bytes=10` -> `ValueError`, `buffer` consumed `<= 11` bytes and `StringIO.tell() <= 4` chars (proves UTF-8 byte cap, not char cap!).
             - Inline `"x" * 200_000` at `max_bytes=10` -> `ValueError` with `tracemalloc` peak < 32,768 bytes; malformed in-limit JSON (`"{bad"`) via inline/stdin/file still raises `json.JSONDecodeError`; bool `max_bytes=True` / `max_body_bytes=True` rejected with `ValueError`.
      - **Verification & Isolated Self-Mutation Checklist Before Submitting `build`**:
        - Run sequentially (short RAM) with `--db /tmp/acdd-wave0-p310-django-asgi-wsgi-lifespan-and-bounded-reads.sqlite`: focused `pytest` (`packages/django/tests`, `tests/integration_inproc/core/test_django_sdk_client_inproc.py`, `tests/integration_inproc/core/test_django_sync_client_inproc.py`, `tests/test_architecture_conformance.py -k "not test_acdd_workflow_validates_cleanly"`), `ruff check packages/django/src packages/django/tests`, `basedpyright --project pyrightconfig.json --warnings packages/django`, `acdd --db <db> delta`, `acdd --db <db> lint packages/django --categories all --changed` (0 errors, 0 hits on `AUDIT-DJANGO-NO-DISCARDED-RUNTIME-SHUTDOWN`, 0 clones, 0 new dead tails), and `acdd verify django-asgi-wsgi-lifespan-and-bounded-reads.build --run wave0-p310 --db <db>`.
        - Copy-aside self-mutation proofs (restoring with SHA-256 verification) killing EVERY fix: (1) drop `finally:` runtime close or replace `_run_off_loop` with plain `asyncio.to_thread` in `asgi.py`, (2) re-add duplicate `input_model.model_validate` in `mcp_server.py`, (3) re-add `json_loads(json.dumps(...))` in `_jsonrpc_result` OR remove detach in `_run_callback`, (4) append chunk before cap check in `_read_asgi_body`, (5) drop `os.fstat` preflight OR drop `_read_bounded_bytes` limit OR revert stdin to `stream.read(max_bytes + 1)` OR drop `len(text) > max_bytes` in `cli.py`, (6) revert `_parse_content_length` to `len(value) > 18`, (7) revert stdio to `surrogatepass` byte counting, (8) drop `_PREPARED.clear()` before `prepare_project` OR key by resolved `manifest_path` in `client.py`, (9) break on `http.disconnect` instead of returning `_ReadAbort.DISCONNECTED` OR drop `len(raw_body) != expected` check in `mcp_server.py`.
    - '{"approved_max_net_loc":720,"reason":"Coordinator decision, supersedes #468 for the number only. 720 is twice the blueprint budget and the limit of coordinator authority; anything above goes to the operator. The simplifications the builder proposed as option B (plain refusal value instead of _ReadAbort, inline text checked through the stdin text reader) and the listed deviations from the text of #469 are accepted provided behavior and proofs are unchanged. No proof, fix or guard may be dropped to reach the number."}'
    - 'Coordinator constraint for the round-3 rearchitect (#476). Cap stays 720 net LOC (#473): it is twice the blueprint budget, so the fixes must be paid for by reuse and deletion. If you find this cannot be met honestly, state the smallest number and why, so the operator can decide. Direction: (1) callback results should use the single-pass materializer that #456 already owns in dispatcher.py, executed where the callback runs, instead of a second strict-JSON path; (2) dispatcher.py may classify unknown tool, rejected input and body failure at its own seam, with no second lookup in MCP; the #468 scope extension covers this and the #456 behavior stays; (3) a stream that has a binary buffer is read through it, with no type-based branch that can send a raw stream to the text path; (4) cache publication must be tied to the configuration observed before and after preparation, without a Core change; (5) server cancellation must win over whatever the wrapped app returns; (6) allocation proof must be structural, not a process-wide measurement. The task is at 3/5 review cycles: re-audit every changed production file against the slice and the three findings posts (#463, #467, #476), and settle neighbouring cases in the same pass.'
    - |-
      P-310 Task 3 Rearchitect Recovery Decisions (Round 3 — enforces Coordinator #477, settles all 6 defect classes in #476 R3-F1..R3-F6 plus neighbouring seams across all 9 admitted paths, preserves #456 Task 2 contracts, #327 item 3, P-310 AC, AUD-002 U2-043/U2-049, INV-DJANGO-ASYNC-SAFE-DISPATCH, INV-DJANGO-HONEST-LIFESPAN-AND-OUTCOMES, INV-TYPE-BOUNDARIES-STRICT-SEAMS, and INV-SINGLE-OWNER; zero packages/core edits, zero out-of-scope edits):

      ### Explicit Supersession of Earlier Decisions
      - **#477 (Coordinator Round-3 constraint)**: ENFORCED IN FULL across all 6 directions, plus honest budget escalation below (active cap remains 720 from #473 until operator decides).
      - **#473 (Coordinator cap 720 + option B simplifications)**: Option B simplifications (`_Refusal` tuple instead of `_ReadAbort`; inline text via `len(json_text) > max_bytes` + `_read_bounded(StringIO(json_text), max_bytes)`) REMAIN ACCEPTED. The `720` cap stays binding unless operator approves the smallest honest cap below (`840`).
      - **#469 (Task 3 Round-2 rearchitect by `p310-architect-3`)**:
        - **Section 1 (`asgi.py`)**: AMENDED — retain `_run_off_loop` (`asyncio.wait([future])`) and single idempotent `_LifespanRelay.close_runtime()`; ADD server-cancellation dominance (`raise_if_cancelled()`) and post-`finished` guard in `send()` (Section 1 below).
        - **Section 2 (`dispatcher.py` + `mcp_server.py`)**: SUPERSEDED — replace exception-raising `prepare_async` and R3's second `name in self._registry` check with `ToolCallRejection` classified directly at `ToolDispatcher._bind_call`, plus shared `invoke_and_snapshot` (Section 2 below).
        - **Section 3 (`mcp_server.py`)**: SUPERSEDED — delete `mcp_server.py`'s separate `is_json_dict` + `json_loads(json.dumps(...))` callback path; delegate `_run_callback` to `dispatcher.py`'s single-pass `snapshot_json_object` run on the producing thread/loop via `invoke_and_snapshot` (Section 3 below).
        - **Section 4 (`mcp_server.py` HTTP/ASGI framing)**: PRESERVED (with #473 option B `_Refusal`).
        - **Sections 5 & 6 (`mcp_server.py` stdio & `cli.py`)**: AMENDED — replace `isinstance(buffer, BufferedIOBase)` with protocol-based binary-buffer detection (`not isinstance(buffer, TextIOBase)` + `runtime_checkable` `Protocol`) so unbuffered `RawIOBase`/`FileIO` and duck-typed binary buffers read raw bytes directly (Section 4 below).
        - **Section 7 (`client.py` + `README.md`)**: AMENDED — add coherent `_config_snapshot()`, bind `prepare_project` via `manifest_path=expected_manifest or ""`, enforce the before/after + result-coherence publication fence, and narrow `get_prepared_project` to private `_get_prepared_project` (Section 5 below).
        - **Section 8 (Tests & verification)**: SUPERSEDED by Sections 6 and 8 below (replacing `tracemalloc` / `_small_peak` with structural `_LargeBytes`/`_LargeStr` proofs and independent stdio proofs).
      - **#468 (Scope extension for `dispatcher.py`)**: PRESERVED (`dispatcher.py` is admitted strictly for single-owner lookup/input classification and sharing its existing #456 single-pass materializer/off-loop snapshotter).
      - **#456 (Task 2 `dispatcher.py` / `ToolOutcome` / `_format_tool_result` contract)**: PRESERVED IN FULL (`stateful=True` refusal in `ToolDispatcher.__init__`, frozen single-field `ToolOutcome(json_text: StrictStr)`, exact `KeyError`/`ValidationError`/`TypeError`/`ValueError` contracts on `invoke_outcome_async`, `invoke_outcome_sync`, `invoke_async`, `invoke_sync`, zero re-validation of `ToolOutcome` in `_format_tool_result`).
      - **#327 (Blueprint item 3) & `pre_task_slice`**: PRESERVED IN FULL.

      ### Full Production Re-Audit & Finding Disposition (#463, #467, #476)
      - `wsgi.py` and `README.md`: Audited clean against slice and #463/#467/#476; no edits needed.
      - `asgi.py`: Closes **R3-F1** (`lossy_state_model`) + neighbouring bug where a wrapped app sending `lifespan.startup.complete` after `lifespan.startup.failed` bypassed `self.finished`.
      - `dispatcher.py` + `mcp_server.py`: Closes **R3-F2** (`split_owner`, zero second registry lookup) and **R3-F3** (`lossy_state_model`, single-pass actual-entry callback snapshot executed on the producing thread/loop, plus same cross-thread snapshot protection for sync tools).
      - `cli.py` + `mcp_server.py`: Closes **R3-F4** (`spec_boundary_mismatch`, unbuffered `FileIO`/raw binary buffers never sent to text fallback).
      - `client.py`: Closes **R3-F5** (`non_atomic_mutation`, stale-publication fence across A->B and A->B->A config races on `CU_MANIFEST_PATH`, `BASE_DIR`, and `router_url`, plus clearing `dead_tails.unused_public_api` on `get_prepared_project`).
      - `test_dispatcher_async_and_lifespan.py` + `test_lifecycle.py`: Closes **R3-F6** (`isolated_bug`, structural check-before-copy proofs passing cold/isolated without `tracemalloc`, independent stdio proof, and matrix rows for R3-F1..R3-F5).

      ---

      ### 1. Server-Cancellation Dominance & Post-Finish Guard (`packages/django/src/contextunity/django/asgi.py` — closes R3-F1)
      - In `_LifespanRelay.__init__`: capture `self._task = asyncio.current_task()` and `self._cancels = self._task.cancelling() if self._task is not None else 0`.
      - Add one helper on `_LifespanRelay`:
        ```python
        def raise_if_cancelled(self) -> None:
            if self._task is not None and self._task.cancelling() > self._cancels:
                raise asyncio.CancelledError
        ```
        Do NOT use a sticky boolean set inside `receive()`: checking `self._task.cancelling() > self._cancels` distinguishes real server cancellation (which `asyncio.timeout` / `wait_for` leaves intact) from an app's own internal `asyncio.timeout` (which `uncancel()`s back to `self._cancels`).
      - Enforce `raise_if_cancelled()` at every relay and exit boundary:
        1. `_LifespanRelay.receive`: call `self.raise_if_cancelled()` at the top before `self._receive()`.
        2. `_LifespanRelay.send`: call `self.raise_if_cancelled()` first, then `if self.finished: return` (prevents a buggy wrapped app from emitting `lifespan.startup.complete` after `lifespan.startup.failed`).
        3. `_LifespanRelay.finish`: call `self.raise_if_cancelled()` right after `close_error = await self.close_runtime()`, before sending any terminal event.
        4. `ContextUnityASGILifespan.__call__`:
           - In `except Exception as exc:` around `await self._application(...)`: call `relay.raise_if_cancelled()` FIRST (before `if relay.finished: raise` and before building `error`), so server cancellation wins even if the wrapped app caught `CancelledError` and raised an `Exception`.
           - Immediately after the `try ... except Exception:` block around `await self._application(...)` (before `if relay.finished:`): call `relay.raise_if_cancelled()`, so server cancellation wins even if the wrapped app caught `CancelledError` and returned normally (with or without a queued `lifespan.shutdown` event — never falls through to `await receive()` or `relay.finish()`).
           - Keep `finally: _ = await relay.close_runtime()` (closes once off-loop via `_run_off_loop`; failed close during cancellation is logged and never replaces `CancelledError`).
        5. In `_run_off_loop`: guard `if not future.cancelled() and (error := future.exception()) is not None:`.

      ---

      ### 2. Single Classification Owner for Tool Lookup, Input Validation & Body Errors (`dispatcher.py` + `mcp_server.py` — closes R3-F2)
      - In `packages/django/src/contextunity/django/tools/dispatcher.py`:
        - Add frozen `dataclass(frozen=True, slots=True)` `ToolCallRejection` with single field `error: KeyError | ValidationError`.
        - Update `ToolDispatcher._bind_call(...) -> tuple[Callable[[], object], bool] | ToolCallRejection`:
          - Wrap ONLY `entry = self._registry.get_entry(tool_name)` in `try ... except KeyError as error: return ToolCallRejection(error)`.
          - Keep `if implementation is None: raise TypeError(...)` unchanged.
          - Wrap ONLY `call_args = self._prepare_arguments(entry, {} if arguments is None else arguments)` in `try ... except ValidationError as error: return ToolCallRejection(error)`. Any non-`ValidationError` raised by a custom Pydantic `model_validator` (e.g. `KeyError("secret")`) is NOT caught and propagates as an internal error.
          - Keep reserved `"ctx"` `TypeError` and `ctx` parameter injection unchanged.
        - Update `ToolDispatcher.prepare_async(...) -> Callable[[], Awaitable[ToolOutcome]] | ToolCallRejection`:
          - Call `bound = self._bind_call(tool_name, context, arguments)` ONCE; if `isinstance(bound, ToolCallRejection): return bound`.
          - Otherwise return `async def run() -> ToolOutcome: return await invoke_and_snapshot(call, is_async=is_async, snapshot=lambda raw: _validate_outcome(tool_name, raw))`.
        - Update `invoke_outcome_async` and `invoke_outcome_sync` to re-raise `prepared.error` / `bound.error` when `isinstance(..., ToolCallRejection)`, preserving 100% of #456 public exception contracts on `invoke_outcome_async`, `invoke_outcome_sync`, `invoke_async`, and `invoke_sync`.
        - Export `["ToolCallRejection", "ToolDispatcher", "ToolOutcome", "invoke_and_snapshot", "snapshot_json_object"]` in `dispatcher.__all__` (all 5 have cross-module production callers in `mcp_server.py` and/or `cu_tools.py`).
      - In `packages/django/src/contextunity/django/tools/mcp_server.py:_handle_tool_call`:
        - DELETE `try ... except (KeyError, ValidationError)` and `if isinstance(error, KeyError) and name in self._registry: raise`.
        - Call `prepared = self._dispatcher.prepare_async(name, context=self._build_context(name), arguments=arguments)`; if `isinstance(prepared, ToolCallRejection): return _jsonrpc_error(msg_id, _JSONRPC_INVALID_PARAMS, str(prepared.error))`; else `return _format_tool_result(msg_id, await prepared())`.
        - Result: `_handle_tool_call` never touches `self._registry`; `get_entry` runs exactly once and `__contains__` runs zero times across every `tools/call` outcome.

      ---

      ### 3. Single-Pass Callback Materializer Executed Where the Callback Runs (`dispatcher.py` + `mcp_server.py` — closes R3-F3)
      - In `packages/django/src/contextunity/django/tools/dispatcher.py`:
        - Factor `snapshot_json_object(value: object) -> tuple[dict[str, object], str]` out of `_normalize_outcome_json`:
          - Require `is_object_mapping(value)` (else `ValueError("Payload must be a JSON object")`).
          - Run `_materialize_mapping(value, {id(value)})` ONCE (unbound `dict.items` / `list.copy` / `str.__str__` / `int.__int__` / `float.__float__` + cycle guard), validate `is_json_dict(materialized)`, encode `encoded = json.dumps(materialized, ensure_ascii=False, allow_nan=False)`, round-trip `_ = json_loads(encoded)`, map `(RecursionError, ValidationError)` -> `ValueError("Payload is not valid JSON") from None`, and return `(materialized, encoded)`.
          - Keep `_normalize_outcome_json` decoding `str` inputs via `json_loads(str.__str__(value))` (catching `ValidationError` -> `ValueError`), delegating to `snapshot_json_object(source)`, and enforcing `isinstance(envelope.get("ok"), bool)`.
        - Add one shared off-loop execution + snapshot helper (verified 0 errors/warnings under strict `basedpyright --warnings`):
          ```python
          @dataclass(frozen=True, slots=True)
          class _Done[T]:
              value: T

          async def invoke_and_snapshot[T](
              call: Callable[[], object],
              *,
              is_async: bool,
              snapshot: Callable[[object], T],
          ) -> T:
              if is_async:
                  return snapshot(await await_object(call()))

              def run_sync() -> _Done[T] | Awaitable[object]:
                  raw = call()
                  return raw if inspect.isawaitable(raw) else _Done(snapshot(raw))

              result = await sync_to_async(run_sync, thread_sensitive=True)()
              return result.value if isinstance(result, _Done) else snapshot(await await_object(result))
          ```
          Sync tools AND sync callbacks returning plain/subclass dicts are snapshotted on the worker thread BEFORE returning across threads (immune to `loop.call_soon_threadsafe(reply.clear)`), while native async functions and sync callables returning awaitables (e.g. `run_awaitable`, `Mock(side_effect=async_fn)`) run on the event loop and snapshot immediately before any `call_soon`.
      - In `packages/django/src/contextunity/django/tools/mcp_server.py`:
        - DELETE unused `is_json_dict` and `await_object` imports.
        - Add `_snapshot_callback(raw: object) -> dict[str, object]`: require `is_object_dict(raw)` (rejects `str`, `None`, lists, non-dict mappings -> `ValueError("MCP callback must return a JSON object")`), return `snapshot_json_object(raw)[0]`.
        - Rewrite `_run_callback` to delegate directly to `invoke_and_snapshot(partial(callback, *args), is_async=inspect.iscoroutinefunction(callback), snapshot=_snapshot_callback)`.
        - Keep `_format_tool_result` and `_jsonrpc_result` wrapping already-detached `ToolOutcome` directly with zero extra `json.dumps`/`json_loads`.

      ---

      ### 4. Binary-Buffer Protocol Selection Across CLI & Stdio (`cli.py` + `mcp_server.py` — closes R3-F4)
      - DELETE `BufferedIOBase` imports from BOTH `cli.py` and `mcp_server.py` (no type-based branch that sends `RawIOBase`/`FileIO` or duck-typed binary buffers to the text path).
      - In `packages/django/src/contextunity/django/tools/cli.py`:
        - Import `TextIOBase` from `io` and `Protocol, runtime_checkable` from `typing`.
        - Define `runtime_checkable` `class _BoundedReader(Protocol): def read(self, size: int = ..., /) -> bytes | str: ...` and annotate `_read_bounded(stream: _BoundedReader, max_bytes: int) -> bytes`.
        - In `load_json_arguments` (`json_text == "-"`):
          `buffer: object = getattr(stream, "buffer", None)`
          `source = buffer if not isinstance(buffer, TextIOBase) and isinstance(buffer, _BoundedReader) else stream`
          `raw = _read_bounded(source, max_bytes)`
      - In `packages/django/src/contextunity/django/tools/mcp_server.py`:
        - Import `TextIOBase` from `io` and `Protocol, runtime_checkable` from `typing`.
        - Define `runtime_checkable` `class _BinaryLineReader(Protocol): def readline(self, size: int = ..., /) -> bytes: ...`.
        - In `_stdio_readline(stdin: TextIO)`:
          `buffer: object = getattr(stdin, "buffer", None)`
          `if not isinstance(buffer, TextIOBase) and isinstance(buffer, _BinaryLineReader): return buffer.readline`
        - **Typing note (verified under `basedpyright --warnings`)**: `not isinstance(buffer, TextIOBase)` MUST appear BEFORE `isinstance(buffer, _BinaryLineReader)` (and `_BoundedReader`) so BasedPyright does not flag protocol-overlap on `TextIOBase`.
        - Keep the pure-text fallback (`surrogateescape` -> `surrogatepass`) strictly for streams without a binary buffer (`StringIO`, `Mock(wraps=StringIO)`).

      ---

      ### 5. Coherent Configuration Snapshot & Stale-Publication Fence (`packages/django/src/contextunity/django/client.py` — closes R3-F5)
      - Zero `packages/core/**` edits.
      - Extract `_base_dir_for(manifest_env: str) -> str | Path | None` (reads `settings.BASE_DIR` using the already-sampled `manifest_env`; never re-reads `CU_MANIFEST_PATH`). Keep public `configured_base_dir()` delegating to `_base_dir_for((get_env("CU_MANIFEST_PATH", "") or "").strip())`.
      - Add `_config_snapshot() -> tuple[tuple[str, str | None, str], str | Path | None, str | None]` sampling ONCE:
        - `manifest_env = (get_env("CU_MANIFEST_PATH", "") or "").strip()`
        - `base_dir = _base_dir_for(manifest_env)`
        - `resolved_base = str(Path(base_dir).expanduser().resolve()) if base_dir is not None else None`
        - `expected_manifest = str(Path(manifest_env).expanduser().resolve()) if manifest_env else str((Path(base_dir).expanduser() / "contextunity.project.yaml").resolve()) if base_dir is not None else None`
        - `key = (manifest_env, resolved_base, get_core_config().router_url)`
        - Return `(key, base_dir, expected_manifest)`.
      - Rename `get_prepared_project` -> private `_get_prepared_project` and remove `"get_prepared_project"` from `client.__all__` (clears the `dead_tails.unused_public_api` warning noted in #476; keep `clear_prepared_project_cache`, `close_project_runtimes`, `configured_base_dir`, `contextunity_client`, `start_project_runtime` in `__all__` and update `clear_prepared_project_cache` docstring).
      - Inside `with _CACHE_LOCK:` in `_get_prepared_project()`:
        1. `key, base_dir, expected_manifest = _config_snapshot()`
        2. If `(project := _PREPARED.get(key)) is None`:
           - `_PREPARED.clear()`
           - `project = prepare_project(base_dir=base_dir, manifest_path=expected_manifest or "")` (binds Core `resolve_manifest_path` to the sampled snapshot when non-empty).
           - `after_key, _, after_expected = _config_snapshot()`
           - Publish `_PREPARED[key] = project` ONLY IF `after_key == key and after_expected == expected_manifest and project.manifest_path == expected_manifest and project.router_url == key[2]`.
        3. Return `project`.
      - Closes A->B drift, A->B->A drift on `CU_MANIFEST_PATH` / `BASE_DIR` / `router_url`, and symlink-target retargeting without modifying Core.

      ---

      ### 6. Structural Allocation Proofs & Folded Matrix Coverage (`test_lifecycle.py` & `test_dispatcher_async_and_lifespan.py` — closes R3-F6 & proves R3-F1..R3-F5)
      - **R3-F6 (`test_dispatcher_async_and_lifespan.py`)**:
        - DELETE `import tracemalloc`, unused `contextmanager`, and `_small_peak()`.
        - Define two tiny typed subclasses: `class _LargeBytes(bytes): def __len__(self) -> int: return 262_144` and `class _LargeStr(str): def __len__(self) -> int: return 200_000`.
        - Split `test_oversized_input_is_neither_copied_nor_mistaken_for_malformed` into TWO independent tests that pass cleanly in cold isolated pytest runs:
          1. `test_asgi_rejects_oversized_chunk_before_copying`: sends `_body(_LargeBytes(b"{}"), True)` + `_body(_UNREAD)` at `max_body_bytes=1024`; asserts `413` and `unread == 1` (if `_read_asgi_body` copies into `bytearray` before checking `len(chunk)`, CPython copies the 2-byte C buffer `b"{}"`, sees `len == 2 <= 1024`, reads `_UNREAD`, and returns `400` -> deterministic structural kill).
          2. `test_stdio_separates_byte_limits_from_malformed_utf8`: runs the `surrogateescape` / `surrogatepass` / raw-invalid-UTF-8 + valid next-frame recovery cases through `_serve_stdio`, completely independent of ASGI.
        - In `test_cli_arguments_are_bounded`: remove `_small_peak()` and assert `load(json_text=_LargeStr("{}"))` raises `ValueError("exceed 10 bytes")` (kills dropping `if len(json_text) > max_bytes:` before `StringIO`/`encode` structurally).
      - **R3-F1 (`test_lifecycle.py`)**:
        - Extend `_Host.run_asgi` and `test_asgi_lifespan_closes_the_runtime_once_when_cancelled` to test a wrapped app that catches `asyncio.CancelledError` while serving and: (a) returns with queued `lifespan.shutdown`, (b) returns with an EMPTY server event queue (must not hang on `receive()`), (c) calls `send({"type": "lifespan.shutdown.complete"})` (swallowing the `CancelledError` from `send` and returning), and (d) raises `ValueError("boom")`. Assert in all 4 cases: `CancelledError` propagates, `host.log.count("close") == 1`, `host.log[-1] == "close"` (zero terminal events), and `asyncio.all_tasks() == {asyncio.current_task()}`.
        - Add 1 row `"read startup.failed startup.complete"` to `test_asgi_lifespan_wraps_the_application` proving post-`finished` `startup.complete` is ignored.
      - **R3-F2 (`test_dispatcher_async_and_lifespan.py`)**:
        - In `test_rejected_calls` (covering unknown tool `-32602`, invalid args `-32602`, validator `KeyError("secret")` `-32603`, reserved `ctx` `-32603`) and `test_tool_results_are_not_encoded_or_parsed_again` (happy path): wrap `_REGISTRY.get_entry` and `_REGISTRY.__contains__` with `patch.object(..., wraps=...)` around `_SERVER.handle_message` / `handle_message_async`; assert `get_entry.call_count == 1` and `__contains__.call_count == 0`.
      - **R3-F3 (`test_dispatcher_async_and_lifespan.py`)**:
        - Add `_lying(dict, values=Mock(return_value=[[]]))({"resources": (1,)})` to `test_callback_errors_are_redacted` (covers all 4 callback methods + `tools/call` across HTTP, ASGI, stdio).
        - In `test_callbacks_run_on_the_right_side_of_the_event_loop`: make `off_loop` schedule `loop.call_soon_threadsafe(reply.clear)` before returning `reply` (covers all 4 callback methods; deterministically produces `{}` unless snapshotted on worker thread). Also add a sync tool scheduling `loop.call_soon_threadsafe(items.append, float("nan"))` in `test_transports_send_identical_strict_json` (or `test_tools_run_on_the_right_side_of_the_event_loop`).
      - **R3-F4 (`test_dispatcher_async_and_lifespan.py`)**:
        - In `_serve_stdio`: test THREE streams on every call — `Mock(wraps=io.StringIO(text))`, `io.TextIOWrapper(io.BytesIO(raw_bytes), encoding="utf-8")`, AND unbuffered `io.TextIOWrapper(io.FileIO(r, "rb"), encoding="utf-8")` via `os.pipe()` (writing `raw_bytes` to `w` and closing `w` before reading, closing wrapper in `with`) — asserting all 3 emit identical lines (proves `FileIO` exact byte limits, CRLF, malformed UTF-8 `-32700` + next-frame recovery, and oversize `-32600` across all stdio tests).
        - In `test_cli_arguments_are_bounded`: write `path.write_bytes(text.encode())`, add 11-raw-byte CRLF row `('{"a":"x"}\r\n', "exceed 10 bytes")`, and test `stdin` with `TextIOWrapper(BytesIO)`, `TextIOWrapper(FileIO(path, "rb"))` (asserting `FileIO.tell() <= 11`), AND `StringIO`.
      - **R3-F5 (`test_lifecycle.py`)**:
        - In `test_client_loads_the_manifest_once_per_configuration`: call public `client_module.contextunity_client(request=request)` in the `ThreadPoolExecutor(2)` barrier test (replacing removed public `get_prepared_project`), and add overlapping config-drift proofs during `prepare_project`: (a) A->B->A on `CU_MANIFEST_PATH` / `BASE_DIR` returning `b.yaml` refuses publication so next A lookup reloads `a.yaml` (plus verifying `manifest_path` binding), (b) A->B->A on `router_url` (`router:2` returned while reverted to `router:1`) refuses publication so next lookup reloads with `router:1`, and (c) A->B staying at B refuses publication so next B lookup reloads fresh.

      ---

      ### 7. Honest Budget Accounting & Operator Decision Needed (Per Coordinator #477)
      - Current candidate sits at **`717 / 720` net LOC** (`316` prod + `8` README + `393` tests), already heavily consolidated with zero bloated functions or dead helpers.
      - Even after maximum reuse and deletion (`-11` deleting `tracemalloc`/`_small_peak`, `-6` deleting duplicate MCP registry lookup, `is_json_dict`/`await_object` imports, and `get_prepared_project` export; sharing `snapshot_json_object` and `invoke_and_snapshot` from `dispatcher.py`), closing all 6 findings in #476 per #477 without dropping required proofs/guards (#473) or single-line packing honestly projects to **`~819` net LOC** (`~376` prod + `8` README + `~435` tests):
        - Production delta (`~+60`): `asgi.py` `+10`, `client.py` `+9`, `cli.py` `+5`, `dispatcher.py` `+31`, `mcp_server.py` `+5`.
        - Test delta (`~+42`): `test_lifecycle.py` `+26`, `test_dispatcher_async_and_lifespan.py` `+16` (after `-11` deletion).
      - **`720` net LOC CANNOT be met honestly.**
      - **Smallest honest cap for operator approval**: **`840` net LOC** (cap only, target `<= 825`, ~20-line `ruff` line-wrapping headroom; preserves every fix, guard, and proof cleanly at `3/5` cycles).
      - **Alternative if operator declines > 720**: split Task 3 into two tasks (Lifespan/Cache: `asgi.py`, `wsgi.py`, `client.py`, `test_lifecycle.py`, ~`335` LOC; Bounded Reads & Callback/Dispatch Seam: `dispatcher.py`, `mcp_server.py`, `cli.py`, `test_dispatcher_async_and_lifespan.py`, ~`490` LOC).
      - **Hard rule for builder**: NEVER self-approve `BUDGET_OVERRIDE` and NEVER drop a proof or guard to force `<= 720`; wait for coordinator/operator budget decision (or split) if net LOC exceeds `720`.

      ---

      ### 8. Mandatory Verification & Cold-Isolated Self-Mutation Checklist Before Submitting `build`
      - Run sequentially (short RAM) with `--run wave0-p310 --db /tmp/acdd-wave0-p310-django-asgi-wsgi-lifespan-and-bounded-reads.sqlite`:
        1. **Cold isolated pytest runs** for every narrow test (`-k test_asgi_rejects_oversized_chunk_before_copying`, `-k test_stdio_separates_byte_limits_from_malformed_utf8`, `-k test_cli_arguments_are_bounded`, `-k test_rejected_calls`, `-k test_callback_errors_are_redacted`, `-k test_callbacks_run_on_the_right_side_of_the_event_loop`, and `test_lifecycle.py` `-k test_asgi_lifespan_closes_the_runtime_once_when_cancelled`, `-k test_client_loads_the_manifest_once_per_configuration`).
        2. Full suites: `packages/django/tests`, `tests/integration_inproc/core/test_django_sdk_client_inproc.py`, `tests/integration_inproc/core/test_django_sync_client_inproc.py`, `tests/test_architecture_conformance.py -k "not test_acdd_workflow_validates_cleanly"`.
        3. Quality & graph gates: `ruff check packages/django/src packages/django/tests`, `basedpyright --project pyrightconfig.json --warnings packages/django` (0 errors/warnings/notes; zero `Any`/`cast()`/`# type: ignore`), `acdd --db <db> delta`, `acdd --db <db> lint packages/django --categories all --changed` (0 errors, 0 `AUDIT-DJANGO-NO-DISCARDED-RUNTIME-SHUTDOWN`, 0 clones, 0 `unused_public_api` on `_get_prepared_project`), and `acdd verify django-asgi-wsgi-lifespan-and-bounded-reads.build --run wave0-p310 --db <db>`.
        4. Copy-aside + SHA-256-restored isolated self-mutations — ALL must be KILLED in fresh isolated pytest runs: (a) drop `raise_if_cancelled()` in `asgi.py`, (b) add a second registry lookup in `mcp_server.py:_handle_tool_call`, (c) revert `_run_callback` to post-thread snapshot or `is_json_dict` + `json.dumps`, (d) revert binary-buffer protocol check to `isinstance(buffer, BufferedIOBase)` in `cli.py` and `mcp_server.py`, (e) drop any clause of the cache publication fence in `client.py`, (f) copy `chunks += chunk` before cap check in `_read_asgi_body`, (g) switch `surrogateescape` -> `surrogatepass` in `_stdio_readline`, (h) drop `if len(json_text) > max_bytes:` in `cli.py`.
    - '{"approved_max_net_loc":900,"reason":"Operator approved raising django-asgi-wsgi-lifespan-and-bounded-reads cap to 900, and approved rebasing run/wave0-p310 onto main at df433767 with remaining gates rebound to the new workflow after task 3 is delivered (without modifying main branch or pushing)."}'
    - 'Supervision constraint for the #509 recovery. The five review rounds converge (9, 6, 4, 4 findings, now all local and medium), so keep the accepted design and close the remaining classes by simplification. (1) Lifespan relay (R5-F1, R5-F2): describe the relay as one explicit ordered state, set before the corresponding server send is awaited, and enumerate the full table of child action x server event x state with the single allowed outcome for each; the builder tests that table, including close happening only after shutdown was received. (2) Stdio text fallback (R5-F3): prefer one framing rule with no second decoding policy; if the text-only stream is not a production path, reduce it to the simplest honest contract and document it rather than imitating bytes. (3) Manifest (R5-F4): pass Core the original selector, never a resolved path; the resolved path is only an identity for comparison. (4) For any further edge case you find, either settle it here or record explicitly that it is outside P-310, so review has an authority to check against. Cap stays 900 net LOC (#484), paid for by deletion.'
    - |-
      P-310 Task 3 Rearchitect Recovery Decisions (Round 6 — enforces Coordinator #512, settles all 4 findings in #509 R5-F1..R5-F4 by simplification and deletion, preserves accepted architecture in #479, #469, #468, #456, #327, P-310 AC, AUD-002 U2-043/U2-049, INV-DJANGO-ASYNC-SAFE-DISPATCH, INV-DJANGO-HONEST-LIFESPAN-AND-OUTCOMES, INV-TYPE-BOUNDARIES-STRICT-SEAMS, and INV-SINGLE-OWNER; zero packages/core edits, zero out-of-scope edits, cap stays 900 net LOC per #484 paid for by deletion).

      ### Explicit Supersession of Earlier Decisions
      - **#512 (`p310-coordinator` supervision constraint for #509 recovery)**: ENFORCED IN FULL across all 4 constraints and the 900 net-LOC cap paid for by deletion.
      - **#484 (Operator cap `approved_max_net_loc: 900`)**: PRESERVED as hard ceiling (target <= 890 net LOC; never request or self-approve `BUDGET_OVERRIDE`).
      - **#486 (`p310-builder-t3` coordinator-accepted deviations)**:
        - Deviations #1 (`inspect.isawaitable` in `dispatcher.py:invoke_and_snapshot`), #3 (modelled A->B->A cache-drift tests), #4 (`SyncToAsync.single_thread_executor` synchronization in callback snapshot test), and `not future.cancelled()` in `asgi.py:_run_off_loop`: PRESERVED.
        - Deviation #2 (`client.py` comparing whole snapshots): SUPERSEDED by Section 3 below (simpler 4-tuple cache key). The defensive `raise_if_cancelled()` after `close_runtime()` in `asgi.py:finish()` remains PRESERVED as an accepted non-blocking guard (#486/#505).
      - **#505 (`p310-builder-t3` Round-5 checklist and R4-F2 choices)**:
        - Clause checklist for `wsgi.py`, `dispatcher.py`, `cli.py`, and non-stdio `mcp_server.py`: PRESERVED.
        - SUPERSEDED: (a) `asgi.py` `read`/`started`/`finished` flags and allowing `send("startup.complete")` / `send("startup.failed")` before `receive()` -> superseded by strict ordered `_Phase(IntEnum)` and Tables A–D (Section 1); (b) `mcp_server.py` `surrogateescape` -> `surrogatepass` stdio text fallback -> superseded by single `_read_bounded_lines` framing with honest strict-UTF-8 text contract (Section 2); (c) `client.py` passing resolved `expected_manifest` to Core `prepare_project` and redundant warm `project.manifest_path != expected_manifest` check -> superseded by passing original selector `manifest_path=key[0]` and folding `expected_manifest` into the 4-tuple cache key (Section 3, also eliminating #505 surviving mutations #2–#4).
      - **#479 (Round-3 rearchitect decisions)**:
        - Section 1 (`asgi.py`): AMENDED — retain `_run_off_loop`, single idempotent `close_runtime()`, and `raise_if_cancelled()`; replace `read`/`started`/`finished` flags with `_Phase(IntEnum)` set BEFORE server `send`/close and governed by Tables A–D (Section 1).
        - Section 2 (`dispatcher.py` + `mcp_server.py` `ToolCallRejection`): PRESERVED IN FULL.
        - Section 3 (`dispatcher.py` + `mcp_server.py` `snapshot_json_object` + `invoke_and_snapshot`): PRESERVED IN FULL (with #486 deviation #1).
        - Section 4 (`cli.py` + `mcp_server.py` binary-buffer protocol selection): PRESERVED for `_BoundedReader` and `_BinaryLineReader` (`not isinstance(buffer, TextIOBase)` first); SUPERSEDE the pure-text stdio `surrogateescape` -> `surrogatepass` sentence with Section 2 below.
        - Section 5 (`client.py`): AMENDED — keep private `_get_prepared_project`, `_CACHE_LOCK`, evict-before-load, and publication fence; SUPERSEDE `manifest_path=expected_manifest or ""` with original selector `manifest_path=key[0]`, fold `expected_manifest` into the 4-tuple cache key, and drop redundant `.strip()` (Section 3).
        - Sections 6 & 8 (Tests & verification): AMENDED by Sections 1–3 and 5 below (preserving all prior R3/R4 proofs, including #488 R4-F3 per-read size bounds and R4-F4 zero-copy terminal ASGI chunk).
        - Section 7 (Budget): remains SUPERSEDED by #484 (`900`) and #512.
      - **#469 (Round-2 rearchitect decisions)**: Section 5 pure-text stdio `surrogateescape` byte-imitation is SUPERSEDED by Section 2 below; binary `.buffer` raw-byte framing, Section 4 (with #473 option B `_Refusal`), and Section 6 (`cli.py` with #473 option B) are PRESERVED.
      - **#468**, **#456**, **#327**, **P-310**, **AUD-002 U2-043/U2-049**: PRESERVED IN FULL.

      ---

      ### 1. Explicit Ordered Lifespan Relay State Machine (`packages/django/src/contextunity/django/asgi.py` + `packages/django/tests/test_lifecycle.py` — closes R5-F1, R5-F2; #512 constraint 1)

      #### Representation & Invariants (net deletion ~-9 LOC in `asgi.py`)
      - Replace `self.read`, `self.started`, and `self.finished` on `_LifespanRelay` with ONE explicit ordered `IntEnum`:
        - `class _Phase(IntEnum): UNTOUCHED = 0; STARTING = 1; STARTED = 2; SHUTTING_DOWN = 3; FINISHED = 4`
        - Initialize `self.phase = _Phase.UNTOUCHED`, immutable `self._startup: ASGIReceiveEvent = startup` (never mutated to `None`; read solely when `self.phase is _Phase.UNTOUCHED`), orthogonal idempotent `self.closed = False`, and cancellation baseline `(self._task, self._cancels)`.
      - **Pre-send state-transition rule (fixes R5-F1)**:
        - `send_startup_complete()` sets `self.phase = _Phase.STARTED` **BEFORE** `await self._send({"type": "lifespan.startup.complete"})`. Both `relay.send()` (for child `lifespan.startup.complete` in `STARTING`) and `ContextUnityASGILifespan.__call__()` (for `UNTOUCHED` unsupported apps) call `send_startup_complete()`.
        - `finish(*errors)` captures `was_started = self.phase >= _Phase.STARTED` and sets `self.phase = _Phase.FINISHED` **BEFORE** `await self.close_runtime()` and terminal `await self._send(...)`. Keep `self.raise_if_cancelled()` after `await self.close_runtime()` (defends joined/shielded child tasks against emitting a terminal event after outer-task cancellation; accepted defensive guard per #486/#505). Because every caller of `finish()` guarantees `self.phase < _Phase.FINISHED`, delete the dead `if self.finished: return` guard inside `finish()`.
      - **Receive-before-shutdown rule (fixes R5-F2 & eliminates flag drift)**:
        - `relay.receive()` advances `UNTOUCHED -> STARTING` on returning `self._startup`, advances `STARTED -> SHUTTING_DOWN` ONLY AFTER `await self._receive()` returns the server's `lifespan.shutdown` event (never before), and raises `RuntimeError(f"Unexpected lifespan receive in {self.phase.name}")` in `STARTING`, `SHUTTING_DOWN`, and `FINISHED`.
        - In `ContextUnityASGILifespan.__call__`, whenever `relay.phase is _Phase.STARTED` (participating app returned or raised before reading `lifespan.shutdown`) or `relay.phase is _Phase.UNTOUCHED` (after `await relay.send_startup_complete()`), the wrapper awaits `_ = await relay.receive()` BEFORE calling `await relay.finish(...)`, keeping the SDK runtime open until the server actually delivers `lifespan.shutdown`.

      #### Exhaustive State-Transition Authority Table (`child action x server event x state -> single allowed outcome`)

      **Table A — Server Entry, Off-Loop Execution & Cancellation**
      1. `scope["type"] != "lifespan"` | state n/a -> forward directly to `self._application(scope, receive, send)`; zero runtime start/close.
      2. Server cancels before initial `await receive()` returns `lifespan.startup` | state n/a -> propagate `CancelledError`; zero start, zero close, zero `send`.
      3. Server delivers `lifespan.startup` and `start_project_runtime` raises `Exception` | `UNTOUCHED -> FINISHED` -> do NOT call child; close runtime once off-loop; emit `lifespan.startup.failed` (`str(exc)` plus close error if any).
      4. Server cancels (1x or repeated) during `start_project_runtime` | `UNTOUCHED` -> `_run_off_loop` waits for startup thread; `finally` closes runtime once off-loop; failed close logged (never replaces `CancelledError`); zero terminal `send`; propagate `CancelledError`.
      5. Server cancels (1x or repeated) during `close_project_runtimes` | `FINISHED` or `finally` -> `_run_off_loop` waits for close thread; zero double-close; zero terminal `send`; propagate `CancelledError`.
      6. Server cancels during any child action or wrapper wait (whether child propagates `CancelledError` or catches it and returns, raises, or calls `receive`/`send`) | any state -> `raise_if_cancelled()` re-raises `CancelledError`; `finally` closes runtime once off-loop (idempotent if already closed); failed close logged (never replaces `CancelledError`); zero terminal `send`; propagate `CancelledError`.
      7. Pre-existing cancellation before lifespan call began | any state -> baseline `_cancels` ignores prior count; lifespan runs normally unless newly cancelled.

      **Table B — Child `relay.receive()` x State (after `raise_if_cancelled()`)**
      1. `UNTOUCHED` + buffered `lifespan.startup` -> `UNTOUCHED -> STARTING`, return `self._startup`.
      2. `STARTING` + any -> stay `STARTING`, raise `RuntimeError("Unexpected lifespan receive in STARTING")` (do NOT call `self._receive()`).
      3. `STARTED` + server `lifespan.shutdown` (including while `self._send(startup.complete)` is still suspended — R5-F1) -> await `self._receive()`, set `STARTED -> SHUTTING_DOWN`, return event.
      4. `SHUTTING_DOWN` + any -> stay `SHUTTING_DOWN`, raise `RuntimeError("Unexpected lifespan receive in SHUTTING_DOWN")` (do NOT call `self._receive()`).
      5. `FINISHED` + any -> stay `FINISHED`, raise `RuntimeError("Unexpected lifespan receive in FINISHED")` (do NOT call `self._receive()`).

      **Table C — Child `relay.send(message)` x State (after `raise_if_cancelled()`)**
      1. `UNTOUCHED` + any `message["type"]` -> set `UNTOUCHED -> STARTING`, raise `RuntimeError(f"Unexpected {message['type']}")` (participated invalidly; NOT treated as unsupported).
      2. `STARTING` + `lifespan.startup.complete` -> set `STARTING -> STARTED` BEFORE `await self._send`, forward `{"type": "lifespan.startup.complete"}`.
      3. `STARTING` + `lifespan.startup.failed` -> `finish(message.get("message", ""))` (`STARTING -> FINISHED` BEFORE close & send), close runtime once off-loop, emit `lifespan.startup.failed` (combining child message and close error if any).
      4. `STARTING` + `lifespan.shutdown.complete` / `lifespan.shutdown.failed` / unknown -> stay `STARTING`, raise `RuntimeError(f"Unexpected {message['type']}")`.
      5. `STARTED` + any `message["type"]` -> stay `STARTED`, raise `RuntimeError(f"Unexpected {message['type']}")` (runtime stays alive until `lifespan.shutdown` is received).
      6. `SHUTTING_DOWN` + `lifespan.shutdown.complete` -> `finish()` (`SHUTTING_DOWN -> FINISHED` BEFORE close & send), close runtime once off-loop, emit `lifespan.shutdown.complete` (or `lifespan.shutdown.failed` if close returned non-`True` or raised).
      7. `SHUTTING_DOWN` + `lifespan.shutdown.failed` -> `finish(message.get("message", ""))` (`SHUTTING_DOWN -> FINISHED` BEFORE close & send), close runtime once off-loop, emit `lifespan.shutdown.failed` (preserving empty `""` as failure, joining non-empty close error with `"; "`).
      8. `SHUTTING_DOWN` + `lifespan.startup.complete` / `lifespan.startup.failed` / unknown -> stay `SHUTTING_DOWN`, raise `RuntimeError(f"Unexpected {message['type']}")`.
      9. `FINISHED` + any `message["type"]` -> stay `FINISHED`, return `None` (no-op; zero second close, zero second terminal `send`).

      **Table D — Child Exit (`return` / `raise Exception`) x State (after `relay.raise_if_cancelled()`)**
      1. `UNTOUCHED` + `return` -> lifespan unsupported: `send_startup_complete()` (`STARTED`), `await relay.receive()` (`SHUTTING_DOWN`), `finish()` (`FINISHED`), close once off-loop, emit `shutdown.complete` (or `shutdown.failed` if close failed).
      2. `UNTOUCHED` + `raise Exception` -> lifespan unsupported (Django `ASGIHandler` `ValueError`, `test_django_sdk_client_inproc` `AssertionError`): log `DEBUG`, then identical to row 1.
      3. `STARTING` + `return` -> `finish("Wrapped application did not answer lifespan.startup")` (`FINISHED`), close once off-loop, emit `lifespan.startup.failed`.
      4. `STARTING` + `raise Exception` -> log `ERROR`, `finish(f"Wrapped application failed: {exc}")` (`FINISHED`), close once off-loop, emit `lifespan.startup.failed`.
      5. `STARTED` + `return` -> runtime STAYS ALIVE; `await relay.receive()` (`SHUTTING_DOWN`), ONLY THEN `finish("Wrapped application did not answer lifespan.shutdown")` (`FINISHED`), close once off-loop, emit `lifespan.shutdown.failed`.
      6. `STARTED` + `raise Exception` -> log `ERROR`; runtime STAYS ALIVE; `await relay.receive()` (`SHUTTING_DOWN`), ONLY THEN `finish(f"Wrapped application failed: {exc}")` (`FINISHED`), close once off-loop, emit `lifespan.shutdown.failed`.
      7. `SHUTTING_DOWN` + `return` -> `finish("Wrapped application did not answer lifespan.shutdown")` (`FINISHED`), close once off-loop, emit `lifespan.shutdown.failed`.
      8. `SHUTTING_DOWN` + `raise Exception` -> log `ERROR`, `finish(f"Wrapped application failed: {exc}")` (`FINISHED`), close once off-loop, emit `lifespan.shutdown.failed`.
      9. `FINISHED` + `return` -> return cleanly (zero extra `receive`/`send`/close).
      10. `FINISHED` + `raise Exception` -> re-raise `exc` to server (zero extra `send`/close).

      #### Builder Test Requirements (`packages/django/tests/test_lifecycle.py`)
      - Test EVERY cell of Tables A–D in `test_asgi_lifespan_wraps_the_application`, `test_asgi_lifespan_propagates_late_errors` (covering both `"read startup.failed raise"` and `"read startup.failed read"` -> `RuntimeError`), and `test_asgi_lifespan_closes_the_runtime_once_when_cancelled`.
      - Collapse the 4 old pre-read `send` rows (`"startup.failed"`, `"startup.complete"`, `"startup.complete read"`, `"startup.complete shutdown.complete"`) into `UNTOUCHED` pre-read `send` rows (`"startup.complete"`, `"startup.failed"` -> `ERROR` log + `startup.failed`) and add missing `STARTING` (`"read shutdown.complete"`) and `SHUTTING_DOWN` (`"_SERVE raise"`, `"_SERVE read"`) rows plus `STARTED` duplicate (`"read startup.complete startup.complete"`).
      - **Kill R5-F2 deterministically (zero sleeps)**: add `_Host.receive()` (passed to `ContextUnityASGILifespan` instead of raw `self.events.get`) asserting `"close" not in self.log` whenever delivering `lifespan.shutdown`, AND test a delayed-shutdown check where a participating app exits/fails in `STARTED` while `lifespan.shutdown` is withheld behind an `asyncio.Event`: verify `"close" not in host.log` and `not task.done()`, then enqueue `lifespan.shutdown` and verify `"close"` runs and `lifespan.shutdown.failed` is emitted.
      - **Kill R5-F1 deterministically (zero sleeps)**: add an event-driven overlap proof where the server's `send` accepts `lifespan.startup.complete`, signals `startup_accepted`, enqueues `lifespan.shutdown`, and suspends until `release_send`; the wrapped app runs two joined tasks (Task A reads `startup` and awaits `send(startup.complete)`; Task B waits for `startup_accepted`, reads `shutdown`, awaits `send(shutdown.complete)`, then sets `release_send`). Assert `[startup.complete, "close", shutdown.complete]` (never `startup.failed`), `host.log.count("close") == 1`, and `asyncio.all_tasks() == {asyncio.current_task()}`.

      ---

      ### 2. Single Stdio Framing Rule & Honest Text-Only Contract (`packages/django/src/contextunity/django/tools/mcp_server.py` + `test_dispatcher_async_and_lifespan.py` — closes R5-F3; #512 constraint 2)

      - **Production path fact**: Production stdio (`cu_tools.py:157`, `serve_stdio` default `sys.stdin`) and both out-of-scope stdio tests (`test_tools_mcp_server.py:196`, `test_mcp_security_and_contracts.py:323`) ALWAYS pass a binary-backed `TextIOWrapper`. A text-only `TextIO` without a binary `.buffer` (e.g. `io.StringIO`) is NOT a production transport path.
      - **One framing rule, zero second decoding policy (net deletion ~-3 LOC in `mcp_server.py`)**:
        - DELETE `_stdio_readline`, `surrogateescape`, and `surrogatepass` completely.
        - Keep `_BinaryLineReader` (runtime-checkable `Protocol`) and `not isinstance(buffer, TextIOBase) and isinstance(buffer, _BinaryLineReader)` detection unchanged.
        - Extract ONE shared generic line framer `_read_bounded_lines[T: (bytes, str)](readline: Callable[[int], T], nl: T, crlf: T, limit: int) -> Iterator[T | None]` (`size = limit + 2`, strip `crlf` or `nl`, yield `line if len(line) <= limit else None`, drain with `readline(size)` until `nl` or EOF).
        - In `_read_stdio_frames(stdin: TextIO, max_body_bytes: int) -> Iterator[bytes | str | None]`:
          - Binary-backed `stdin` (all production paths): `yield from _read_bounded_lines(buffer.readline, b"\n", b"\r\n", max_body_bytes)` — enforces `max_body_bytes` on raw wire bytes before decoding (`-32600` oversize vs `-32700` malformed UTF-8/JSON).
          - Text-only `stdin` without a binary `.buffer`: iterate `for line in _read_bounded_lines(stdin.readline, "\n", "\r\n", max_body_bytes):`:
            - If `line is None` (already exceeded `max_body_bytes` chars — rejected BEFORE encoding): `yield None` (`-32600`).
            - Else try strict `encoded = line.encode("utf-8")`: on success yield `encoded if len(encoded) <= max_body_bytes else None` (`-32600` if over UTF-8 byte budget); on `UnicodeEncodeError` (lone surrogates within `max_body_bytes` chars) yield `line` directly so `_decode_jsonrpc_body(line)` fails closed as `-32700` parse error without imitating bytes.
      - **Document the honest contract** in `McpJsonRpcServer.serve_stdio`'s docstring: binary-backed streams (including `sys.stdin`) enforce `max_body_bytes` on raw bytes before UTF-8 decoding; text-only streams without a binary `.buffer` are not a raw-byte transport (lines exceeding `max_body_bytes` characters fail as `-32600` before encoding, valid UTF-8 lines are bounded by UTF-8 byte length, and unencodable lone-surrogate text within the character cap fails as `-32700` without byte-level surrogate accounting).
      - **Builder test requirements (`test_dispatcher_async_and_lifespan.py`)**:
        - Remove unused `errors: str = "surrogateescape"` from `_serve_stdio`; keep testing all 4 streams (`Mock(wraps=StringIO, buffer=StringIO("{"))`, duck-typed binary buffer, `TextIOWrapper(BytesIO)`, `TextIOWrapper(FileIO)`) for valid/oversized UTF-8 parity and `0 < size <= limit + 2` per-read bounds (ingest + drain).
        - In `test_stdio_separates_byte_limits_from_malformed_utf8`:
          - Test **binary-backed streams** (`TextIOWrapper(BytesIO)`, `TextIOWrapper(FileIO)`, duck-typed binary buffer) on `b"\xff" * size` (`-32700`), `b"\xff" * (size + 1)` (`-32600`), mixed 4-byte invalid sequence `b"\xff\xed\xa0\x80"` at cap 4 (`-32700`) and cap 3 (`-32600`), with next-frame recovery and bounded read sizes.
          - Test **text-only stream** (`Mock(wraps=io.StringIO(...))` without binary `.buffer`) on: mixed lone-surrogate `"\udcff\ud800\n"` at cap 4 -> `-32700` with next-frame recovery (kills `surrogatepass`), `"\ud800\ud800\n"` at cap 1 -> `-32600` before encoding (kills dropping `len(line) <= limit`), multi-byte valid UTF-8 `"é\n"` at cap 1 -> `-32600` (proves UTF-8 byte cap), and `0 < size <= limit + 2` on ingest and drain.

      ---

      ### 3. Original Manifest Selector vs Resolved Comparison Identity (`packages/django/src/contextunity/django/client.py` + `test_lifecycle.py` — closes R5-F4; #512 constraint 3)

      - **Zero `packages/core/**` edits.**
      - **Selector vs identity separation (net deletion ~-5 LOC in `client.py`)**:
        - Drop redundant `.strip()` on `get_env("CU_MANIFEST_PATH", "") or ""` (`get_env` in `core/config/env.py:30` already strips).
        - Fold `expected_manifest` into the single 4-tuple cache key `_PREPARED: dict[tuple[str, str | None, str, str], PreparedProject] = {}`:
          - `_config_snapshot() -> tuple[tuple[str, str | None, str, str], str | Path | None]` returns `((manifest_env, resolved_base, get_core_config().router_url, expected_manifest), base_dir)`.
          - `expected_manifest` (the resolved target path) is **ONLY** an identity for cache-key lookup and publication-fence comparison — **NEVER passed to Core**.
        - Inside `with _CACHE_LOCK:` in `_get_prepared_project()`:
          - `key, base_dir = _config_snapshot()`
          - On cache miss (`(project := _PREPARED.get(key)) is None`):
            - `_PREPARED.clear()` (evict first; never cache errors).
            - Call Core with the **original selector**: `project = prepare_project(base_dir=base_dir, manifest_path=key[0])` (`key[0]` is `manifest_env`: the original `CU_MANIFEST_PATH` selector when set, or `""` when unset so Core resolves `base_dir / "contextunity.project.yaml"` without stripping `base_dir` or stripping a physical symlink target).
            - Keep the full publication fence: publish `_PREPARED[key] = project` ONLY IF `(project.manifest_path, project.router_url) == (key[3], key[2]) and _config_snapshot()[0] == key`.
          - Because `expected_manifest` (`key[3]`) is in `key`, the redundant warm `or project.manifest_path != expected_manifest` disappears AND every single clause of the publication fence (`project.manifest_path == key[3]`, `project.router_url == key[2]`, `_config_snapshot()[0] == key`) is independently mutation-killed (closing #505 surviving mutations #2–#4).
      - **Builder test requirements (`test_lifecycle.py`)**:
        - Update `_Host.prepare` to assert `manifest_path == (get_env("CU_MANIFEST_PATH", "") or "")` (never the resolved symlink target!).
        - Add a real-filesystem, unpatched-`prepare_project` proof (via `wsgi_module.post_worker_init` / `contextunity_client` with only runtime init/close/bearer faked) loading a real valid manifest whose physical filename has trailing whitespace (`tmp_path / "manifest.yaml "`) through BOTH: (a) a `CU_MANIFEST_PATH` symlink and (b) a default `BASE_DIR / "contextunity.project.yaml"` symlink (with `CU_MANIFEST_PATH` unset), verifying warm cache hit and invalidation when the symlink retargets to a second real manifest.
        - Keep all existing cache-hit, alias-invalidation, `Barrier(2)` concurrency, warm-retarget, and A->B / A->B->A drift proofs (`environment`, `symlink`, `manifest`, `router`).

      ---

      ### 4. Settled Neighboring Surfaces, Explicit P-310 Boundaries & Budget Plan (#512 constraint 4)

      - **Audited unchanged owners**: `wsgi.py`, `dispatcher.py`, `cli.py`, `README.md`, and non-stdio sections of `mcp_server.py` (HTTP/ASGI framing, `_parse_content_length`, `_read_asgi_body`, `_Handler.do_POST`, `_run_callback`, `_handle_tool_call`, `handle_message_async`) require zero edits.
      - **Explicitly outside P-310 (review authority boundary)**:
        1. ASGI server-side non-cancellation exceptions raised by the server's own `receive()`/`send()` callables, non-standard server event types outside ASGI Lifespan 2.0 (`lifespan.startup`, `lifespan.shutdown`), and concurrent child `receive()` calls on one lifespan scope.
        2. Byte-accurate length accounting for raw-byte surrogate escapes (`U+DC80..U+DCFF`) or mixed malformed surrogates fed through a text-only `TextIO` stream lacking a binary `.buffer`.
        3. Literal leading/trailing whitespace directly in `CU_MANIFEST_PATH` (without a symlink) — Core's `get_env` and `resolve_manifest_path` always `.strip()` `CU_MANIFEST_PATH` (`packages/core/**` is a Negative Boundary).
        4. Live mtime/content watching of in-place edits to an unchanged manifest path (documented: takes effect after `clear_prepared_project_cache()` or shutdown), and locking out-of-process env/settings writers so a racing caller cannot observe its own in-flight `PreparedProject` (the fence prevents stale cache publication).
        5. HTTP/1.1 `Transfer-Encoding: chunked` decoding on `ThreadingHTTPServer` (intentionally fails closed with 400) and comma-separated `Content-Length` values (intentionally fail closed with 400).
      - **Accepted non-blocking / defensive items (not rejection grounds)**:
        - `asgi.py:_run_off_loop`: `not future.cancelled()` defensive check (#486/#505).
        - `asgi.py:_LifespanRelay.finish`: `self.raise_if_cancelled()` after `await self.close_runtime()` (defensive guard for joined/shielded child tasks; #486/#505).
        - `mcp_server.py:_Handler.do_POST`: `self.close_connection = True` on incomplete body (meaningful for HTTP/1.0 keep-alive; #469/#505).
        - `test_dispatcher_async_and_lifespan.py`: `SyncToAsync.single_thread_executor` synchronization (#486).
        - Pre-existing non-blocking lint warnings (framework entrypoints in `wsgi.py`/`client.py`/`dispatcher.py`/`cli.py`/`mcp_server.py`, and mandated `json.loads` compatibility in `cli.py`).
        - Upgraded `acdd` binary rejecting `.acdd/workflows/*.yaml` (known environment fact; never edit workflow files).
      - **Budget discipline (`<= 900` net LOC hard cap, #484 + #512)**:
        - Production deletions (~`-17` LOC total across `asgi.py` `-9`, `client.py` `-5`, `mcp_server.py` `-3`) plus compact test consolidation (`test_lifecycle.py` collapsing the 4 obsolete pre-read `send` rows and trimming duplicated lifespan setup in `test_asgi_lifespan_initializes_closes_and_forwards_host_scopes` without weakening any assertion; `test_dispatcher_async_and_lifespan.py` removing `errors` arg from `_serve_stdio`) pay for all R5-F1..R5-F4 proofs cleanly inside `<= 900` net LOC (target `<= 890`). Never drop a required proof/guard and never pack statements onto single lines.

      ---

      ### 5. Mandatory Verification & Isolated Self-Mutation Checklist Before Submitting `build`
      Run sequentially (short RAM) using `--run wave0-p310 --db /tmp/acdd-wave0-p310-django-asgi-wsgi-lifespan-and-bounded-reads.sqlite`:
      1. Confirm `git diff --numstat HEAD` net LOC `<= 900`, strictly within the 9 admitted files, zero `Any`/`cast()`/`# type: ignore`, zero `.acdd/workflows/*` edits.
      2. Cold isolated pytest on narrow targets (`test_lifecycle.py`, `test_dispatcher_async_and_lifespan.py`), then full `packages/django/tests`, `tests/integration_inproc/core/test_django_sdk_client_inproc.py`, `tests/integration_inproc/core/test_django_sync_client_inproc.py`, and `tests/test_architecture_conformance.py -k "not test_acdd_workflow_validates_cleanly"`.
      3. `ruff check packages/django/src packages/django/tests`, `basedpyright --project pyrightconfig.json --warnings packages/django` (0 errors/warnings/notes), `acdd --db <db> delta`, `acdd --db <db> lint packages/django --categories all --changed` (0 errors, 0 `AUDIT-DJANGO-NO-DISCARDED-RUNTIME-SHUTDOWN` hits, 0 clones, 0 dangling calls), and `acdd verify django-asgi-wsgi-lifespan-and-bounded-reads.build --run wave0-p310 --db <db>`.
      4. Copy-aside + SHA-256-verified self-mutations — ALL must be KILLED:
         - (a) `asgi.py`: move `self.phase = _Phase.STARTED` AFTER `await self._send(...)` -> killed by R5-F1 overlap test.
         - (b) `asgi.py`: insert `await relay.close_runtime()` BEFORE `_ = await relay.receive()` for `STARTED` early exit -> killed by `_Host.receive()` AND delayed-shutdown test (R5-F2).
         - (c) `asgi.py`: remove `UNTOUCHED -> STARTING` on pre-read `send`, remove `receive()` rejection in `STARTING`/`SHUTTING_DOWN`/`FINISHED`, or allow unexpected `send` in `STARTING`/`STARTED`/`SHUTTING_DOWN` -> killed by state-table matrix.
         - (d) `mcp_server.py`: drop `len(line) <= limit` before text `encode("utf-8")`, replace `except UnicodeEncodeError: yield line` with `surrogatepass`, drop `len(encoded) <= max_body_bytes`, or replace read `size` with `-1` (ingest or drain) -> killed by stdio matrices (R5-F3 & R4-F3).
         - (e) `client.py`: pass `manifest_path=key[3]` instead of `key[0]` -> killed by real trailing-whitespace symlink manifest test for both `CU_MANIFEST_PATH` and `BASE_DIR` (R5-F4).
         - (f) `client.py`: remove ANY ONE of `project.manifest_path == key[3]`, `project.router_url == key[2]`, `_config_snapshot()[0] == key`, or `expected_manifest` from the 4-tuple cache key -> each independently killed by `test_lifecycle.py`!
    - '{"approved_max_net_loc":1030,"reason":"Coordinator decision under the operator standing approval for routine decisions; supersedes the number in #484. Candidate is 1007 including tests after consolidation; the growth over 900 is mainly the Tables A-D proof set required by #512 and #518. Confirmed readings of #518: (1) shutdown may be held back with an empty server queue plus an event set when the wrapper asks for it; (2) Table C row 1 stands, so an app that answers startup.complete before reading the startup event fails startup. Accepted as unprovable: >= STARTED in finish(), the cancellation check after close, not future.cancelled(), close_connection = True."}'
    - 'Operator approved rebasing onto main df433767 and rebinding to its workflow (#484). The rebase is done: 511a891b became 20afeae2 with no change outside .acdd/workflows. `acdd sync --rebind-workflow` is refused (gate -> container kind change for root:integration_review), so the base is rebound and the remaining gates stay on the pinned workflow. The single integration_review must cover both new lenses: correctness and security, and architecture, hygiene and docs. Two implementation reviews were passed by the fallback model gemini-4-neon-high because of the Codex usage limit: task 2 revision 5 and task 3 revision 7. The integration reviewer should examine dispatcher.py, asgi.py, client.py, cli.py and mcp_server.py with the depth of a first implementation review.'
    - |-
      P-310 reconcile: rule gaps over findings #349 #368 #390 #403 #418 #435 #450 #463 #467 #476 #488 #509.
      ADDED (error severity, 0 live hits, fail/pass/skip fixtures):
      - AUDIT-DJANGO-NO-UNBOUNDED-READ: read/readline/read_text without a size (#463 F2, #488 R4-F3, U2-043). Reads sized by a wrong variable stay test-only.
      - AUDIT-DJANGO-STDIO-COUNTS-RAW-BYTES: BufferedIOBase checks and surrogatepass byte counts (#467 R2-F7, #476 R3-F4, #509 R5-F3).
      - AUDIT-DJANGO-MCP-NO-SECOND-TOOL-LOOKUP: registry lookup or model validation in mcp_server.py (#467 R2-F2, #476 R3-F2).
      TIGHTENED and promoted to error: AUDIT-DJANGO-NO-DISCARDED-RUNTIME-SHUTDOWN (whole package), AUDIT-DJANGO-NO-UNTYPED-ENVELOPE-OK-BOOL (management commands). Promoted only: AUDIT-SEC-NO-RAW-PROJECT-SECRET-ENV.
      NOT_LINTABLE or declined:
      - Header cardinality, guard order, port metadata (#368 #390 #403): depends on data flow and order inside one function. Owner: test_post_guard_matrix.
      - Call context on a shared stateful toolkit (#418 #435 #450): lifetime across threads and tasks. The mechanism is removed; ToolDispatcher refuses stateful=True.
      - Several reads of a tool-owned object, mutable outcomes (#418 #435 #450 #476): needs aliasing analysis. Owner: snapshot_json_object and test_outcome_agreement_matrix.
      - Lifespan order, cancellation, close-once (#467 #476 #488 #509): state-machine behaviour. AUDIT-CONC-NO-SUPPRESS-CANCELLED-ERROR covers the syntactic form. Owner: test_lifecycle.py.
      - Cache key and configuration snapshot (#467 #476 #488 #509): temporal coherence. Owner: the cache tests in test_lifecycle.py.
      - Surviving mutations and weak proofs (all rounds): semantic; test-suite-rules section 7 and review mutations cover them.
      - `envelope.get("ok") is False` as an outcome rule: declined. It matches the display code in tools/cli.py:56, and the rule engine did not match the narrower if-statement form.
      - Falsey `verifier or default` (#349) and cast() in a test (#463 F1): one occurrence each, not recurring.
      INSTRUCTIONS: packages/django/AGENTS.md invariant 3 rewritten; invariants 6 (dispatch, outcomes) and 7 (lifespan, bounded input) added, because these classes took several review rounds.
    - packages/django/AGENTS.md is admitted as a P-310 owner and synced, so polish can close P310-I7 (#566). The reconcile gate already edited this file in this run. The proposed invariant 3 text is approved.
    - |-
      P-310 polish, claim revision 2: #566 (P310-I4 residual, I6, I7) for the reviewer.

      COMBINATION TABLE (live probe, each case in a process that had not loaded settings; helpers = is_valid_bearer_token, is_mcp_request_authorized_sync, is_mcp_request_authorized; HTTP and ASGI equivalent)
      | Settings | Bearer from | Helpers accept | Default transport accepts | Custom transport accepts |
      |---|---|---|---|---|
      | loaded | settings | settings bearer | settings bearer | its own credential |
      | loaded | environment | env bearer | env bearer | its own credential |
      | declared, unloaded | settings | settings bearer | settings bearer | its own credential |
      | declared, unloaded | environment | env bearer | env bearer | its own credential |
      | broken | either | nothing | nothing | nothing |
      | undeclared | environment | env bearer | nothing | nothing |
      SECRET_KEY is refused wherever settings load, also for a custom verifier written to accept it. The unloaded, broken, and undeclared helper cells are pinned by test_standalone_helpers_load_declared_settings_before_the_environment; the decision count by test_post_guard_matrix, test_falsey_custom_verifier_stays_authoritative, and test_auth_matrix_sync_and_async. The transport rows with unloaded, broken, or undeclared settings come from the probe only, not from a committed test.

      LIMITS
      1. Transports with broken or undeclared settings raise in the Host guard, before any tool runs: the ASGI app raises, HTTP drops the connection. Unchanged by this run; the README says the transports need Django settings.
      2. A host verifier that wraps an exported helper gets that helper's own SECRET_KEY check in addition to the guard. Passing is_mcp_request_authorized_sync itself does not repeat it.
      3. SECRET_KEY_FALLBACKS values are not refused; the contract names SECRET_KEY only.
      4. "Declared" follows get_env: a DJANGO_SETTINGS_MODULE of only whitespace counts as undeclared, as in tools/cli.py.
      5. An empty SECRET_KEY leaves nothing to refuse, so the verifier decides.
      6. client.py _base_dir_for also tests settings.configured. It predates this run and is a coordinator follow-up, not changed here.
      7. New lint warnings (0 errors): is_valid_bearer_token and is_mcp_request_authorized_sync are phantom_tested, since they are public exports that the transports no longer call; the fresh-process test is flagged because lint does not follow the subprocess.
    - |-
      P-310 Supervisor Decision on `root:integration_review` Escalation (3/3, `#570` / `P310-I8`).

      ## 1. Validity of `P310-I8` Against P-310 Authority
      - **Verdict**: **VALID** (`medium` defect, origin `pre-existing-missed`, introduced by P-310 Task 1; all prior `#561` `P310-I1`..`I5` and `#566` `P310-I4` residual/`I6`/`I7` findings remain verified closed at `d4aa47e2`).
      - **Governing authority**:
        - P-310 AC-1 and AUD-002 `U2-006` (`check_mcp_post` cookie-session CSRF + staff authentication seam in `packages/django/src/contextunity/django/tools/auth.py`).
        - Pinned `integration_review` `architecture` contour (single-owner reuse of upstream producer state; zero redundant reads/validations where structural state already exists) and `claims`/`concurrency` coherence (same defect class as `#566` `P310-I6` on the session seam).
      - **Live violation**: `_check_credentials` (`auth.py:313-318`) attaches `SessionStore(session_key=session_key)` to `_McpPostRequest` and runs `_McpCsrfMiddleware.process_view(request, ...)`, which loads the session into `request.session._session_cache` under `CSRF_USE_SESSIONS=True`. Routing the built-in verifier (`auth_verifier=None` or `is_mcp_request_authorized_sync`) through `_verify_builtin` -> `is_staff_session_authorized_sync(session_key)` (`auth.py:121-131, 161-165, 288-289`) discards that `request` and `request.session`, allocates a second `HttpRequest()` and second `SessionStore(session_key=session_key)`, and performs a second `SessionStore.load()` against an independent snapshot (and falsely returns `401` on a transient error on the redundant second read). `test_mcp_security_and_contracts.py:84-86` masked this by inspecting `request.session.session_key` without reading the session dict.

      ## 2. Whole-Class Auth-Path Audit & Exact Minimal Construction

      ### Exhaustive audit of request, cookie, session, and user state across the auth path
      1. **Transports (`tools/mcp_server.py:439-454, 488-512`) and SDK client (`client.py:110-171`)**: Neither `_Handler.do_POST` nor `as_asgi_app` holds a Django `HttpRequest`, `SessionStore`, or `User` before calling `check_mcp_post` once; `client.py` reads only `Authorization` from a caller-provided `HttpRequest`. **No edits in `mcp_server.py`, `cu_tools.py`, or `client.py`.**
      2. **Request + Session rebuild (`tools/auth.py:129-131, 161-165, 288-289, 313-318`)**:
         - `_verify_builtin` forced the built-in transport verifier through the 2-arg `(session_key, auth_header)` signature, stripping `_McpPostRequest` and `request.session` and causing `is_staff_session_authorized_sync` to rebuild both `HttpRequest()` and `SessionStore(session_key=session_key)`.
         - Unconditional `request.session = SessionStore(session_key=session_key)` before `_McpCsrfMiddleware` also allocated an unused `SessionStore` when `CSRF_USE_SESSIONS=False` and either CSRF failed (`403`) or a custom `auth_verifier` was configured.
      3. **Cookie re-parse (`tools/auth.py:305`)**: `_check_credentials` called `extract_cookie_value(request.headers.get("Cookie"), session_cookie_name())` (`SimpleCookie`), re-parsing the raw `Cookie` header with a second parser instead of reading `_McpPostRequest.COOKIES` (Django's `@cached_property` `parse_cookie` dict already used by `_McpCsrfMiddleware`).
      4. **User lookup (`tools/auth.py:126-136`)**: Only one user lookup occurs (`django.contrib.auth.get_user(request)`). Extracting one private helper `_is_staff_request(request: HttpRequest) -> bool` makes it the single canonical staff/superuser/active/authenticated predicate shared by the transport and standalone helpers.

      ### Exact minimal production construction (`packages/django/src/contextunity/django/tools/auth.py` only)
      - Delete `_verify_builtin` (`auth.py:161-165`) and the verifier reassignment in `check_mcp_post` (`auth.py:288-289`). Keep `check_mcp_post`'s exact guard order (`CLIENT -> HOST -> ORIGIN/Sec-Fetch-Site -> CONTENT_TYPE -> CREDENTIALS`) and single `try ... except Exception` fail-closed `UNAUTHORIZED` (`401`) wrapper.
      - Add one private predicate `_is_staff_request(request: HttpRequest) -> bool` (importing `from django.contrib.auth import get_user` locally so test monkeypatches bind, per `#406`): calls `get_user(request)` once, checks `is_authenticated is True and is_active is True and (is_staff is True or is_superuser is True)`, and lets backend exceptions propagate to the caller's fail-closed boundary.
      - Keep `is_staff_session_authorized_sync(session_key: str | None) -> bool` (standalone): if empty return `False`; inside `try ... except Exception` (log warning, return `False`), create one `HttpRequest()`, attach `request.session = SessionStore(session_key=session_key)` (local import), and return `_is_staff_request(request)`. Leave `is_staff_session_authorized`, `is_mcp_request_authorized_sync`, `is_mcp_request_authorized`, `is_valid_bearer_token`, `extract_cookie_value`, and `session_cookie_name` public signatures and exports unchanged.
      - In `_check_credentials(request: _McpPostRequest, auth_verifier: Callable[[str | None, str | None], bool] | None) -> McpHttpRejection | None`:
        1. Reject repeated `HTTP_AUTHORIZATION` or `auth_header and _carries_django_secret_key(auth_header)` -> `UNAUTHORIZED` (once, before any verifier, zero cookie/session touch).
        2. Resolve built-in vs custom strictly by identity (preserving falsey custom callables and BasedPyright narrowing without `Any`/`cast()`):
           `custom = None if auth_verifier is is_mcp_request_authorized_sync else auth_verifier`
        3. If `auth_header is not None`: evaluate `_matches_mcp_bearer(auth_header)` when `custom is None` else `custom(None, auth_header)` -> `None` or `UNAUTHORIZED` (zero fallback to session cookies, zero `SessionStore`, zero second `SECRET_KEY` check).
        4. Otherwise delegate to `_check_session_credentials(request, custom)`:
           - Extract `session_key = request.COOKIES.get(session_cookie_name()) or None` (reusing `_McpPostRequest.COOKIES`; `None` -> `UNAUTHORIZED`).
           - Enforce existing pre-session repeated-header CSRF guards (`CSRF_HEADER_NAME`, `_proxy_ssl_header()`, and HTTPS no-`Origin` `HTTP_REFERER`/`HTTP_X_FORWARDED_PORT`) -> `CSRF` (zero `SessionStore`).
           - Read `use_session_csrf = bool(django_settings.CSRF_USE_SESSIONS)` once; attach `request.session = SessionStore(session_key=session_key)` (local import) before `_McpCsrfMiddleware(HttpResponse).process_view(...)` **only** when `use_session_csrf` is `True`.
           - If `_McpCsrfMiddleware(HttpResponse).process_view(request, HttpResponse, (), {}) is not None`: return `McpHttpRejection.CSRF`.
           - If `custom is not None`: return `None if custom(session_key, None) else McpHttpRejection.UNAUTHORIZED` (0 transport `SessionStore` when `CSRF_USE_SESSIONS=False`; 1 CSRF-only `SessionStore` when `CSRF_USE_SESSIONS=True`; preserves the public 2-arg custom verifier signature).
           - Built-in (`custom is None`): if `not use_session_csrf`, attach `request.session = SessionStore(session_key=session_key)` once onto the same `request`; call `_is_staff_request(request)` on that same `request` (under `CSRF_USE_SESSIONS=True`, reuses `request.session._session_cache` with zero second `SessionStore` and zero second `SessionStore.load()`; under `CSRF_USE_SESSIONS=False`, loads once here). Any `SessionStore.load()` or `get_user()` exception propagates to `check_mcp_post`'s `try/except` -> warning + `UNAUTHORIZED` (`401`).
      - **Explicit boundaries (do not expand scope)**:
        - Keep `django.contrib.sessions.backends.db.SessionStore` (do not widen into pluggable `SESSION_ENGINE` support).
        - Preserve `extract_cookie_value` and `is_staff_session_authorized_sync` in `__all__` (any `dead_tails` `warn` on preserved public exports matches `#568` Limit 7; 0 `error` lints).
        - Consistent with `#568` Limit 2, an opaque custom 2-arg `auth_verifier` that internally wraps `is_staff_session_authorized_sync` cannot receive `request` through `(str | None, str | None) -> bool` (though under default `CSRF_USE_SESSIONS=False`, the transport now creates zero `SessionStore` so even that wrapper loads once).
        - No edits to `README.md`, `AGENTS.md`, `security-model.md`, or audit statuses (`handoff` owns status flips).

      ### Required test proofs (minimal matrix extensions, zero standalone bug-fix files)
      1. **`packages/django/tests/test_mcp_security_and_contracts.py`**:
         - In `session_backend`: keep real `SessionStore` caching by patching `SessionStore.load` (recording every load and tracking `SessionStore` instantiations) and make `fake_get_user(request)` establish staff identity by reading `request.session.get("_auth_user_id")` (returning `"staff"` for `"staffsession"` and raising `OperationalError` for `"brokenuser"`), while `"brokensession"` raises `OperationalError` (or `OSError`) in `fake_load` and records `"store_error"`.
         - In `test_post_guard_matrix` (covering both ASGI with `auth_verifier=None` and HTTP with `auth_verifier=is_mcp_request_authorized_sync`):
           - Assert exact load counts on every row: **exactly 1 `SessionStore.load()` per transport** (2 total, never 4) on accepted `CSRF_USE_SESSIONS=True` staff rows (and on `CSRF_USE_SESSIONS=False` staff/non-staff rows and session-CSRF token-mismatch rows), and **0 loads** on Bearer, Host/Origin/Content-Type, cookie-CSRF rejection, and pre-session repeated-header CSRF rows.
           - Add 3 matrix rows: (a) cookie-CSRF valid + `sessionid=brokensession` (`{}`) -> `401`, 1 `store_error` per transport, 0 tool calls; (b) `CSRF_USE_SESSIONS=True` + `sessionid=brokenuser` (CSRF passes on 1 load, `get_user` raises `OperationalError`) -> `401`, 1 load + 1 `user_error` per transport, 0 tool calls; (c) sibling non-RFC cookie `bad[x]=1; sessionid=staffsession; csrftoken=...` (`{}`) -> `200` on both transports (proves `request.COOKIES` reuse and kills reverting to `extract_cookie_value`).
         - In `test_falsey_custom_verifier_stays_authoritative`: add cookie-session checks for `_FalseyVerifier` proving `CSRF_USE_SESSIONS=False` -> `200` with `("staffsession", None)` and **0 `SessionStore` instantiations / 0 loads**; `CSRF_USE_SESSIONS=True` -> `200` with `("staffsession", None)` and **1 load per transport**; `CSRF_USE_SESSIONS=True` + `_BROKEN_STAFF` -> `401` fail-closed with **0 custom verifier calls**.
      2. **`packages/django/tests/test_tools_mcp_server.py`**:
         - In `test_auth_matrix_sync_and_async`: use real `SessionStore` with patched `SessionStore.load` and `_fake_get_user` reading `request.session.get("_auth_user_id")`, add `(None, "broken-session", False)` raising `OperationalError` on load, and assert exact load count (`1` per sync call + `1` per async call for non-empty `session_key` when `auth_header is None`, `0` otherwise).
      3. **Builder self-checks before `polish` submit**: `ruff check`, `basedpyright --project pyrightconfig.json --warnings packages/django`, `pytest packages/django/tests`, `acdd delta` + `acdd lint --categories all` (0 errors), copy-aside + `sha256sum` self-mutations killing second-`SessionStore`, dropped `use_session_csrf`/`not use_session_csrf` attachment, fail-open backend error, and `extract_cookie_value` reversion, plus a live real-SQLite Django `User` + `SessionStore` + `get_user` probe (cleaning up any `.acdd/tmp/` scratch).

      ## 3. Recovery Route Decision
      - **Decision**: **APPROVED** with exact sequencing and non-weakening guardrails:
        1. **Reopen `root:polish` first** (do **not** reopen `root:integration_review` yet, because `integration_review` is `immutable: true` and `need: [run_tests]`—reopening it before the new commit and `run_tests` run would expose the stale tree `3d64f9ed`).
        2. **Execute `root:polish`**: fresh self-claiming `builder` (`claude-opus-5-6` medium, `--run wave0-p310 --db /tmp/acdd-wave0-p310.sqlite`) implements §2 strictly within admitted P-310 owners (`tools/auth.py`, `test_mcp_security_and_contracts.py`, `test_tools_mcp_server.py`), runs the builder self-checks above, runs `acdd verify root:polish`, and submits `pass` (creating the new atomic commit).
        3. **Rerun `root:run_tests` in full**: verify `root:run_tests` transitions ready after `polish` passes (if it remains `Completed` on `3d64f9ed`, explicitly `acdd reopen root:run_tests` first), then claim, run full `acdd verify root:run_tests` (`verify_all` + 6-category `lint.lint`), and submit `pass` on the new commit tree.
        4. **Then reopen `root:integration_review`**: only after `root:run_tests` passes on the new candidate tree, run `acdd reopen root:integration_review` to clear `Escalated` (3/3). Dispatch a **fresh, independent** `worker_id` (e.g. `p310-integration-4`, distinct from `p310-polish-1` and all builders; `reuse: never`) on the **primary** reviewer model (`openai-codex/gpt-6.2-sol`, `--thinking xhigh`, read-only via `omp`). Per `#543`, this must be a **complete independent review** covering both lenses (correctness/security + architecture/hygiene/docs) and all 6 contours against `target_base` `df433767`, including real-SQLite single-load verification, fresh mutations on the changed `auth.py` seams, workspace hygiene, and regression verification of `#561`/`#566` and all 8 `P-310` audit findings. No skipping, no delta-only shortcut, no fallback downgrade without operator approval.
        5. **Stop-loss**: One recovery cycle. If `p310-integration-4` rejects with any blocking defect or incomplete `P310-I8` remediation, stop and escalate to the operator rather than reopening again. Advance to `root:handoff` only on an unconditional `pass`.
    - 'Amendment to #573 section 2 (coordinator, fail-closed hardening): a verifier grants access only when it returns the literal True. Reason: the builder reproduced an authentication bypass on ASGI where an async auth_verifier returns a coroutine, which is truthy, so a wrong bearer from a non-loopback client reached a tool; base df433767 raised TypeError there. Apply `is True` at every place a verifier result is interpreted, on both transports, for bearer and session calls. Custom verifier authority is unchanged within its declared bool contract; other truthy values are refused. The README must state that auth_verifier is synchronous and must return True, and name the _sync helper. Recorded as existing behavior outside P-310: get_user may rotate the session row when SECRET_KEY_FALLBACKS holds the old key, and the MCP response cannot send the new cookie; Origin is evaluated in the early guard and again inside Django CSRF by design of the guard order (#327).'
    - |-
      P-310 polish, claim revision 5: P310-I8 (#570) per #573 section 2, amended by #575.

      DONE
      - One request and at most one SessionStore per POST. CSRF and the built-in staff check share them. A bearer, an early refusal, and a custom verifier with cookie CSRF open no store.
      - Both call sites of a custom verifier (bearer and session) admit only the literal True. test_verifier_admits_only_with_literal_true covers an async verifier returning False, one returning True, the exported async is_mcp_request_authorized, and the value 1, for bearer and session, on HTTP and ASGI: 401 and no tool call.
      - Live probe with real SQLite users, sessions, and get_user, HTTP and ASGI alike: staff 200 with 1 load, non-staff 401 with 1 load, for CSRF_USE_SESSIONS off and on. A missing user or session table gives 401.

      EXISTING BEHAVIOR, NOT CHANGED (#575)
      1. get_user may rotate the session row when SECRET_KEY_FALLBACKS holds the old key. The MCP response cannot send the new cookie, so the next request with the old cookie gets 401. Reproduced in the live probe.
      2. Origin is evaluated in the early guard and again inside Django CSRF for a session request that sends it, by design of the guard order (#327). Both use the same request; no database read.

      LIMITS
      3. The committed tests stub SessionStore.load and get_user, as #573 prescribes. Real users, the session hash, and real database errors are covered by the live probe only.
      4. A refused async verifier is never awaited, so Python prints its "never awaited" RuntimeWarning on the host. The new test filters that warning; production code does not close the coroutine.
      5. extract_cookie_value has no production caller now; #573 keeps the export.

      SAME CLASS ELSEWHERE: host callables whose result decides something (source read, no defect found)
      - resource and prompt callbacks: awaited when awaitable, then must be a dict with a strict JSON form, else -32603.
      - tools: awaited when awaitable, then must be a dict with a boolean ok; isError and the CLI exit code use ToolOutcome.ok only.
      - close_contextunity_runtimes: compared with `is not True`.
      - user attributes from a custom user model or auth backend: compared with `is True`, so an async or property-less object is refused.
      - the wrapped ASGI application: awaited; its return value is not used.
      - require_auth is a plain value, not a callable: a falsy non-bool disables authentication, and then only loopback clients are admitted.

      INTERMITTENT TEST, OLDER THAN THIS GATE
      test_outcome_agreement_matrix[run_async-raw20-ValueError] (10,000 nested lists) fails now and then: 2 of about 20 sequential runs here, 0 of 100 in a parallel comparison. The test file of 31b108e8, before any polish commit, fails on the same row in 1 of 100 runs (--randomly-seed=66, not deterministic). The outcome is correct. Garbage collection starts while the materializer is at the recursion limit, another object's finalizer gets RecursionError, and the pytest hook for unraisable exceptions reports it. Not changed. Possible test-only fix: collect garbage first and keep the collector off while that row runs.
    - 'P-310 polish, claim revision 7: closes the intermittent test of #577. Confirmed cause: a collection while the materializer is at the recursion limit runs finalizers of other objects, which fail; pytest reports them. Forced with gc.set_threshold(1, 1, 1) and self-renewing cyclic garbage: the 10,000-level row (all three tool forms) and test_tool_outcome_is_a_strict_frozen_model fail on every seed before the change and never after it. The collector is off only while that row runs and is restored in finally; no assertion changed. Other P-310 tests: the 256-level rows peak at 563 of 1000 frames, everything else at 73 or less. Production is unchanged: with 2000 failing finalizers, 210 calls over invoke_sync, invoke_async, cu_tools, MCP, HTTP and stdio answered exactly as without forcing (ValueError, CommandError, or redacted -32603). Python itself writes the finalizer error to stderr through sys.unraisablehook, and the cleanup of that unrelated object is lost.'
    deferred_findings:
    - |-
      P-310 reconcile, outside this run (owner: platform; not changed here):
      1. ADR-0020 section 3 says `ContextUnityDjangoConfig` in apps.py starts the background runtime in runserver and run_huey. Live code has `ContextUnityConfig`, which only registers the app and starts nothing. Decide between implementing it and amending the ADR.
      2. The FederatedToolkit example in packages/core/README.md reads `self.ctx.tenant_id`; the context field is `caller_tenant`. The stateful example itself names the BiDi executor and does not imply Django dispatch, so it is unchanged.
    review_summary: 'P-310 closed: integration_review passed on the final tree; DEF-019 and U2-006, U2-007, U2-030, U2-043, U2-049, U2-075, U2-092 completed; RETRO-006 written and validated.'
  metrics_summary:
    decisions_count: 33
    deferred_findings_count: 1
    failed_traces: 2
    passed_traces: 80
    schema_version: 1
    task_receipts_count: 3
    tasks_cancelled: 0
    tasks_completed: 3
    tasks_total: 3
    total_claims: 88
    total_review_cycles: 4
    total_traces: 83
---

# P-310: Django MCP Security, Async Tool Dispatch, and ASGI/WSGI Lifespan Hardening

## Outcome and Purpose

Close all seven Django `AUD-002` findings (`U2-006`, `U2-007`, `U2-030`, `U2-043`, `U2-049`,
`U2-075`, `U2-092`) plus `AUD-001` `DEF-019` (`packages/django/README.md` and
`packages/django/tests/test_tools_mcp_server.py`) in one strictly Django-owned, Wave-0-parallel
hardening milestone with zero overlap against `P-309`.

## Quantified Baseline and Target

- Live audit lint hits in `packages/django`: `AUDIT-SEC-NO-RAW-PROJECT-SECRET-ENV` (`1` -> `0`),
  `AUDIT-DJANGO-NO-UNTYPED-ENVELOPE-OK-BOOL` (`1` -> `0`), `AUDIT-DJANGO-NO-DISCARDED-RUNTIME-SHUTDOWN` (`2` -> `0`).
- Open findings closed: **7 `AUD-002` active findings** (`4 high`, `2 medium`, `1 low`) + **`AUD-001` `DEF-019`**.
- Parametrized security, dispatcher, and lifespan contract suites in `packages/django/tests/`
  kill mutations on every auth, Content-Type, origin, byte-cap, shutdown, and outcome guard.

## Governing Decisions

| Decision | Constraint for this specification |
| --- | --- |
| Owns `DEF-019` atomically | Removing raw `CU_PROJECT_SECRET` bearer breaks existing assertions in `test_tools_mcp_server.py` and invalidates `packages/django/README.md`; moving `DEF-019` from `P-309` to `P-310` keeps both specs Wave-0 parallel-safe with zero broken tests. |
| Dedicated MCP credential (ADR-0017) | Remove direct `CU_PROJECT_SECRET` reads from `django/tools/auth.py` and `cu_tools.py`; require an explicit dedicated MCP token/verifier, enforce `Content-Type: application/json`, and fail closed on non-loopback binds without auth. |
| Single typed outcome contract | Replace `envelope.get("ok") is False` vs `bool(envelope.get("ok"))` divergence with one validated typed outcome model shared by `ToolDispatcher`, `cu_tools`, and `mcp_server`. |

---

## Tasks in this specification

### task: django-mcp-auth-and-jsonrpc-hardening

```yaml
task_ref: django-mcp-auth-and-jsonrpc-hardening
target: 'Harden Django MCP HTTP authentication (Content-Type: application/json, CSRF/Origin/Host confinement, non-loopback fail-closed, raw CU_PROJECT_SECRET removal), enforce strict JSON-RPC 2.0 request-id validation, and close DEF-019 in README.md and test_tools_mcp_server.py (AUD-001 DEF-019; AUD-002 U2-006, U2-007, U2-092)'
scope:
- packages/django/README.md
- packages/django/src/contextunity/django/tools/auth.py
- packages/django/src/contextunity/django/tools/mcp_server.py
- packages/django/src/contextunity/django/management/commands/cu_tools.py
- packages/django/tests/test_tools_mcp_server.py
- packages/django/tests/test_mcp_security_and_contracts.py
tags:
- default
invariants:
- INV-DJANGO-MCP-EXPLICIT-AUTH
- INV-DJANGO-HONEST-LIFESPAN-AND-OUTCOMES
acceptance_criteria:
- 'GIVEN cookie-only auth, non-JSON Content-Type, invalid Origin/Host, raw CU_PROJECT_SECRET bearer, unauthenticated non-loopback host, or object/array/boolean JSON-RPC id WHEN dispatched to MCP HTTP endpoints THEN each case is rejected fail-closed with deterministic status/error codes, README.md and test_tools_mcp_server.py match the new auth contract with zero type: ignore suppressions, and AUDIT-SEC-NO-RAW-PROJECT-SECRET-ENV drops to 0 hits.'
contract_revision: 1
status: completed
receipt:
  run_id: P-310-20270101223051-3509991-1
  node_cursor: root:django-mcp-auth-and-jsonrpc-hardening.deliver
  gate_id: deliver
  worker_id: p310-deliver-t1
  claim_revision: 1
  contract_revision: 1
  candidate_tree: 6d0ce91992dbc2efde25d874664d56016bef76f2
  committed_oid: eec938010a329793b0c08654ef44863bdbb74246
  accepted_at: 2027-01-02T00:56:33.633Z
  rollup:
    verified_invariants:
      applicable:
      - INV-DJANGO-MCP-EXPLICIT-AUTH
      - INV-DJANGO-HONEST-LIFESPAN-AND-OUTCOMES
      verified: []
```

### task: django-async-dispatcher-and-outcome-contract

```yaml
task_ref: django-async-dispatcher-and-outcome-contract
target: Dispatch synchronous Django tools through thread-sensitive sync_to_async in ToolDispatcher and enforce one strict typed outcome boolean shared across ToolDispatcher, cu_tools CLI, and MCP server (AUD-002 U2-030, U2-075)
scope:
- packages/django/src/contextunity/django/tools/dispatcher.py
- packages/django/src/contextunity/django/management/commands/cu_tools.py
- packages/django/src/contextunity/django/tools/mcp_server.py
- packages/django/tests/test_dispatcher_async_and_lifespan.py
depends_on:
- django-mcp-auth-and-jsonrpc-hardening
tags:
- default
invariants:
- INV-DJANGO-ASYNC-SAFE-DISPATCH
- INV-DJANGO-HONEST-LIFESPAN-AND-OUTCOMES
acceptance_criteria:
- GIVEN synchronous and asynchronous tools (including sync Django ORM access) and malformed/ambiguous ok payloads WHEN invoked via invoke_async, invoke_sync, cu_tools, and MCP THEN sync tools execute safely off the event loop and both transports agree on ok/error status with 0 hits on AUDIT-DJANGO-NO-UNTYPED-ENVELOPE-OK-BOOL.
contract_revision: 1
status: completed
receipt:
  run_id: P-310-20270101223051-3509991-1
  node_cursor: root:django-async-dispatcher-and-outcome-contract.deliver
  gate_id: deliver
  worker_id: p310-deliver-t2
  claim_revision: 1
  contract_revision: 1
  candidate_tree: e2cc0ee260f9d8d3b8a8247c9e1a0921ce6c9cd4
  committed_oid: 4506505914d956f5a40a87b65c759a4cf0d52d48
  accepted_at: 2027-01-02T03:10:13.822Z
  rollup:
    verified_invariants:
      applicable:
      - INV-DJANGO-ASYNC-SAFE-DISPATCH
      - INV-DJANGO-HONEST-LIFESPAN-AND-OUTCOMES
      verified: []
```

### task: django-asgi-wsgi-lifespan-and-bounded-reads

```yaml
task_ref: django-asgi-wsgi-lifespan-and-bounded-reads
target: Offload synchronous ASGI lifespan callbacks, forward lifespan events to wrapped ASGI apps, cache PreparedProject, enforce bounded HTTP/stdio/CLI request reads, map callback errors to JSON-RPC -32603, and propagate False from close_contextunity_runtimes() to ASGI lifespan.shutdown.failed and WSGI teardown (AUD-002 U2-043, U2-049)
scope:
- packages/django/src/contextunity/django/asgi.py
- packages/django/src/contextunity/django/wsgi.py
- packages/django/src/contextunity/django/client.py
- packages/django/src/contextunity/django/tools/cli.py
- packages/django/src/contextunity/django/tools/mcp_server.py
- packages/django/tests/test_lifecycle.py
- packages/django/tests/test_dispatcher_async_and_lifespan.py
extended_scope:
- path: packages/django/README.md
  reason: README says the ASGI adapter consumes the lifespan scope; forwarding, teardown failure and request limits must be documented truthfully
- path: packages/django/src/contextunity/django/tools/dispatcher.py
  reason: 'Single owner for tool input lookup/validation vs tool-body error classification (R2-F2, #468)'
depends_on:
- django-async-dispatcher-and-outcome-contract
tags:
- default
invariants:
- INV-DJANGO-ASYNC-SAFE-DISPATCH
- INV-DJANGO-HONEST-LIFESPAN-AND-OUTCOMES
acceptance_criteria:
- GIVEN an ASGI/WSGI lifespan shutdown where close_contextunity_runtimes() returns False, a wrapped ASGI app handling lifespan, oversized HTTP/stdio/CLI payloads, or callback failures WHEN processed THEN ASGI emits lifespan.shutdown.failed, WSGI surfaces failure (updating test_lifecycle.py), lifespan forwards to wrapped apps, sync callbacks offload with PreparedProject cached, callback errors map to -32603, oversized payloads fail closed, and AUDIT-DJANGO-NO-DISCARDED-RUNTIME-SHUTDOWN drops to 0 hits.
contract_revision: 1
status: completed
receipt:
  run_id: P-310-20270101223051-3509991-1
  node_cursor: root:django-asgi-wsgi-lifespan-and-bounded-reads.deliver
  gate_id: deliver
  worker_id: p310-deliver-t3
  claim_revision: 1
  contract_revision: 3
  candidate_tree: 95f7d76579e1695551c8c2750c99918273359d22
  committed_oid: 511a891bca4201d7e27bc3492a8aa0510481d9b9
  accepted_at: 2027-01-02T08:09:46.220Z
  rollup:
    verified_invariants:
      applicable:
      - INV-DJANGO-ASYNC-SAFE-DISPATCH
      - INV-DJANGO-HONEST-LIFESPAN-AND-OUTCOMES
      verified: []
    review_summary: Delivered django-asgi-wsgi-lifespan-and-bounded-reads with candidate tree unchanged.
```
