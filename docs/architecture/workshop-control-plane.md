# Workshop Control Plane & DX Architecture

ContextWorkshop is the developer experience (DX) platform, project scaffolding runner, and template compiler for the ContextUnity ecosystem.

---

## Directory Layout

The physical codebase of the Workshop service is organized as follows:

```
services/workshop/src/contextunity/workshop/
├── __main__.py              # Entrypoint (FastMCP server or CLI commands)
├── cli.py                   # CLI commands (Typer)
├── config.py                # WorkshopConfig (Pydantic settings)
│
├── core/                    # Core exception definitions and routing
│   └── exceptions.py        # Workshop service exceptions
│
├── mcp/                     # MCP diagnostic & dev tools
│   ├── server.py            # FastMCP server
│   └── tools/
│       ├── devtools.py      # Developer tooling
│       ├── ingestion.py     # Documentation ingestion
│       ├── docs.py          # Docs generation tools
│       └── schemas.py       # Tool schemas
│
└── compiler/                # Scaffolding template compiler
    ├── parser.py            # Scaffolding YAML parser
    └── codegen.py           # Python and YAML code generation engine
```

---

## Core Responsibilities

* **Project Scaffolding**: Automatically creates project directories, manifests, and deployment templates.
* **Developer MCP Server**: Exposes diagnostic and dev tools (document ingestion, devtools) via FastMCP.
* **Template Compiler**: Parses configurations and compiles template files into target files using its codegen engine.
* **Infrastructure & CI/CD**: Generates CI/CD deployment files and templates (e.g. Google Cloud, Ansible configs).
* **Visual Graph Builder (Future/Extension)**: Offers visual graph layouts using React Flow interfaces and FastAPI backends orchestrating resources.

---

## Technical Constraints & Invariants

1. **DX Focus Only**: Workshop is strictly for scaffolding, developer toolsets, and compiling templates. Never embed application or platform-level runtime business logic.
2. **Universal Envelope**: All gRPC communication must use the standard `ContextUnit` envelope.
3. **Configuration Isolation**: Access settings through `WorkshopConfig`. Never use bare `os.environ` or `os.getenv()`.
4. **Tool Integrity**: Keep MCP tool wrappers in `mcp/tools/` lightweight. Delegate complex tasks (compiling, parsing) to helper compiler modules.
5. **Credential Protection**: Deployment configs and scripts require high-privilege credentials. These credentials must never be written to files, and must reside exclusively in environment variables or vault systems.

---

## Golden Paths & Runbooks

### 1. Adding an MCP Tool
1. Create a tool function in `mcp/tools/` with the `@mcp.tool()` decorator.
2. Import and register the tool function in `mcp/server.py`.
3. Add corresponding tests in `tests/test_mcp.py`.

### 2. Adding a CI/CD Template
1. Create the new template file under `cicd/<platform>/`.
2. Update the compiler codegen (`compiler/codegen.py`) to reference the new template.
3. Document the usage in the project's README/documentation.
