# Commerce Gardener operations

**Owner:** `extensions/commerce`. This reference routes operators to the live
Commerce implementation; it does not define a second Gardener contract.

## Runtime path

The `gardener` Django command resolves the project Router token and invokes the
Router-owned `gardener` graph. Its accepted options are defined by
`harvester/management/commands/gardener.py`:

```text
gardener --brand <brand> [--source dealer|oscar] [--batch <n>] [--clear]
```

Run it through the host Django project's `manage.py`; the Commerce extension
itself does not ship a `manage.py` executable. `--clear` removes existing v2
normalization marks before dispatch and therefore mutates product state.

## Source authorities

- command and flags: `extensions/commerce/src/contextunity/commerce/harvester/management/commands/gardener.py`
- Router token/tenant resolution: `extensions/commerce/src/contextunity/commerce/pim/router_dispatch.py`
- Gardener graph/tool behavior: `extensions/commerce/src/contextunity/commerce/mcp/tools/gardener*.py`
- domain operating rules: `extensions/commerce/AGENTS.md`

Before changing behavior, inspect the Router graph caller, the Dealer/Oscar
persistence boundary, and the focused tests returned by task-scoped source
orientation. Do not revive removed `gardener_normalize_*` commands or an
unverified `GardenerService` API.

## Verification

Use the command's Django help as the operator contract, run a dry/local fixture
where the host project supports one, and test the exact source (`dealer` or
`oscar`) plus Router failure behavior. Record state-clearing and external-model
side effects in the task evidence.
