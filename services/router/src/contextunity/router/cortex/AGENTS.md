# Router Cortex

Read the Router [service instructions](../../../../AGENTS.md) and
[architecture](../../../../../../docs/architecture/router-architecture.md).
Cortex validates manifests, compiles graphs, and executes them with verified
tenant and token context.

- Build nodes through the compiler and platform-tool registry.
- Enter execution through the secure graph boundary and dispatcher.
- Resolve project, graph, and node tenant scopes in narrowing order.
- Keep `secure_node` as the prompt, token, and tool-execution boundary.
- Keep public imports explicit; `cortex.services` exports no facade.
- Add focused compile, scope, tool-gateway, and runtime tests under
  `services/router/tests/unit/cortex`.
