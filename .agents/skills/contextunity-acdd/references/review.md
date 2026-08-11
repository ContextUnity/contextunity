# Review (ContextUnity)

Load only after the intended diff and required pre-review gates are stable.
Review never substitutes for runtime, negative, parity, or exact-gate evidence.

## Launch (read the adapter — do not search)

1. Open [`.acdd/review.yaml`](../../../.acdd/review.yaml). That file is the
   **only** `review/v1` host launch template. Do not codebase-search for
   `pi`, `pi-review`, or another adapter.
2. **Shell transport (mandatory):** do **not** start or wait for review under
   the lean-ctx shell wrapper (`lean_ctx_ctx_shell` / shadow-wrapped shell with
   the default ~120s timeout). That kill → re-launch loop is a process failure,
   not a contract finding. Use host native Shell, or `ctx_shell` only with an
   explicit large `timeout_ms`.    Prefer the adapter's `--no-wait` so the launcher
   returns immediately; then **poll `status` every 60–120 seconds** (short
   commands only — not a tight loop, not multi-minute silence) until the
   lifecycle is terminal or a clear startup/recovery failure.
3. Build the plugin once from its checkout (not while a review is active):

   ```bash
   cd ../plugins/pi-review-agents && npm run build
   ```

4. Write `.acdd/artifacts/pi-review-request.json` (path fixed by the adapter):

   ```json
   {
     "launchMode": "review-only",
     "uiMode": "tui",
     "intent": {
       "kind": "prompt",
       "text": "<composed CODE REVIEW ONLY prompt + SCOPE>"
     },
     "invocation": {
       "mode": "standard",
       "scope": { "paths": ["."], "includeUntracked": true }
     }
   }
   ```

   Narrow `scope.paths` when the settled Build write-set is smaller than `.`.
   Use `uiMode: "headless"` only when the user or owner adapter requires it.
5. From **this** git root, run the adapter `argv` exactly (expand nothing else):

   ```bash
   node ../plugins/pi-review-agents/bin/pi-review.mjs start \
     --cwd . \
     --json .acdd/artifacts/pi-review-request.json \
     --no-wait --human
   ```

   Do **not** substitute “resident Pi” / interactive Pi session for this argv,
   and do not re-run the same wrapped launch after a 120s wrapper kill — recover
   the existing `reviewId` from status artifacts instead.
6. Capture `reviewId`. Before claiming review started, read
   `request/resolved.json`, `repository/review-workspace.json`, and
   `status/current.json` under the plugin state for that id. Then keep
   polling those / `pi-review status` on a **60–120s** cadence until terminal.
   Unavailable reviewers are degraded coverage, never a clean pass.
7. When the host is terminal, preserve raw responses and register with
   `acdd review` (create author/reviewer UUIDs for the transcript). Do not
   require a Pi scope that also covers `../planner/`.

Dead templates — do **not** use:

- `pi --print …` (that is Planner `contract-verify`, not Code review)
- `node …/pi-review.mjs --print …` (CLI has no `--print` mode)
- Searching the workspace for “how to run pi”
- Launching or waiting on review inside lean-ctx’s default shell timeout

Full CLI/lifecycle detail: workspace
[`pi-review-agents`](../../../../plugins/pi-review-agents/skills/pi-review-agents/SKILL.md)
skill (Reliable CLI → TUI). Prefer the adapter argv above when delivering
`review/v1`.

## Scope

Generate `SCOPE` as the deterministic union of:

- changed code/test/config/generated/dependency paths;
- every matrix `change` and `prove unchanged` owner;
- canonical types, serializers/transports, strict validators, storage codecs and
  direct writes;
- import/export/cache/spool/fallback/retry/replay/migration paths;
- lifecycle owners, legacy callers/schema versions, projections, and negative
  tests.

## Local adversarial review

Before multi-model review:

1. Run `ctx_review(action="diff-review", path=<current git diff>, depth=3)`.
2. Run `ctx_callgraph(action="risk", depth<=3)` for each changed public or
   boundary symbol.
3. Inspect every reported caller and candidate finding in live source. Add
   relevant callers, validators, persistence/config owners, and negative tests
   to `SCOPE`.

Use lean-ctx results to choose what to inspect. Report a finding only when live
source proves an exact location, reachable failure scenario, root cause, owning
boundary, and required regression test.

Then run a local `/skill:code-review diff` (or equivalent) before the adapter
host launch. Request Changes for every actionable correctness or security gap.

```text
Review SCOPE.

Pass 1 — security and authority
- authorization versus accounting evidence;
- tenant/run/graph/node/attempt isolation and cross-scope rejection;
- raw content, PII, secrets, referential integrity, and fail-closed behavior.

Pass 2 — legacy and identity
- existing callers, schema versions, import/export, and compatibility behavior;
- direct/fallback/spool/cache identity and return-contract parity;
- primitive IDs whose meaning changes by path.

Pass 3 — architecture
- canonical aggregate validation before every write;
- state ownership across request/task/context creation, propagation, and cleanup;
- root/nested aggregate closure and policy/budget propagation;
- validation parity across direct write, import/export, cache, spool, fallback,
  retry, replay, migration, and legacy paths.

Do not treat green tests or typing as proof. For each finding report exact
file:line evidence, failure/exploit scenario, root cause, owning boundary,
required regression test, and verdict.
```

Fix accepted findings at the owning boundary, run their narrow regressions, and
rerun every invalidated gate receipt.

## Complete code review

After source, tests, configuration, generated artifacts, and release proofs
settle, run **Launch** above. Message / `intent.text` must begin with
`CODE REVIEW ONLY` and include `SCOPE`. Follow the host lifecycle until
terminal; after accepted fixes and their regression gates, launch a **new**
independent review (new request JSON + new `acdd review` transcript id) on the
same scope — do not treat local green as a substitute.

Inline `review` evidence records the adapter, review session UUID, independent
provenance, terminal verdict, current input fingerprint, authority/caller/impact
coverage, bounded findings, dispositions, and residual blockers. Do not copy Pi
transcripts. The audit adapter publishes only a selected final code-review
report.

## Exit

Proceed to handoff only when no accepted, residual, or regression finding
remains and every finding-invalidated receipt is current.
