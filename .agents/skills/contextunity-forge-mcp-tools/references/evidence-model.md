# Evidence model

The generated SQLite index represents current-checkout syntax with repository-relative source locations.

## Primary nodes

| Kind | Evidence |
|------|----------|
| `component` | `packages/*`, `services/*`, or `extensions/*`; project name from `pyproject.toml` when present |
| `module`, `file` | supported source file and import identity |
| `class`, `function`, `test` | Python AST or bounded TypeScript/Vue declaration |
| `service`, `rpc`, `message` | proto declaration and request/response contract |
| `entrypoint` | supported CLI, route, or tool decorator |
| `config` | literal runtime env read |
| `permission` | literal scope shaped like `domain:action` |
| `declaration` | YAML key path; declaration only |

## Primary edges

| Kind | Direction | Meaning |
|------|-----------|---------|
| `contains`, `owns`, `defines` | owner → member | component/module ownership |
| `imports` | module → module/symbol | resolved import, including a unique explicit package re-export when statically proven |
| `calls` | function/test → function | unambiguous Python call target |
| `calls_rpc` | function → RPC | attribute call matches a unique RPC |
| `handles` | RPC → function | service handler matches a unique RPC |
| `tests` | test → function/RPC | test invokes resolved production evidence |
| `request_type`, `response_type` | RPC → message | resolved proto contract |
| `belongs_to_service` | RPC → service | proto ownership |
| `registers` | entrypoint → function | supported decorator registration |
| `reads_config` | function → config | supported runtime env read |
| `uses_permission` | function → permission | matching literal in function body |
| `declares` | module → declaration | YAML key-path heuristic |

Edges prove only the recorded syntax. They do not prove runtime reachability, correct authorization, gate semantics, payload safety, or test quality. `slice.complete` requires caller, handler, and test evidence, but remains an orientation result rather than Definition-of-Done proof.

Explicit top-level package re-exports resolve only when they terminate at one
canonical indexed symbol. Wildcard, missing, ambiguous, dynamic, nested, and
terminal-less cyclic exports fail closed. For `inspect`, a test-file helper can
be direct evidence while its exact/high-confidence test callers are reported as
bounded indirect paths. `indirect_test_count` can exceed the returned
`indirect_tests` sample; check truncation before completeness claims.

## Compact impact views

`impact --summary` groups node kinds and source-file paths by traversal depth;
`impact --paths-only` emits only unique source-file paths. Both retain explicit
node/edge counts, depth, limit, and truncation metadata. A truncated result is a
bounded orientation view, never evidence that omitted dependants do not exist.
When a node limit is reached, runtime, test, config and permission relationships
are admitted before structural import and ownership relationships.
