---
name: test-refactoring
description: Test Refactoring rules for ContextUnity.
---

> Fewer strong tests over many shallow tests.
> Test **behavior**, never test **messages**.

## Setup

```bash
uv add --dev pytest pytest-xdist pytest-testmon pytest-picked pytest-cov pytest-gremlins pytest-randomly pytest-timeout
```

```toml
[tool.pytest.ini_options]
testpaths = ["tests"]
addopts = ["-q", "--strict-markers", "--strict-config"]
markers = [
  "unit: fast isolated tests",
  "integration: database/filesystem/network tests",
  "e2e: full user/system flow tests",
  "slow: slow tests",
  "flaky: unstable tests that need investigation",
]
```

## Workflow

### 1. Baseline

```bash
uv run pytest --durations=30
```

Record: test count, failures, runtime, slowest tests. Never refactor blind.

### 2. Score each test

```text
+2 protects important behavior (denied/allowed, data integrity, state transition)
+2 fails when production code is meaningfully broken
+1 fast / covers edge case / documents behavior
-2 weak assertion (not None, status 200, len > 0) — but ONLY if stronger behavioral assert exists
-2 tests mock wiring instead of behavior
-2 duplicates another test / flaky / slow without reason
-1 tests implementation detail (error message text, log output, internal method name)
```

Decision: `3+` keep · `1-2` simplify/merge · `≤0` delete/rewrite · flaky → fix or quarantine

### 3. Classify assertions

**Behavioral assertions** — test what the system DOES:

```python
# Good: tests that permission is denied
assert result is not None              # denied (returned reason string)
assert result is None                  # allowed
assert result == "handler"             # request passed through
assert args[2] == grpc.StatusCode.UNAUTHENTICATED  # correct denial code
with pytest.raises(PermissionError):   # raises correct exception type
```

**Message assertions** — test what the system SAYS:

```python
# Bad: brittle, breaks on any text change, kills "equivalent" mutants
assert result == "missing permission: brain:write"
assert "token expired" in args[1]
with pytest.raises(SecurityError, match="targeting protected/local hostname"):
```

**Rule: never strengthen a behavioral assert into a message assert to chase kill rate.**
A mutant that changes `"missing permission: {perm}"` to `"XXmissing permission: {perm}XX"` is an *equivalent mutant* — it doesn't break security. Killing it makes tests brittle.

**Exception: `match=` in `pytest.raises` is acceptable** when the same exception type is raised for multiple distinct reasons and you need to verify the test triggers the *correct* code path (not just *any* exception). Even then, use a short keyword, not the full message.

### 4. Refactor

**Delete** tests that: only assert mock was called, only check `not None` when a stronger behavioral assert is possible, duplicate another test, test private details, pass when behavior is broken.

**Merge** repetitive cases:

```python
# Bad: test_slug_1(), test_slug_2(), test_slug_3() doing same thing
# Good:
@pytest.mark.parametrize(("value", "expected"), [
    ("Hello World", "hello-world"),
    ("Hello  World", "hello-world"),
])
def test_slugify(value, expected):
    assert slugify(value) == expected
```

**Replace MagicMock with high-fidelity fakes** for stateful dependencies:

```python
# Bad: MagicMock pretends to be Redis — any call "succeeds"
mock_redis = MagicMock()
mock_redis.get.return_value = b'{"key": "value"}'

# Good: FakeRedisDict enforces real JSON serialization and key patterns
class FakeRedisDict:
    def __init__(self):
        self._data = {}
    def set(self, key, value):
        self._data[key] = value
    def get(self, key):
        return self._data.get(key)
    def keys(self, pattern="*"):
        import fnmatch
        return [k for k in self._data if fnmatch.fnmatch(k, pattern)]
    def close(self):
        pass
```

FakeRedisDict catches mutations that MagicMock silently swallows: wrong key prefixes, broken JSON serialization, incorrect pattern matching.

**Use in-process servers for boundary tests:**

```python
# gRPC channel options test — runs in ~0.03s, no real network
@pytest_asyncio.fixture
async def echo_server(unused_tcp_port):
    server = grpc.aio.server()
    server.add_generic_rpc_handlers([EchoHandler()])
    server.add_insecure_port(f"127.0.0.1:{unused_tcp_port}")
    await server.start()
    yield f"127.0.0.1:{unused_tcp_port}"
    await server.stop(grace=0)

async def test_channel_accepts_large_payload(echo_server):
    channel = create_channel(echo_server)
    # 5MB payload exceeds default 4MB limit — proves options are applied
    response = await call(channel, b"x" * 5_000_000)
    assert response == b"x" * 5_000_000
```

If it runs under 0.5s in-memory, it's a unit test — keep it in the package. Don't exile fast tests to a separate integration suite.

### 5. Mutation testing (quality gate)

Mutation testing validates that tests catch real bugs. pytest-gremlins creates small source changes (mutants) and checks if tests fail.

> **NOT mutmut.** mutmut v3 is incompatible with PEP 420 namespace packages — it copies source to `mutants/` but editable installs always resolve the original, yielding 0% kill rate. pytest-gremlins uses **mutation switching** (instruments code in-place, toggles via env var) and works natively.

#### Running

```bash
# Single service — full run with caching + parallel
pytest --gremlins --gremlin-cache --gremlin-parallel --gremlin-workers=4 \
       --gremlin-batch --gremlin-executor=fork --gremlin-report=console \
       -o "addopts=" -q services/shield/tests/

# Changed services only (pre-commit hook)
scripts/gremlins-changed.sh
```

No per-service `pyproject.toml` config needed — pytest-gremlins is installed workspace-wide via root `pyproject.toml`.

Key flags:
- `--gremlin-cache` — skip unchanged code on re-runs (cold → cached: 44min → 10s)
- `--gremlin-parallel` + `--gremlin-workers=N` — parallel execution
- `--gremlin-batch` — batch mode (reduces subprocess overhead)
- `--gremlin-executor=fork` — fork-based execution (fastest on Linux)
- `-o "addopts="` — override default addopts to avoid flag conflicts

#### Interpreting results

| Status | Meaning | Action |
|--------|---------|--------|
| **Zapped** (killed) | Test detected the mutation | ✅ Good |
| **Survived** | Mutation didn't break any test | Write test or classify as equivalent |
| **Error** | Mutation caused import/runtime error | Usually equivalent — verify manually |

**Equivalent mutants (skip — do NOT write tests for these):**

```text
string constant ("foo" → "XXfooXX")        — error message text, nobody parses it
logger.info → logger.debug                  — log level is not behavior
decorator mutation (@staticmethod removed)  — usually equivalent
defensive code (except gaierror: pass)      — failsafe for impossible states
gRPC channel options (keepalive_time_ms)    — unless you have in-process boundary test
argparse CLI blocks (__main__)              — subprocess runner artifact, not logic gap
```

**Real mutants (strengthen test):**

```text
logic mutation (> → >=, True → False)       — fix: add boundary-value parametrized case
deleted return                               — fix: assert on return value
swapped function args                        — fix: use keyword args in test
condition negation (if x → if not x)         — fix: test both branches
```

**The trap: do NOT chase equivalent mutants to inflate kill rate.** A test that asserts `result == "missing permission: brain:write"` kills more mutants than `result is not None`, but it's testing the error message — not security. When someone refactors the message, the test breaks for no reason. That's brittleness, not strength.

Kill rate targets: security `>90%` (logic mutants only), domain `>80%`, infra `>60%`.

#### Baseline results (May 2026)

| Service | Tests | Mutants | Kill rate | Cold time |
|---------|------:|--------:|:---------:|----------:|
| Core    | 489   | 1,534   | **100%**  | 6m 8s     |
| Router  | 761   | 4,267   | **100%**  | 44m 30s   |
| Brain   | 338   | 2,639   | **100%**  | 12m 18s   |
| Worker  | 54    | 138     | **100%**  | 46s       |
| Shield  | 202   | 586     | **100%**  | 2m 7s     |

### 6. Validate

Run cheapest to most expensive:

```bash
uv run pytest --picked          # changed files only
uv run pytest --testmon         # affected tests only
uv run pytest -m unit -n auto   # all unit tests parallel
uv run pytest -n auto           # everything
scripts/gremlins-changed.sh     # mutation gate (last)
```

## Test Suite Shape

```text
70-85% unit/domain    — fast, isolated, behavior-focused
10-25% integration    — real boundaries (DB, filesystem, gRPC)
 1-5%  e2e            — critical user flows
```

**Integration ≠ slow.** In-process gRPC servers, FakeRedisDict, SQLite in-memory — these are all sub-second "integration" tests that belong in the package alongside unit tests. Only tests requiring real external services (actual Redis, real network, Docker) go in the root `tests/integration/` directory.

Rules:

```text
one behavior  → one test
one invariant → one parametrized test
one bug       → one regression test
one boundary  → one in-process integration test (if <0.5s, keep in package)
```

Avoid:

```text
one method → many shallow tests
one field  → separate trivial test
one mock   → separate test
coverage-driven test spam
kill-rate-driven message assertions
```

## Deletion Cases

Proven categories of tests safe to delete. Derived from 5 rounds of bulk pruning (354 tests removed, 35% reduction, zero regressions).

### Always delete

```text
Pydantic echo          — `test_frozen`, `test_rejects_extra_fields`, `test_forbid_extra`
                         Pydantic enforces these; not router logic.
Constructor defaults   — `Config()` then assert field == default_value.
                         Usage tests catch default changes.
Import/export audits   — `hasattr(module, "X")`, `assert "func" in __all__`.
                         Import sites and ruff catch missing exports.
Schema echo            — `ModelPart(text="x"); assert part.text == "x"`.
                         Re-states the model definition.
```

### Delete when duplicate exists

```text
Registration wiring    — `test_tool_registered`, `test_no_duplicate`, `test_requires_scope`
                         when `test_all_bindings_registered` already covers them.
Cross-file overlap     — `_resolve_tenant_id` tested in both helpers + contracts.
                         Keep behavioral version, delete reflection version.
Parametrized same-path — 5 tests with different inputs exercising the same branch.
                         Keep 2 boundary values, delete the rest.
Regex negative tests   — 3 reject tests where 1 + the accept test suffice.
```

### Delete with care (verify no coverage gap)

```text
Template YAML parroting — `test_has_3_nodes`, `test_edge_count`.
                          Mirrors the YAML file, not logic.
Prompt static content   — `assert "security" in system_prompt`.
                          Testing a string constant, not behavior.
Reflection contracts    — `hasattr(service, "check")`, `inspect.signature`.
                          Coupling to API shape, not behavior.
Config flag echo        — `DualReadHarness.should_run(enabled=False) == False`.
                          Tests the config model, not the harness logic.
Stdlib echo             — Testing `lru_cache`, `hmac.compare_digest`, `re.sub`.
                          The stdlib is not under test.
```


## Agent Protocol

```text
1. Baseline before editing (pytest --durations=30)
2. Score every suspicious test before touching it
3. Classify assertions: behavioral vs message — never promote message to behavioral
4. Prefer small diffs — never rewrite whole suite blindly
5. Delete weak tests, merge duplicates with parametrize
6. Replace MagicMock with high-fidelity fakes (FakeRedisDict, in-process servers)
7. Mark slow/integration/flaky explicitly
8. Run mutation testing as quality gate (pytest --gremlins)
9. Triage survived mutants: equivalent (skip) vs real (fix) — never chase kill rate
10. Validate cheapest first
12. Report results in format below
```

## Report Format

```markdown
## Summary
- Kept / Rewritten / Merged / Deleted:
- Marked slow/integration/flaky:
- Runtime before / after:
- Mutation kill rate (logic mutants only):

## Survived mutants
### Equivalent (skipped — not action items)
### Real (action items — need stronger tests)
## Why these tests remain
## Deleted / rewritten because
## Risks
```