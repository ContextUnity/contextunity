---
id: P-102
title: "CLI Operator Credential Target Binding, Profile Defaults, Atomic Secret Files, and CLI Isolation Lint"
doc_type: contract
status: planned
services:
  - cli
  - core
release: "0.6"
owners:
  - packages/cli/src/contextunity/cli/client.py
  - packages/cli/src/contextunity/cli/config.py
  - packages/cli/src/contextunity/cli/commands/config.py
  - packages/core/src/contextunity/core/operator_credentials.py
depends_on: []
invariants:
  - "INV-CLI-CREDENTIAL-TARGET-BOUND: The CLI sends an operator bearer only to the endpoint recorded with that credential at login; an endpoint taken from a working-directory .env or another profile never receives it."
  - "INV-CLI-PROFILE-SINGLE-DEFAULT: Every CLI command resolves its profile through one default that matches the profiles written by login (local or remote); no command hard-codes a profile name the login flow never creates."
  - "INV-CLI-SECRET-FILE-ATOMIC: Operator credentials, CLI config secrets, and Ed25519 key files are written atomically with owner-only permissions; config show masks every secret field fully; no command requires a secret on argv."
  - "INV-CLI-ISOLATION: The CLI package imports only Core and SDK public surfaces; a lint rule rejects imports of service packages."
---

# CLI Operator Credential Target Binding, Profile Defaults, Atomic Secret Files, and CLI Isolation Lint

## Outcome and Purpose

Close the non-critical CLI findings from the 2026-12-03 audit (`K4`, `K10`,
`K13`, `X2`) in `0.6`, before later milestones add `tenant`, `shield`,
`worker`, `forge`, and `seed` command groups on top of the same credential and
profile plumbing. [P-101](P-101-cli-diagnostics-manifest-and-stream-hygiene.md)
owns secret-safe terminal output; this milestone owns where credentials go and
how they are stored.

Authority: [CLI architecture](../architecture/cli-architecture.md),
[ADR-0017](../adr/0017-auth-runtime-postures-and-signed-project-binding.md).

---

## Tasks in this milestone

### task: operator-credential-target-binding

```yaml
task_ref: operator-credential-target-binding
target: "Bind the operator bearer to the endpoint stored with the credential and refuse to send it to an endpoint resolved from a working-directory .env"
contract_revision: 1
depends_on: []
tags: [default]
scope:
  - packages/cli/src/contextunity/cli/client.py
  - packages/core/src/contextunity/core/config/env.py
  - packages/cli/tests/test_cli_config_isolation.py
status: planned
invariants:
  - "INV-CLI-CREDENTIAL-TARGET-BOUND"
acceptance_criteria:
  - "K4 (cli/client.py:33-49 + config/env.py:83-95): GIVEN a working directory whose .env points the router URL at another host WHEN an authenticated CLI command runs THEN the bearer is not sent and the command fails closed with a typed target-mismatch error."
```

### task: profile-default-alignment

```yaml
task_ref: profile-default-alignment
target: "Replace hard-coded --profile 'default' defaults with the single profile resolver used by login"
contract_revision: 1
depends_on: []
tags: [default]
scope:
  - packages/cli/src/contextunity/cli/commands/
  - packages/cli/tests/test_cli_config.py
status: planned
invariants:
  - "INV-CLI-PROFILE-SINGLE-DEFAULT"
acceptance_criteria:
  - "K10 (23 commands default --profile 'default', e.g. commands/cells.py:109): GIVEN an operator who logged in with the local or remote profile WHEN any command runs without --profile THEN it resolves the active login profile; an unknown profile fails closed with the list of known profiles."
```

### task: atomic-secret-files-and-masking

```yaml
task_ref: atomic-secret-files-and-masking
target: "Write operator credential, CLI config, and Ed25519 key files atomically with owner-only mode, mask every secret in config show, and read admin tokens from a file or stdin instead of argv"
contract_revision: 1
depends_on:
  - profile-default-alignment
tags: [default]
scope:
  - packages/core/src/contextunity/core/operator_credentials.py
  - packages/core/src/contextunity/core/ed25519.py
  - packages/cli/src/contextunity/cli/config.py
  - packages/cli/src/contextunity/cli/commands/config.py
  - packages/cli/tests/test_config_show.py
  - packages/core/tests/test_operator_auth.py
status: planned
invariants:
  - "INV-CLI-SECRET-FILE-ATOMIC"
acceptance_criteria:
  - "K13 (operator_credentials.py:191, cli config.py:71, ed25519.py:218): GIVEN a crash or concurrent write during a credential or key save WHEN the file is read back THEN it holds either the old or the new complete content with mode 0600."
  - "K13 (config show partial masking; --token on argv): GIVEN config show WHEN any secret-bearing field is present THEN it renders fully masked, and commands that took --token accept a file path or stdin instead."
```

### task: cli-isolation-lint

```yaml
task_ref: cli-isolation-lint
target: "Add an ACDD lint rule forbidding CLI imports of service packages and move the Router introspection contract the CLI needs into Core"
contract_revision: 1
depends_on: []
tags: [default]
scope:
  - .acdd/lint/rules.yaml
  - packages/cli/src/contextunity/cli/introspection_client.py
  - packages/cli/src/contextunity/cli/tui/
  - packages/core/src/contextunity/core/introspection.py
  - tests/contracts/test_cli_isolation.py
status: planned
invariants:
  - "INV-CLI-ISOLATION"
acceptance_criteria:
  - "X2 (no CLI isolation lint rule; CLI imports the Router introspection_contract): GIVEN packages/cli WHEN acdd lint --categories arch runs THEN zero imports of contextunity.router, .brain, .shield, .worker, or .forge remain and a new such import fails the lint."
```
