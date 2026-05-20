# ContextWorkshop — Agent Instructions

Developer Experience (DX) Platform providing project scaffolding, dev MCP servers, documentation ingestion, and CI/CD pipelines generation.

## Always-On Invariants

1. **DX Focus Only**: Workshop is strictly for scaffolding, developer toolsets, and compiling templates. Never embed application or platform-level business logic.
2. **Universal Envelope**: All gRPC communication must use the standard `ContextUnit` envelope.
3. **Configuration Isolation**: Access settings through `WorkshopConfig`. Never use bare `os.environ` or `os.getenv()`.
4. **Tool Integrity**: Keep MCP tool wrappers in `mcp/tools/` lightweight. Delegate complex tasks (compiling, parsing) to helper compiler modules.

## Primary Skill Routing

Choose at most **1 primary skill** based on the target task:
- **Writing new features or modifying compilers** → `acdd-feature-development`
- **Implementing/verifying Python code & tests** → `tdd`
- **Python typing, schema validation, & Pydantic models** → `type-validation`
- **Debugging, traceback analysis, & fixing bugs** → `diagnose`
- **CI/CD, Ansible scripts, and deploy configs** → `manage-deployments`
- **File additions / structural updates** → `mempalace-files-changed`

## Workflow Routing Table (Slash Commands)

- **Documentation Standards** → [/documentation-standard](file:///.agents/workflows/documentation-standard.md)
