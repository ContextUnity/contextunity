# ContextRouter

Generated from Python AST and docstrings with Griffe.

Component: `services-router`
Package: `contextunity.router`
Code path: `services/router`
Role: Graph compiler/runtime, model/tool routing, federated execution, telemetry, privacy masking.

Modules: `382`  
Public classes/functions/methods: `1022`

## `contextunity.router`

Path: `services/router/src/contextunity/router/__init__.py`

contextunity.router - Distributed AI routing layer.

## `contextunity.router.api`

Path: `services/router/src/contextunity/router/api/__init__.py`

Router HTTP/REST API module — Django views for webhook and admin endpoints.

## `contextunity.router.cli`

Path: `services/router/src/contextunity/router/cli/__init__.py`

CLI entrypoints.

## `contextunity.router.cli.__main__`

Path: `services/router/src/contextunity/router/cli/__main__.py`

Typer-enhanced CLI entrypoint for contextunity.router with beautiful error output.

## `contextunity.router.cli.app`

Path: `services/router/src/contextunity/router/cli/app.py`

Main Typer application root — registers all CLI subcommands (serve, local, token, etc.).

### Function `cli`

```python
cli(verbose: Annotated[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': 'cli', 'name': 'bool'}, {'arguments': ["'--verbose'", "'-v'", {'cls': 'ExprKeyword', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'cli', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}, 'name': 'help', 'value': "'Enable verbose logging'"}], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'cli', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}], 'implicit': True}] = False, config_path: Annotated[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprBinOp', 'left': {'cls': 'ExprName', 'member': 'cli', 'name': 'Path'}, 'operator': '|', 'right': 'None'}, {'arguments': ["'--config'", {'cls': 'ExprKeyword', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'cli', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}, 'name': 'help', 'value': "'Path to settings.toml'"}, {'cls': 'ExprKeyword', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'cli', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}, 'name': 'exists', 'value': 'True'}, {'cls': 'ExprKeyword', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'cli', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}, 'name': 'dir_okay', 'value': 'False'}], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'cli', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}], 'implicit': True}] = None) -> None
```

Bootstrap logging, suppress noisy libraries, and load layered config before any subcommand runs.

### Function `main`

```python
main() -> None
```

Main entrypoint.

## `contextunity.router.cli.commands`

Path: `services/router/src/contextunity/router/cli/commands/__init__.py`

Automatic CLI command discovery.

### Function `discover_builtin_commands`

```python
discover_builtin_commands() -> None
```

Discover and import all modules in the cli package to trigger registration.

## `contextunity.router.cli.models`

Path: `services/router/src/contextunity/router/cli/models.py`

Models CLI commands for testing and validation.

### Function `generate`

```python
generate(model: Annotated[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': 'generate', 'name': 'str'}, {'arguments': ['...', {'cls': 'ExprKeyword', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'generate', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}, 'name': 'help', 'value': "'Model key, e.g. vertex/gemini-2.5-flash'"}], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'generate', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}], 'implicit': True}], prompt: Annotated[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': 'generate', 'name': 'str'}, {'arguments': ['...', {'cls': 'ExprKeyword', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'generate', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}, 'name': 'help', 'value': "'Text prompt to send'"}], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'generate', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}], 'implicit': True}] = 'Say hello in one short sentence.', stream: Annotated[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': 'generate', 'name': 'bool'}, {'arguments': [{'cls': 'ExprKeyword', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'generate', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}, 'name': 'help', 'value': "'Enable streaming output'"}], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'generate', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}], 'implicit': True}] = True) -> None
```

Quick smoke test for an LLM model.

### Function `test_multimodal`

```python
test_multimodal(provider: Annotated[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprBinOp', 'left': {'cls': 'ExprName', 'member': 'test_multimodal', 'name': 'str'}, 'operator': '|', 'right': 'None'}, {'arguments': [{'cls': 'ExprKeyword', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'test_multimodal', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}, 'name': 'help', 'value': "'Test specific provider (default: all)'"}], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'test_multimodal', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}], 'implicit': True}] = None, modality: Annotated[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprBinOp', 'left': {'cls': 'ExprName', 'member': 'test_multimodal', 'name': 'str'}, 'operator': '|', 'right': 'None'}, {'arguments': [{'cls': 'ExprKeyword', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'test_multimodal', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}, 'name': 'help', 'value': "'text, image, audio, video, or stream'"}], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'test_multimodal', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}], 'implicit': True}] = None) -> None
```

Run multimodal capability tests across LLM providers.

## `contextunity.router.cli.registry`

Path: `services/router/src/contextunity/router/cli/registry.py`

CLI command registry.

### Function `iter_commands`

```python
iter_commands() -> Iterator[tuple[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': 'iter_commands', 'name': 'str'}, {'cls': 'ExprBinOp', 'left': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'iter_commands', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Typer'}]}, 'operator': '|', 'right': {'cls': 'ExprName', 'member': 'iter_commands', 'name': 'TyperCommand'}}], 'implicit': True}]]
```

Yield ``(name, app)`` pairs for all registered CLI command groups.

### Function `register_command`

```python
register_command(name: str, app: | TyperCommand) -> None
```

Add *app* to the global command map under *name* for later mounting by the CLI root.

## `contextunity.router.cli.serve`

Path: `services/router/src/contextunity/router/cli/serve.py`

CLI ``serve`` command — starts the ContextRouter gRPC server.

### Function `serve`

```python
serve()
```

Start the ContextRouter gRPC service.

## `contextunity.router.core`

Path: `services/router/src/contextunity/router/core/__init__.py`

Core framework primitives for contextunity.router.

## `contextunity.router.core.brain_token`

Path: `services/router/src/contextunity/router/core/brain_token.py`

Router → Brain service token factory.

### Function `get_brain_service_token`

```python
get_brain_service_token(allowed_tenants: Iterable[str]) -> ContextToken
```

Return a cached ContextToken for Router → Brain calls.

## `contextunity.router.core.config`

Path: `services/router/src/contextunity/router/core/config/__init__.py`

Modular configuration system for contextunity.router.

## `contextunity.router.core.config.main`

Path: `services/router/src/contextunity/router/core/config/main.py`

Main configuration class that combines all config modules.

### Class `RouterConfig`

```python
class RouterConfig
```

Main configuration class for contextunity.router.

### Function `load_config`

```python
load_config(config_path: str | None = None) -> RouterConfig
```

Load router config through the unified config loader.

## `contextunity.router.core.config.models`

Path: `services/router/src/contextunity/router/core/config/models.py`

Model and LLM configuration — Pydantic schemas for provider selection, fallback chains, and response formats.

### Class `LLMConfig`

```python
class LLMConfig
```

Provider-agnostic LLM request controls.

### Class `ModelSelector`

```python
class ModelSelector
```

Model selection + fallback for a single RAG component.

### Class `ModelsConfig`

```python
class ModelsConfig
```

Default model and embedding selection with optional fallback chain.

### Class `PrivacyConfig`

```python
class PrivacyConfig
```

Router-local privacy controls (PII session, encryption TTL).

### Class `RouterSection`

```python
class RouterSection
```

Router service instance configuration (tenants, feature flags, graph).

## `contextunity.router.core.config.providers`

Path: `services/router/src/contextunity/router/core/config/providers.py`

Provider configurations for external services.

### Class `AnthropicConfig`

```python
class AnthropicConfig
```

Anthropic API configuration (Claude models).

### Class `GeminiConfig`

```python
class GeminiConfig
```

Google AI Studio (Gemini) API configuration.

### Class `GoogleCSEConfig`

```python
class GoogleCSEConfig
```

Google Programmable Search Engine (CSE) configuration.

### Class `GroqConfig`

```python
class GroqConfig
```

Groq API configuration (LPU-accelerated inference).

### Class `HuggingFaceHubConfig`

```python
class HuggingFaceHubConfig
```

Hugging Face Inference API configuration.

### Class `InceptionConfig`

```python
class InceptionConfig
```

Inception Labs API configuration (Mercury-2 diffusion LLM).

### Class `LangfuseConfig`

```python
class LangfuseConfig
```

Langfuse observability platform configuration.

### Class `LocalOpenAIConfig`

```python
class LocalOpenAIConfig
```

Base URLs for local OpenAI-compatible servers.

### Class `OpenAIConfig`

```python
class OpenAIConfig
```

OpenAI API configuration (GPT and reasoning models).

### Class `OpenRouterConfig`

```python
class OpenRouterConfig
```

OpenRouter API configuration (multi-provider gateway).

### Class `PerplexityConfig`

```python
class PerplexityConfig
```

Perplexity API configuration (LLM with search).

### Class `PluginsConfig`

```python
class PluginsConfig
```

User plugin directories to scan eagerly (explicit opt-in).

### Class `PostgresConfig`

```python
class PostgresConfig
```

PostgreSQL connection and vector storage configuration.

### Class `RunPodConfig`

```python
class RunPodConfig
```

RunPod serverless endpoint configuration.

### Class `SerperConfig`

```python
class SerperConfig
```

Serper API configuration (Google Search).

### Class `VertexConfig`

```python
class VertexConfig
```

Google Cloud Vertex AI configuration (LLM and Discovery Engine).

## `contextunity.router.core.config.security`

Path: `services/router/src/contextunity/router/core/config/security.py`

Security configuration for contextunity.router.

### Class `SecurityConfig`

```python
class SecurityConfig
```

Security settings for contextunity.router.

### Class `SecurityPoliciesConfig`

```python
class SecurityPoliciesConfig
```

Security policies for data access control.

## `contextunity.router.core.context`

Path: `services/router/src/contextunity/router/core/context.py`

ContextVar-based runtime context for access tokens and provenance accumulation during graph execution.

### Function `append_provenance`

```python
append_provenance(item: str | tuple[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': 'append_provenance', 'name': 'str'}, '...'], 'implicit': True}]) -> None
```

Append a provenance step (node name, Shield path, or PII tag) to the active accumulator.

### Function `get_accumulated_provenance`

```python
get_accumulated_provenance() -> list[str | tuple[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': 'get_accumulated_provenance', 'name': 'str'}, '...'], 'implicit': True}]]
```

Return a snapshot of all provenance entries collected in the current contextvar scope.

### Function `get_current_access_token`

```python
get_current_access_token() -> ContextToken | None
```

Return the active ``ContextToken`` from the ``_current_access_token`` contextvar, or ``None`` if unset.

### Function `init_provenance_accumulator`

```python
init_provenance_accumulator() -> Token[list[str | tuple[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': 'init_provenance_accumulator', 'name': 'str'}, '...'], 'implicit': True}]] | None]
```

Set a fresh empty list into the ``_provenance_accumulator`` contextvar and return the reset token.

### Function `require_access_token`

```python
require_access_token() -> ContextToken
```

Get the current access token or raise SecurityError.

### Function `reset_current_access_token`

```python
reset_current_access_token(token_ref: Token[ContextToken | None]) -> None
```

Restore ``_current_access_token`` to its previous value via the contextvar reset token.

### Function `reset_provenance_accumulator`

```python
reset_provenance_accumulator(token_ref: Token[list[str | tuple[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': 'reset_provenance_accumulator', 'name': 'str'}, '...'], 'implicit': True}]] | None]) -> None
```

Restore ``_provenance_accumulator`` to its previous state via the contextvar reset token.

### Function `set_current_access_token`

```python
set_current_access_token(token: ContextToken) -> Token[ContextToken | None]
```

Set access token in current async context.

## `contextunity.router.core.exceptions`

Path: `services/router/src/contextunity/router/core/exceptions.py`

Exception hierarchy for contextunity.router.

### Class `ContextrouterError`

```python
class ContextrouterError
```

Base exception for contextunity.router.

### Class `RouterConnectorError`

```python
class RouterConnectorError
```

Data connector failure in router context.

### Class `RouterGraphBuilderError`

```python
class RouterGraphBuilderError
```

Graph compilation or validation failed.

### Class `RouterIntentDetectionError`

```python
class RouterIntentDetectionError
```

Intent classification failed.

### Class `RouterLLMError`

```python
class RouterLLMError
```

LLM invocation failed (model unavailable, rate-limited, malformed response).

### Class `RouterPIIError`

```python
class RouterPIIError
```

Privacy (PII/anonymization) service failure.

### Class `RouterPluginError`

```python
class RouterPluginError
```

Router plugin failed.

### Class `RouterRegistryError`

```python
class RouterRegistryError
```

Graph or agent registry operation failed.

### Class `RouterRetrievalError`

```python
class RouterRetrievalError
```

Knowledge retrieval pipeline failed.

### Class `RouterStorageError`

```python
class RouterStorageError
```

Storage/provider backend failure.

### Class `RouterStreamError`

```python
class RouterStreamError
```

Stream execution failed.

### Class `RouterToolTimeout`

```python
class RouterToolTimeout
```

Federated tool execution timed out.

### Class `RouterValidationError`

```python
class RouterValidationError
```

Input validation or configuration format failure.

## `contextunity.router.core.flow_manager`

Path: `services/router/src/contextunity/router/core/flow_manager.py`

Flow orchestration: Connector -> Transformer(s) -> Provider.

### Class `FlowConfig`

```python
class FlowConfig
```

Configuration for a specific data processing flow.

### Class `FlowManager`

```python
class FlowManager
```

Orchestrate a Connector → Transformer chain → Provider (sink) pipeline per ``FlowConfig``.

### Class `FlowResult`

```python
class FlowResult
```

Outcome of a flow execution — item count and per-item sink results.

## `contextunity.router.core.flow_manager.FlowManager`

Path: `services/router/src/contextunity/router/core/flow_manager.py`

### Function `run`

```python
run(flow: FlowConfig, token: ContextToken) -> FlowResult
```

Execute the connect → transform → sink pipeline for *flow* and return aggregated results.

## `contextunity.router.core.interfaces`

Path: `services/router/src/contextunity/router/core/interfaces.py`

Core interfaces (ABCs + Protocols).

### Class `BaseAgent`

```python
class BaseAgent
```

Base class for LangGraph nodes (strict: nodes are classes).

### Class `BaseProvider`

```python
class BaseProvider
```

Sinks: accept ContextUnit and persist/return it somewhere.

### Class `IRead`

```python
class IRead
```

Read interface for providers.

### Class `IWrite`

```python
class IWrite
```

Write interface for providers.

## `contextunity.router.core.interfaces.BaseAgent`

Path: `services/router/src/contextunity/router/core/interfaces.py`

### Function `process`

```python
process(state: GraphState) -> StateUpdate
```

Execute agent logic on the current graph state.

## `contextunity.router.core.interfaces.BaseProvider`

Path: `services/router/src/contextunity/router/core/interfaces.py`

### Function `sink`

```python
sink(unit: ContextUnit) -> None
```

Persist a ContextUnit to the target storage.

## `contextunity.router.core.interfaces.IRead`

Path: `services/router/src/contextunity/router/core/interfaces.py`

### Function `read`

```python
read(query: str, limit: int = 5, filters: JsonDict | None = None) -> list[ContextUnit]
```

Retrieve ContextUnits matching a query.

## `contextunity.router.core.interfaces.IWrite`

Path: `services/router/src/contextunity/router/core/interfaces.py`

### Function `write`

```python
write(data: ContextUnit) -> None
```

Persist a ContextUnit to the underlying store.

## `contextunity.router.core.memory`

Path: `services/router/src/contextunity/router/core/memory.py`

Memory manager — orchestrates Semantic, Episodic, and Entity memory layers.

### Class `MemoryManager`

```python
class MemoryManager
```

Orchestrates Semantic, Episodic, and Entity memory layers.

## `contextunity.router.core.memory.MemoryManager`

Path: `services/router/src/contextunity/router/core/memory.py`

### Function `compile_context`

```python
compile_context(user_id: str, query: str, session_id: str | None = None, tenant_id: str = 'default') -> str
```

Assemble a system context block from multiple memory layers.

### Function `record_episode`

```python
record_episode(user_id: str, content: str, session_id: str, metadata: JsonDict | None = None, tenant_id: str = 'default') -> str
```

Persist a new interaction to episodic memory via Brain.

### Function `upsert_user_fact`

```python
upsert_user_fact(user_id: str, key: str, value: WireValue, confidence: float = 1.0, tenant_id: str = 'default') -> None
```

Store a persistent fact about the user.

## `contextunity.router.core.plugins`

Path: `services/router/src/contextunity/router/core/plugins.py`

Plugin manifest and context for contextunity.router plugin system.

### Class `PluginCapability`

```python
class PluginCapability
```

Capabilities a plugin can request.

### Class `PluginContext`

```python
class PluginContext
```

Mediated access to contextunity.router.services.

### Class `PluginManifest`

```python
class PluginManifest
```

Plugin manifest parsed from plugin.yaml.

### Function `get_loaded_plugins`

```python
get_loaded_plugins() -> dict[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': 'get_loaded_plugins', 'name': 'str'}, {'cls': 'ExprName', 'member': 'get_loaded_plugins', 'name': 'PluginContext'}], 'implicit': True}]
```

Return all loaded plugins.

### Function `load_manifest`

```python
load_manifest(plugin_dir: Path) -> PluginManifest | None
```

Parse and validate ``plugin.yaml`` (or ``.yml``) from *plugin_dir*; return ``None`` if absent.

### Function `load_plugin`

```python
load_plugin(plugin_dir: Path) -> PluginContext | None
```

Load a plugin from a directory with manifest.

### Function `reset_plugins`

```python
reset_plugins() -> None
```

Reset the plugin registry (for testing).

## `contextunity.router.core.plugins.PluginContext`

Path: `services/router/src/contextunity/router/core/plugins.py`

### Function `register_connector`

```python
register_connector(name: str, cls: type[BaseConnector]) -> None
```

Register a connector class under *name* (requires the ``connectors`` capability).

### Function `register_graph`

```python
register_graph(name: str, builder: RunnableGraphFactory | ZeroArgGraphThunk) -> None
```

Register a graph builder under *name* (requires the ``graphs`` capability).

### Function `register_provider`

```python
register_provider(name: str, cls: type[BaseProvider]) -> None
```

Register a provider class under *name* (requires the ``providers`` capability).

### Function `register_tool`

```python
register_tool(tool_instance: BaseTool) -> None
```

Register a LangChain tool (requires the ``tools`` capability).

### Function `register_transformer`

```python
register_transformer(name: str, cls: type[BaseTransformer]) -> None
```

Register a transformer class under *name* (requires the ``transformers`` capability).

### Function `summary`

```python
summary() -> JsonDict
```

Return a summary of what this plugin registered.

## `contextunity.router.core.plugins.PluginManifest`

Path: `services/router/src/contextunity/router/core/plugins.py`

### Function `validate_entry_point`

```python
validate_entry_point(cls, v: str) -> str
```

Reject entry points with path traversal or non-``.py`` extensions.

## `contextunity.router.core.registry`

Path: `services/router/src/contextunity/router/core/registry.py`

Simplified registry system with factory pattern.

### Class `ComponentFactory`

```python
class ComponentFactory
```

Static factory resolving component names to instances via dynamic registries with built-in fallbacks.

### Class `ComponentFactoryFn`

```python
class ComponentFactoryFn
```

Dynamic plugin factory registered at import time (registry boundary).

### Class `Registry`

```python
class Registry
```

Key-value store for dynamic component hot-swapping.

### Class `ZeroArgGraphThunk`

```python
class ZeroArgGraphThunk
```

Legacy graph registration: bare ``def builder(): ...`` with no ``build()`` method.

### Function `as_runnable_graph_factory`

```python
as_runnable_graph_factory(builder: RunnableGraphFactory | ZeroArgGraphThunk) -> RunnableGraphFactory
```

Normalize registry entries to :class:`RunnableGraphFactory`.

### Function `register_agent`

```python
register_agent(name: str) -> Callable[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprList', 'elements': [{'cls': 'ExprSubscript', 'left': {'cls': 'ExprName', 'member': 'register_agent', 'name': 'type'}, 'slice': {'cls': 'ExprName', 'member': 'register_agent', 'name': 'BaseAgent'}}]}, {'cls': 'ExprSubscript', 'left': {'cls': 'ExprName', 'member': 'register_agent', 'name': 'type'}, 'slice': {'cls': 'ExprName', 'member': 'register_agent', 'name': 'BaseAgent'}}], 'implicit': True}]
```

Decorator: register an agent class under *name* in ``agent_registry``.

### Function `register_connector`

```python
register_connector(name: str) -> Callable[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprList', 'elements': [{'cls': 'ExprSubscript', 'left': {'cls': 'ExprName', 'member': 'register_connector', 'name': 'type'}, 'slice': {'cls': 'ExprName', 'member': 'register_connector', 'name': 'BaseConnector'}}]}, {'cls': 'ExprSubscript', 'left': {'cls': 'ExprName', 'member': 'register_connector', 'name': 'type'}, 'slice': {'cls': 'ExprName', 'member': 'register_connector', 'name': 'BaseConnector'}}], 'implicit': True}]
```

Decorator: register a connector class under *name* (accessible via ``select_connector``).

### Function `register_graph`

```python
register_graph(name: str) -> Callable[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprList', 'elements': [{'cls': 'ExprBinOp', 'left': {'cls': 'ExprName', 'member': 'register_graph', 'name': 'RunnableGraphFactory'}, 'operator': '|', 'right': {'cls': 'ExprName', 'member': 'register_graph', 'name': 'ZeroArgGraphThunk'}}]}, {'cls': 'ExprName', 'member': 'register_graph', 'name': 'RunnableGraphFactory'}], 'implicit': True}]
```

Decorator: register a graph factory under *name* in ``graph_registry``.

### Function `register_provider`

```python
register_provider(name: str) -> Callable[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprList', 'elements': [{'cls': 'ExprSubscript', 'left': {'cls': 'ExprName', 'member': 'register_provider', 'name': 'type'}, 'slice': {'cls': 'ExprName', 'member': 'register_provider', 'name': 'BaseProvider'}}]}, {'cls': 'ExprSubscript', 'left': {'cls': 'ExprName', 'member': 'register_provider', 'name': 'type'}, 'slice': {'cls': 'ExprName', 'member': 'register_provider', 'name': 'BaseProvider'}}], 'implicit': True}]
```

Decorator: register a storage provider class under *name* (accessible via ``select_provider``).

### Function `register_transformer`

```python
register_transformer(name: str) -> Callable[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprList', 'elements': [{'cls': 'ExprSubscript', 'left': {'cls': 'ExprName', 'member': 'register_transformer', 'name': 'type'}, 'slice': {'cls': 'ExprName', 'member': 'register_transformer', 'name': 'BaseTransformer'}}]}, {'cls': 'ExprSubscript', 'left': {'cls': 'ExprName', 'member': 'register_transformer', 'name': 'type'}, 'slice': {'cls': 'ExprName', 'member': 'register_transformer', 'name': 'BaseTransformer'}}], 'implicit': True}]
```

Decorator: register a transformer class under *name* (accessible via ``select_transformer``).

### Function `scan`

```python
scan(plugin_dir: Path) -> list[PluginContext]
```

Scan a directory for manifest-based plugins.

### Function `select_connector`

```python
select_connector(name: str, kwargs: object = {}) -> BaseConnector
```

Instantiate a connector: check the dynamic registry first, fall back to ``ComponentFactory``.

### Function `select_provider`

```python
select_provider(name: str, kwargs: object = {}) -> BaseProvider
```

Instantiate a provider: check the dynamic registry first, fall back to ``ComponentFactory``.

### Function `select_transformer`

```python
select_transformer(name: str, kwargs: object = {}) -> BaseTransformer
```

Instantiate a transformer: check the dynamic registry first, fall back to ``ComponentFactory``.

## `contextunity.router.core.registry.ComponentFactory`

Path: `services/router/src/contextunity/router/core/registry.py`

### Function `bind_connector`

```python
bind_connector(cls, name: str, connector_cls: type[BaseConnector]) -> None
```

Register a connector class for dynamic resolution.

### Function `bind_provider`

```python
bind_provider(cls, name: str, provider_cls: type[BaseProvider]) -> None
```

Register a provider class for dynamic resolution.

### Function `bind_transformer`

```python
bind_transformer(cls, name: str, transformer_cls: type[BaseTransformer]) -> None
```

Register a transformer class for dynamic resolution.

### Function `create_connector`

```python
create_connector(name: str, kwargs: object = {}) -> BaseConnector
```

Instantiate a data connector by *name*, checking dynamic factories first, then built-in fallbacks.

### Function `create_provider`

```python
create_provider(name: str, kwargs: object = {}) -> BaseProvider
```

Instantiate a storage provider by *name*, checking dynamic factories first, then built-in fallbacks.

### Function `create_transformer`

```python
create_transformer(name: str, kwargs: object = {}) -> BaseTransformer
```

Instantiate a transformer by *name*, checking dynamic factories first, then built-in fallbacks.

## `contextunity.router.core.registry.Registry`

Path: `services/router/src/contextunity/router/core/registry.py`

### Function `get`

```python
get(key: str) -> _VT
```

Look up *key*. Raises ``KeyError`` on miss.

### Function `has`

```python
has(key: str) -> bool
```

Return ``True`` if *key* is registered.

### Function `list_keys`

```python
list_keys() -> list[str]
```

List all available keys in the registry.

### Function `register`

```python
register(key: str, value: _VT, overwrite: bool = False) -> None
```

Add *value* under *key*. Raises ``KeyError`` if already registered and *overwrite* is ``False``.

### Function `unregister`

```python
unregister(key: str) -> bool
```

Remove *key* from the registry; return ``True`` if it was present.

## `contextunity.router.core.types`

Path: `services/router/src/contextunity/router/core/types.py`

Shared, vendor-neutral types used across contextunity.router.

### Class `QueryPayload`

```python
class QueryPayload
```

Generic structured query payload for custom retrievers/providers.

### Class `SqlQuery`

```python
class SqlQuery
```

A structured SQL query.

### Class `TextQuery`

```python
class TextQuery
```

A plain text query.

### Class `UserCtx`

```python
class UserCtx
```

Authenticated user context passed from host apps (api/telegram) to the brain.

### Function `normalize_query`

```python
normalize_query(query: object) -> tuple[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': 'normalize_query', 'name': 'str'}, {'cls': 'ExprBinOp', 'left': {'cls': 'ExprName', 'member': 'normalize_query', 'name': 'JsonDict'}, 'operator': '|', 'right': 'None'}], 'implicit': True}]
```

Normalize QueryLike into `(query_text, extra_filters)` without breaking IRead/IWrite.

## `contextunity.router.cortex`

Path: `services/router/src/contextunity/router/cortex/__init__.py`

RAG cortex - LangGraph agent implementation.

## `contextunity.router.cortex.builder`

Path: `services/router/src/contextunity/router/cortex/builder.py`

Graph Dispatcher — Centralized Selection and Registry for LangGraph Topologies.

### Function `build_graph`

```python
build_graph(graph_name: str | None = None) -> _AnyGraph
```

Resolve, load, and build an uncompiled StateGraph configuration.

### Function `compile_graph`

```python
compile_graph(graph_name: str | None = None) -> _AnyCompiled
```

Compile the resolved StateGraph and cache the compiled result.

### Function `reset_graph`

```python
reset_graph() -> None
```

Reset the module-level compiled graph cache.

## `contextunity.router.cortex.checkpoint_guards`

Path: `services/router/src/contextunity/router/cortex/checkpoint_guards.py`

LangGraph checkpoint shape guards for untrusted persistence payloads.

## `contextunity.router.cortex.config_resolution`

Path: `services/router/src/contextunity/router/cortex/config_resolution.py`

Node-level config lookup from registered project configs — linear scan by node name.

### Class `GraphRuntimeConfig`

```python
class GraphRuntimeConfig
```

Merged graph-level runtime settings from registered graph entries.

### Function `get_graph_runtime_config`

```python
get_graph_runtime_config(project_config: RegisteredProjectConfig) -> GraphRuntimeConfig
```

Merge graph-level runtime config blobs from all registered graph entries.

### Function `get_node_attr`

```python
get_node_attr(project_config: RegisteredProjectConfig, node_name: str, attr: str, default: object = None) -> object
```

Return ``get_node_config(…)[attr]`` with a *default* fallback.

### Function `get_node_config`

```python
get_node_config(project_config: RegisteredProjectConfig, node_name: str) -> CompilerNodeSpec
```

Scan denormalized ``project_config["nodes"]`` for *node_name*.

### Function `get_node_manifest_config`

```python
get_node_manifest_config(state: GraphState, node_name: str) -> CompilerNodeSpec
```

Extract node config from ``state["metadata"]["project_config"]`` — convenience wrapper for node executors.

### Function `make_shield_path`

```python
make_shield_path(node_name: str) -> str
```

Return the Shield secret subpath for a node's LLM API key (e.g. ``"node_name/model_secret_ref"``).

### Function `metadata_project_config`

```python
metadata_project_config(state: GraphState) -> RegisteredProjectConfig
```

Return ``state.metadata.project_config`` when execution injected L4 config.

### Function `metadata_project_id`

```python
metadata_project_id(state: GraphState) -> str
```

Return the trusted project id injected in runtime project config.

## `contextunity.router.cortex.core_state`

Path: `services/router/src/contextunity/router/cortex/core_state.py`

LangGraph state message extraction — last-user-query lookup for node executors.

### Function `get_last_user_query`

```python
get_last_user_query(messages: Sequence[BaseMessage]) -> str
```

Walk *messages* in reverse and return the text of the last user message.

## `contextunity.router.cortex.dispatcher`

Path: `services/router/src/contextunity/router/cortex/dispatcher.py`

Runner entrypoint for the dispatcher agent.

### Function `invoke_dispatcher`

```python
invoke_dispatcher(messages: Sequence[BaseMessage] | list[MessageDict], tenant_id: str = 'default', session_id: str = 'default', platform: str = 'api', metadata: ExecutionMetadata | None = None, max_iterations: int = 10, allowed_tools: list[str] | None = None, denied_tools: list[str] | None = None, trace_id: str | None = None, access_token: ContextToken | None = None) -> DispatcherState
```

Invoke the dispatcher agent synchronously to obtain the final execution state.

### Function `stream_dispatcher`

```python
stream_dispatcher(messages: Sequence[BaseMessage] | list[MessageDict], tenant_id: str = 'default', session_id: str = 'default', platform: str = 'api', metadata: ExecutionMetadata | None = None, max_iterations: int = 10, allowed_tools: list[str] | None = None, denied_tools: list[str] | None = None, trace_id: str | None = None, access_token: ContextToken | None = None) -> AsyncIterator[StateUpdate]
```

Stream execution updates and events from the dispatcher agent.

## `contextunity.router.cortex.dispatcher_agent`

Path: `services/router/src/contextunity/router/cortex/dispatcher_agent/__init__.py`

Dispatcher Agent Graph — always-active agent with all tools connected.

## `contextunity.router.cortex.dispatcher_agent.builder`

Path: `services/router/src/contextunity/router/cortex/dispatcher_agent/builder.py`

Builder for the dispatcher agent graph.

### Function `build_dispatcher_graph`

```python
build_dispatcher_graph() -> CortexGraph[DispatcherState]
```

Build the dispatcher agent graph with security guard and all tools.

### Function `compile_dispatcher_graph`

```python
compile_dispatcher_graph(checkpointer: BaseCheckpointSaver[str] | None = None) -> RunnableGraph
```

Build and compile the dispatcher graph, optionally attaching a *checkpointer* for state persistence.

## `contextunity.router.cortex.dispatcher_agent.llm_tool_binding`

Path: `services/router/src/contextunity/router/cortex/dispatcher_agent/llm_tool_binding.py`

Protocol bridge: router ``BaseModel`` LLMs expose LangChain ``bind_tools`` / ``ainvoke``.

### Class `LLMWithToolBind`

```python
class LLMWithToolBind
```

LLM surface used by dispatcher ``agent_node`` (implemented by LangChain-backed providers).

### Class `RunnableToolBinding`

```python
class RunnableToolBinding
```

Return type of ``bind_tools`` — LangChain runnable with async invoke.

## `contextunity.router.cortex.dispatcher_agent.llm_tool_binding.LLMWithToolBind`

Path: `services/router/src/contextunity/router/cortex/dispatcher_agent/llm_tool_binding.py`

### Function `bind_tools`

```python
bind_tools(tools: Sequence[BaseTool]) -> RunnableToolBinding
```

Bind a sequence of tools to the LLM for function-calling.

## `contextunity.router.cortex.dispatcher_agent.llm_tool_binding.RunnableToolBinding`

Path: `services/router/src/contextunity/router/cortex/dispatcher_agent/llm_tool_binding.py`

### Function `ainvoke`

```python
ainvoke(input: object, kwargs: object = {}) -> object
```

Asynchronously invoke the LLM with bound tools.

## `contextunity.router.cortex.dispatcher_agent.nodes`

Path: `services/router/src/contextunity/router/cortex/dispatcher_agent/nodes/__init__.py`

Dispatcher agent graph nodes -- planning, execution, and observation steps for the meta-agent.

## `contextunity.router.cortex.dispatcher_agent.nodes.agent`

Path: `services/router/src/contextunity/router/cortex/dispatcher_agent/nodes/agent.py`

Agent node — LLM reasoning with tool binding.

### Function `agent_node`

```python
agent_node(state: GraphState, config: RunnableConfig) -> StateUpdate
```

LLM reasoning node — decides which tools to use.

## `contextunity.router.cortex.dispatcher_agent.nodes.security`

Path: `services/router/src/contextunity/router/cortex/dispatcher_agent/nodes/security.py`

Security guard node — enforces tool access control.

### Function `security_guard_node`

```python
security_guard_node(state: GraphState, config: RunnableConfig) -> StateUpdate
```

Check requested tool calls against discovery, permissions, and risk policy.

## `contextunity.router.cortex.dispatcher_agent.nodes.tools`

Path: `services/router/src/contextunity/router/cortex/dispatcher_agent/nodes/tools.py`

Dispatcher tool execution node — runs approved tool calls inside secure_node.

### Function `tools_executor_node`

```python
tools_executor_node(state: GraphState, config: RunnableConfig) -> StateUpdate
```

Execute tool calls from the last agent message using LangGraph ToolNode.

## `contextunity.router.cortex.dispatcher_agent.nodes.trace`

Path: `services/router/src/contextunity/router/cortex/dispatcher_agent/nodes/trace.py`

Trace reflection node — logs execution timeline to Brain.

### Function `reflect_dispatcher`

```python
reflect_dispatcher(state: GraphState, config: RunnableConfig) -> StateUpdate
```

Log a detailed execution trace at the end of the dispatcher flow.

## `contextunity.router.cortex.dispatcher_agent.prompts`

Path: `services/router/src/contextunity/router/cortex/dispatcher_agent/prompts.py`

System prompt for the dispatcher agent -- orchestrates multi-graph routing and tool delegation.

## `contextunity.router.cortex.dispatcher_agent.routing`

Path: `services/router/src/contextunity/router/cortex/dispatcher_agent/routing.py`

Routing functions for dispatcher agent graph edges.

### Function `should_continue`

```python
should_continue(state: GraphState) -> Literal[{'cls': 'ExprTuple', 'elements': ["'tools'", "'end'"], 'implicit': True}]
```

Decide whether to continue tool execution or end.

### Function `should_execute_tools`

```python
should_execute_tools(state: GraphState) -> Literal[{'cls': 'ExprTuple', 'elements': ["'execute'", "'blocked'", "'end'"], 'implicit': True}]
```

Decide whether to execute tools or handle security violations.

## `contextunity.router.cortex.dispatcher_agent.tool_resolution`

Path: `services/router/src/contextunity/router/cortex/dispatcher_agent/tool_resolution.py`

Shared dispatcher tool allow-list resolution for agent and tools nodes.

### Function `dispatcher_available_tools_for_state`

```python
dispatcher_available_tools_for_state(state: GraphState) -> list[BaseTool]
```

Resolve tools visible to the trusted project on dispatcher state.

### Function `dispatcher_tools_for_state`

```python
dispatcher_tools_for_state(state: GraphState) -> list[BaseTool]
```

Resolve executable tools from ``allowed_tools`` on dispatcher state.

## `contextunity.router.cortex.dispatcher_agent.types`

Path: `services/router/src/contextunity/router/cortex/dispatcher_agent/types.py`

Dispatcher agent graph state types.

### Class `DispatcherState`

```python
class DispatcherState
```

Full dispatcher state — all fields required.

### Function `is_dispatcher_state`

```python
is_dispatcher_state(value: object) -> TypeGuard[DispatcherState]
```

Return whether ``value`` is a complete, well-typed dispatcher graph state.

### Function `make_dispatcher_state`

```python
make_dispatcher_state(messages: Sequence[BaseMessage], access_token: ContextToken, tenant_id: str, session_id: str, platform: str, trace_id: str, max_iterations: int, allowed_tools: list[str], denied_tools: list[str], metadata: ExecutionMetadata | None = None) -> DispatcherState
```

Create a fully initialized ``DispatcherState`` with zero-value defaults.

### Function `validated_dispatcher_stream_event`

```python
validated_dispatcher_stream_event(event: object) -> StateUpdate
```

Validate a LangGraph stream chunk and return it as a plain ``StateUpdate``.

## `contextunity.router.cortex.events`

Path: `services/router/src/contextunity/router/cortex/events.py`

Internal brain event types (host-neutral).

### Class `BrainEvent`

```python
class BrainEvent
```

A standardized, host-neutral telemetry event emitted during graph execution.

## `contextunity.router.cortex.graph_boundary`

Path: `services/router/src/contextunity/router/cortex/graph_boundary.py`

LangGraph vendor boundary — narrow Protocol surfaces for graph construction.

### Function `graph_add_typed_conditional_edges`

```python
graph_add_typed_conditional_edges(graph: _GraphConditionalRouter, source: str, path: Callable[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprList', 'elements': [{'cls': 'ExprName', 'member': 'graph_add_typed_conditional_edges', 'name': 'GraphState'}]}, {'cls': 'ExprBinOp', 'left': {'cls': 'ExprName', 'member': 'graph_add_typed_conditional_edges', 'name': 'Hashable'}, 'operator': '|', 'right': {'cls': 'ExprSubscript', 'left': {'cls': 'ExprName', 'member': 'graph_add_typed_conditional_edges', 'name': 'Sequence'}, 'slice': {'cls': 'ExprName', 'member': 'graph_add_typed_conditional_edges', 'name': 'Hashable'}}}], 'implicit': True}], path_map: Mapping[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': 'graph_add_typed_conditional_edges', 'name': 'str'}, {'cls': 'ExprName', 'member': 'graph_add_typed_conditional_edges', 'name': 'str'}], 'implicit': True}]) -> None
```

Add conditional routing through the vendor boundary.

### Function `graph_add_typed_node`

```python
graph_add_typed_node(graph: _GraphNodeAdder, node: str, action: NodeFunc | Runnable[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': 'graph_add_typed_node', 'name': 'object'}, {'cls': 'ExprName', 'member': 'graph_add_typed_node', 'name': 'object'}], 'implicit': True}]) -> None
```

Add a named node through the vendor boundary.

### Function `graph_compile_typed`

```python
graph_compile_typed(graph: _GraphCompiler, checkpointer: BaseCheckpointSaver[str] | None = None) -> RunnableGraph
```

Compile a graph through the vendor boundary.

## `contextunity.router.cortex.graphs`

Path: `services/router/src/contextunity/router/cortex/graphs/__init__.py`

Compiled and legacy graph entrypoints outside the YAML compiler.

## `contextunity.router.cortex.graphs.self_healing`

Path: `services/router/src/contextunity/router/cortex/graphs/self_healing.py`

Self-healing graph entrypoint (stub until YAML compiler template lands).

### Class `SelfHealingGraph`

```python
class SelfHealingGraph
```

Minimal invoke surface used by View notification handler.

### Function `build_self_healing_graph`

```python
build_self_healing_graph() -> SelfHealingGraph
```

Return the self-healing runnable graph.

## `contextunity.router.cortex.graphs.self_healing.SelfHealingGraph`

Path: `services/router/src/contextunity/router/cortex/graphs/self_healing.py`

### Function `ainvoke`

```python
ainvoke(state: ContextUnitPayload) -> ContextUnitPayload
```

## `contextunity.router.cortex.privacy`

Path: `services/router/src/contextunity/router/cortex/privacy/__init__.py`

contextunity.router Privacy — PII anonymization and persona engine.

## `contextunity.router.cortex.privacy.anonymizer`

Path: `services/router/src/contextunity/router/cortex/privacy/anonymizer.py`

contextunity.router.cortex.privacy Anonymizer — the core privacy proxy pipeline.

### Class `AnonymizationResult`

```python
class AnonymizationResult
```

Result of an anonymization or deanonymization operation.

### Class `Anonymizer`

```python
class Anonymizer
```

Privacy proxy that masks PII before LLM calls and restores it after.

## `contextunity.router.cortex.privacy.anonymizer.Anonymizer`

Path: `services/router/src/contextunity/router/cortex/privacy/anonymizer.py`

### Function `anonymize`

```python
anonymize(text: str) -> AnonymizationResult
```

Mask PII in text before sending to an external LLM.

### Function `anonymize_dict`

```python
anonymize_dict(data: dict[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': 'anonymize_dict', 'name': 'str'}, {'cls': 'ExprName', 'member': 'anonymize_dict', 'name': 'object'}], 'implicit': True}]) -> dict[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': 'anonymize_dict', 'name': 'str'}, {'cls': 'ExprName', 'member': 'anonymize_dict', 'name': 'object'}], 'implicit': True}]
```

Mask PII in a dictionary (e.g. ContextUnit payload).

### Function `deanonymize`

```python
deanonymize(text: str) -> str
```

Restore PII in LLM response text.

### Function `get_stats`

```python
get_stats() -> dict[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': 'get_stats', 'name': 'str'}, {'cls': 'ExprName', 'member': 'get_stats', 'name': 'int'}], 'implicit': True}]
```

Return cumulative anonymization statistics for this session.

### Function `reset`

```python
reset() -> None
```

Clear all stored mappings and stats. Useful for testing.

## `contextunity.router.cortex.privacy.masking`

Path: `services/router/src/contextunity/router/cortex/privacy/masking/__init__.py`

Router Privacy Masking — PII masking gateway (business-agnostic).

## `contextunity.router.cortex.privacy.masking.config`

Path: `services/router/src/contextunity/router/cortex/privacy/masking/config.py`

Masking configuration — business-agnostic entity rules.

### Class `EntityRule`

```python
class EntityRule
```

Rule for a single entity type.

### Class `MaskingConfig`

```python
class MaskingConfig
```

Configuration for PII masking.

## `contextunity.router.cortex.privacy.masking.config.EntityRule`

Path: `services/router/src/contextunity/router/cortex/privacy/masking/config.py`

### Function `compiled_pattern`

```python
compiled_pattern() -> [str] | None
```

Return compiled regex if pattern is set.

## `contextunity.router.cortex.privacy.masking.config.MaskingConfig`

Path: `services/router/src/contextunity/router/cortex/privacy/masking/config.py`

### Function `from_yaml`

```python
from_yaml(cls, path: str | Path) -> MaskingConfig
```

Load configuration from a YAML file.

## `contextunity.router.cortex.privacy.masking.contracts`

Path: `services/router/src/contextunity/router/cortex/privacy/masking/contracts.py`

Runtime-checked contracts for optional masking dependencies.

### Class `PandasFrameLike`

```python
class PandasFrameLike
```

Minimal pandas DataFrame interface used by masking and scanning utilities.

### Class `PandasSeriesLike`

```python
class PandasSeriesLike
```

Minimal pandas Series interface used by masking and scanning utilities.

### Class `PresidioAnalyzerLike`

```python
class PresidioAnalyzerLike
```

Minimal Presidio AnalyzerEngine interface used by the PII scanner.

### Class `PresidioResultLike`

```python
class PresidioResultLike
```

Minimal interface matching a Presidio AnalyzerEngine recognition result.

### Function `as_pandas_frame`

```python
as_pandas_frame(df: object) -> PandasFrameLike
```

Validate that an object is a pandas DataFrame and cast it to our protocol.

### Function `load_presidio_analyzer`

```python
load_presidio_analyzer() -> PresidioAnalyzerLike
```

Import ``presidio_analyzer`` at runtime and return a fresh ``AnalyzerEngine`` instance.

## `contextunity.router.cortex.privacy.masking.contracts.PandasFrameLike`

Path: `services/router/src/contextunity/router/cortex/privacy/masking/contracts.py`

### Function `copy`

```python
copy() -> PandasFrameLike
```

Create a deep copy of this dataframe.

### Function `drop`

```python
drop(columns: list[str]) -> PandasFrameLike
```

Return a new dataframe with the specified columns dropped.

### Function `select_dtypes`

```python
select_dtypes(include: list[str]) -> PandasFrameLike
```

Select a subset of columns matching specified data types.

## `contextunity.router.cortex.privacy.masking.contracts.PandasSeriesLike`

Path: `services/router/src/contextunity/router/cortex/privacy/masking/contracts.py`

### Function `apply`

```python
apply(func: Callable[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprList', 'elements': [{'cls': 'ExprName', 'member': 'apply', 'name': 'object'}]}, {'cls': 'ExprName', 'member': 'apply', 'name': 'object'}], 'implicit': True}]) -> PandasSeriesLike
```

Apply a function element-wise to the series values.

### Function `items`

```python
items() -> Iterable[tuple[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': 'items', 'name': 'object'}, {'cls': 'ExprName', 'member': 'items', 'name': 'object'}], 'implicit': True}]]
```

Iterate over (index, value) tuples.

## `contextunity.router.cortex.privacy.masking.contracts.PresidioAnalyzerLike`

Path: `services/router/src/contextunity/router/cortex/privacy/masking/contracts.py`

### Function `analyze`

```python
analyze(text: str, language: str) -> list[PresidioResultLike]
```

Analyze text to identify personally identifiable information (PII) entities.

## `contextunity.router.cortex.privacy.masking.defaults`

Path: `services/router/src/contextunity/router/cortex/privacy/masking/defaults.py`

Default PII entity rules for contextunity.router.cortex.privacy.

## `contextunity.router.cortex.privacy.masking.encryption`

Path: `services/router/src/contextunity/router/cortex/privacy/masking/encryption.py`

Encryption backends for real_value storage.

### Class `EncryptionBackend`

```python
class EncryptionBackend
```

Protocol defining the encryption contract for PII value storage.

### Class `EphemeralAES256Backend`

```python
class EphemeralAES256Backend
```

AES-256-GCM encryption with ephemeral keys stored ONLY in RAM.

### Class `FernetBackend`

```python
class FernetBackend
```

Production encryption using cryptography.fernet.

### Class `PlaintextBackend`

```python
class PlaintextBackend
```

Development/testing only — NO real encryption.

## `contextunity.router.cortex.privacy.masking.encryption.EncryptionBackend`

Path: `services/router/src/contextunity/router/cortex/privacy/masking/encryption.py`

### Function `decrypt`

```python
decrypt(ciphertext: bytes) -> str
```

Decrypt a ciphertext blob back to the original plaintext value.

### Function `encrypt`

```python
encrypt(plaintext: str) -> bytes
```

Encrypt a plaintext PII value into an opaque ciphertext blob.

## `contextunity.router.cortex.privacy.masking.encryption.EphemeralAES256Backend`

Path: `services/router/src/contextunity/router/cortex/privacy/masking/encryption.py`

### Function `decrypt`

```python
decrypt(ciphertext: bytes) -> str
```

Decrypt ciphertext by extracting the key_id prefix and looking up the key.

### Function `destroy_all_keys`

```python
destroy_all_keys() -> None
```

Wipe all keys from RAM. After this, NO decryption is possible.

### Function `encrypt`

```python
encrypt(plaintext: str) -> bytes
```

Encrypt plaintext with AES-256-GCM.

## `contextunity.router.cortex.privacy.masking.encryption.FernetBackend`

Path: `services/router/src/contextunity/router/cortex/privacy/masking/encryption.py`

### Function `decrypt`

```python
decrypt(ciphertext: bytes) -> str
```

Decrypt a Fernet token back to the original plaintext.

### Function `encrypt`

```python
encrypt(plaintext: str) -> bytes
```

Encrypt plaintext using Fernet (AES-128-CBC + HMAC-SHA256).

## `contextunity.router.cortex.privacy.masking.encryption.PlaintextBackend`

Path: `services/router/src/contextunity/router/cortex/privacy/masking/encryption.py`

### Function `decrypt`

```python
decrypt(ciphertext: bytes) -> str
```

Decode UTF-8 bytes back to string (no actual decryption).

### Function `encrypt`

```python
encrypt(plaintext: str) -> bytes
```

Return plaintext as UTF-8 bytes (no actual encryption).

## `contextunity.router.cortex.privacy.masking.masker`

Path: `services/router/src/contextunity/router/cortex/privacy/masking/masker.py`

PIIMasker — mask PII in text and DataFrames.

### Class `PIIMasker`

```python
class PIIMasker
```

Mask PII values in text and DataFrames.

## `contextunity.router.cortex.privacy.masking.masker.PIIMasker`

Path: `services/router/src/contextunity/router/cortex/privacy/masking/masker.py`

### Function `mask_dataframe`

```python
mask_dataframe(df: object) -> PandasFrameLike
```

Mask PII columns in a pandas DataFrame.

### Function `mask_dict`

```python
mask_dict(data: dict[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': 'mask_dict', 'name': 'str'}, {'cls': 'ExprName', 'member': 'mask_dict', 'name': 'object'}], 'implicit': True}], column_rules: dict[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': 'mask_dict', 'name': 'str'}, {'cls': 'ExprName', 'member': 'mask_dict', 'name': 'EntityRule'}], 'implicit': True}] | None = None) -> dict[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': 'mask_dict', 'name': 'str'}, {'cls': 'ExprName', 'member': 'mask_dict', 'name': 'object'}], 'implicit': True}]
```

Mask PII values in a dict using column_rules.

### Function `mask_text`

```python
mask_text(text: str) -> str
```

Mask PII patterns in free text.

### Function `mask_value`

```python
mask_value(value: str, entity_type: str, prefix: str) -> str
```

Mask a single known PII value.

## `contextunity.router.cortex.privacy.masking.scanner`

Path: `services/router/src/contextunity/router/cortex/privacy/masking/scanner.py`

PostMaskScanner — validates no PII leaked through masking.

### Class `PIILeak`

```python
class PIILeak
```

A detected PII leak in masked data.

### Class `PIILeakageError`

```python
class PIILeakageError
```

Raised when PII is detected in masked data.

### Class `PostMaskScanner`

```python
class PostMaskScanner
```

Scan masked data for residual PII.

## `contextunity.router.cortex.privacy.masking.scanner.PostMaskScanner`

Path: `services/router/src/contextunity/router/cortex/privacy/masking/scanner.py`

### Function `scan_dataframe`

```python
scan_dataframe(df: object) -> list[PIILeak]
```

Scan all string columns of a masked DataFrame for residual PII.

### Function `scan_text`

```python
scan_text(text: str, source: str = 'text') -> list[PIILeak]
```

Scan free text for residual PII using both detection strategies.

## `contextunity.router.cortex.privacy.masking.store`

Path: `services/router/src/contextunity/router/cortex/privacy/masking/store.py`

MappingStore — encrypted storage for PII ↔ token mappings.

### Class `MappingStore`

```python
class MappingStore
```

Encrypted storage for PII value ↔ token mappings.

## `contextunity.router.cortex.privacy.masking.store.MappingStore`

Path: `services/router/src/contextunity/router/cortex/privacy/masking/store.py`

### Function `close`

```python
close() -> None
```

Close the database connection.

### Function `destroy_session`

```python
destroy_session() -> None
```

Permanently delete all mappings for this session.

### Function `get_all_real_values_hashed`

```python
get_all_real_values_hashed() -> set[str]
```

Return SHA-256 hashes of all real values in this session.

### Function `get_or_create_token`

```python
get_or_create_token(real_value: str, entity_type: str, prefix: str) -> str
```

Return existing token or create a new one. Consistent within session.

### Function `get_session_stats`

```python
get_session_stats() -> dict[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': 'get_session_stats', 'name': 'str'}, {'cls': 'ExprName', 'member': 'get_session_stats', 'name': 'int'}], 'implicit': True}]
```

Return per-entity-type counts of masked values in this session.

### Function `log_audit`

```python
log_audit(operation: MaskingOperation, entity_counts: MaskingEntityCounts | None = None, rows_processed: int = 0, leaks_detected: int = 0, metadata: MaskingAuditMetadata | None = None) -> None
```

Write an entry to the ``shield_masking_audit`` table.

### Function `resolve_all_tokens`

```python
resolve_all_tokens(text: str) -> str
```

Find all masking tokens in text and replace them with real values.

### Function `resolve_token`

```python
resolve_token(token: str) -> str | None
```

Decrypt and return the real PII value for a masking token.

## `contextunity.router.cortex.privacy.masking.tokens`

Path: `services/router/src/contextunity/router/cortex/privacy/masking/tokens.py`

Token generation strategies.

### Class `TokenGenerator`

```python
class TokenGenerator
```

Generate PII replacement tokens with configurable style.

## `contextunity.router.cortex.privacy.masking.tokens.TokenGenerator`

Path: `services/router/src/contextunity/router/cortex/privacy/masking/tokens.py`

### Function `generate`

```python
generate(prefix: str) -> str
```

Generate a new token with the given prefix.

## `contextunity.router.cortex.privacy.masking.unmasker`

Path: `services/router/src/contextunity/router/cortex/privacy/masking/unmasker.py`

PIIUnmasker — unmask PII tokens back to real values.

### Class `PIIUnmasker`

```python
class PIIUnmasker
```

Unmask PII tokens in LLM responses.

## `contextunity.router.cortex.privacy.masking.unmasker.PIIUnmasker`

Path: `services/router/src/contextunity/router/cortex/privacy/masking/unmasker.py`

### Function `has_tokens`

```python
has_tokens(text: str) -> bool
```

Check whether text contains any PII masking tokens.

### Function `unmask_dict`

```python
unmask_dict(data: dict[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': 'unmask_dict', 'name': 'str'}, {'cls': 'ExprName', 'member': 'unmask_dict', 'name': 'object'}], 'implicit': True}]) -> dict[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': 'unmask_dict', 'name': 'str'}, {'cls': 'ExprName', 'member': 'unmask_dict', 'name': 'object'}], 'implicit': True}]
```

Recursively unmask PII tokens in a dict.

### Function `unmask_list`

```python
unmask_list(data: list[object]) -> list[object]
```

Recursively unmask PII tokens in a list structure.

### Function `unmask_text`

```python
unmask_text(text: str) -> str
```

Find and replace all PII tokens in text with real values.

## `contextunity.router.cortex.privacy.persona`

Path: `services/router/src/contextunity/router/cortex/privacy/persona.py`

contextunity.router.cortex.privacy Persona Engine — synthetic identity injection.

### Class `Persona`

```python
class Persona
```

An active persona instance — a template bound to a session.

### Class `PersonaEngine`

```python
class PersonaEngine
```

Manage persona templates and create active persona instances.

### Class `PersonaTemplate`

```python
class PersonaTemplate
```

A reusable persona template.

## `contextunity.router.cortex.privacy.persona.Persona`

Path: `services/router/src/contextunity/router/cortex/privacy/persona.py`

### Function `get_trait`

```python
get_trait(key: str, default: str = '') -> str
```

Look up a trait value, preferring session overrides.

### Function `inject_into_prompt`

```python
inject_into_prompt(user_prompt: str) -> str
```

Prepend the persona's system prompt to a user message.

## `contextunity.router.cortex.privacy.persona.PersonaEngine`

Path: `services/router/src/contextunity/router/cortex/privacy/persona.py`

### Function `create_persona`

```python
create_persona(template_name: str, session_id: str = '', custom_traits: dict[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': 'create_persona', 'name': 'str'}, {'cls': 'ExprName', 'member': 'create_persona', 'name': 'str'}], 'implicit': True}] | None = None) -> Persona
```

Create an active persona from a template.

### Function `deactivate_persona`

```python
deactivate_persona(session_id: str) -> None
```

Remove the active persona binding for a session.

### Function `get_active_persona`

```python
get_active_persona(session_id: str) -> Persona | None
```

Retrieve the currently active persona for a session.

### Function `get_template`

```python
get_template(name: str) -> PersonaTemplate | None
```

Retrieve a template by its unique name.

### Function `list_templates`

```python
list_templates() -> list[str]
```

List all registered template names in sorted order.

### Function `register_template`

```python
register_template(template: PersonaTemplate) -> None
```

Register a custom persona template, making it available for activation.

### Function `switch_persona`

```python
switch_persona(session_id: str, new_template_name: str, custom_traits: dict[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': 'switch_persona', 'name': 'str'}, {'cls': 'ExprName', 'member': 'switch_persona', 'name': 'str'}], 'implicit': True}] | None = None) -> Persona
```

Switch the active persona for a session.

## `contextunity.router.cortex.secure_node`

Path: `services/router/src/contextunity/router/cortex/secure_node.py`

Capability stripping wrapper for LangGraph nodes.

### Function `make_secure_node`

```python
make_secure_node(node_name: str, node_func: NodeFunc, node_spec: CompilerNodeSpec | None = None, requires_llm: bool = True, prompt_signature: str | None = None, _schema_tools: list[str] | None = None, execute_tools: list[str] | None = None, service_scopes: list[str] | None = None, pass_through_token: bool = False) -> NodeFunc
```

Wrap a LangGraph node to enforce strict capability stripping and security invariants.

## `contextunity.router.cortex.services`

Path: `services/router/src/contextunity/router/cortex/services/__init__.py`

Brain services for runtime knowledge access.

## `contextunity.router.cortex.services.cache`

Path: `services/router/src/contextunity/router/cortex/services/cache.py`

In-memory cache for dispatcher agent settings, sessions, and query results.

### Class `CacheEntry`

```python
class CacheEntry
```

A single cache entry wrapping a value with an optional time-to-live.

### Class `InMemoryCache`

```python
class InMemoryCache
```

In-memory cache with optional Redis backing.

### Function `get_query_cache`

```python
get_query_cache() -> InMemoryCache
```

Get or create the singleton cache instance for query result caching.

### Function `get_session_cache`

```python
get_session_cache() -> InMemoryCache
```

Get or create the singleton cache instance for session state.

### Function `get_settings_cache`

```python
get_settings_cache() -> InMemoryCache
```

Get or create the singleton cache instance for agent/dispatcher settings.

### Function `make_query_cache_key`

```python
make_query_cache_key(query: str, tenant_id: str | None = None) -> str
```

Build a deterministic cache key from a query string and optional tenant.

### Function `make_session_cache_key`

```python
make_session_cache_key(session_id: str, tenant_id: str | None = None) -> str
```

Build a cache key for session data.

### Function `make_settings_cache_key`

```python
make_settings_cache_key(setting_name: str, tenant_id: str | None = None) -> str
```

Build a cache key for a named configuration setting.

## `contextunity.router.cortex.services.cache.CacheEntry`

Path: `services/router/src/contextunity/router/cortex/services/cache.py`

### Function `is_expired`

```python
is_expired() -> bool
```

Check whether the entry has exceeded its TTL.

## `contextunity.router.cortex.services.cache.InMemoryCache`

Path: `services/router/src/contextunity/router/cortex/services/cache.py`

### Function `cleanup_expired`

```python
cleanup_expired() -> None
```

Scan and remove all expired entries from the in-memory cache.

### Function `clear`

```python
clear() -> None
```

Clear all entries from the in-memory cache (does not affect Redis).

### Function `delete`

```python
delete(key: str) -> None
```

Remove a key from both in-memory and Redis caches.

### Function `get`

```python
get(key: str) -> JsonValue | None
```

Retrieve a value by key, checking in-memory cache first, then Redis.

### Function `set`

```python
set(key: str, value: JsonValue, ttl_seconds: int | None = None) -> None
```

Store a value in both the in-memory cache and the Redis backing store.

## `contextunity.router.cortex.services.dispatcher`

Path: `services/router/src/contextunity/router/cortex/services/dispatcher.py`

Background service for always-active dispatcher agent.

### Class `DispatcherService`

```python
class DispatcherService
```

Always-active dispatcher agent service.

### Function `get_dispatcher_service`

```python
get_dispatcher_service() -> DispatcherService
```

Get or create the singleton dispatcher service.

### Function `reset_dispatcher_service`

```python
reset_dispatcher_service() -> None
```

Reset and destroy the singleton dispatcher service.

## `contextunity.router.cortex.services.dispatcher.DispatcherService`

Path: `services/router/src/contextunity/router/cortex/services/dispatcher.py`

### Function `invoke`

```python
invoke(messages: Sequence[BaseMessage], access_token: ContextToken, tenant_id: str = 'default', session_id: str = 'default', platform: str = 'api', metadata: ExecutionMetadata | None = None, max_iterations: int = 10, allowed_tools: list[str] | None = None, denied_tools: list[str] | None = None, trace_id: str | None = None) -> DispatcherState
```

Invoke the dispatcher agent.

### Function `reset`

```python
reset() -> None
```

Reset the compiled graph, forcing recompilation on next use.

### Function `stream`

```python
stream(messages: Sequence[BaseMessage], access_token: ContextToken, tenant_id: str = 'default', session_id: str = 'default', platform: str = 'api', metadata: ExecutionMetadata | None = None, max_iterations: int = 10, allowed_tools: list[str] | None = None, denied_tools: list[str] | None = None, trace_id: str | None = None) -> AsyncIterator[StateUpdate]
```

Stream results from the dispatcher agent.

## `contextunity.router.cortex.services.graph`

Path: `services/router/src/contextunity/router/cortex/services/graph/__init__.py`

Graph Manager Service for runtime knowledge graph access.

### Function `get_graph_service`

```python
get_graph_service(graph_path: Path | None = None, taxonomy_path: Path | None = None, ontology_path: Path | None = None) -> GraphService
```

Get or create the singleton GraphService instance.

### Function `reset_graph_service`

```python
reset_graph_service() -> None
```

Reset the singleton (mainly for testing).

## `contextunity.router.cortex.services.graph.local`

Path: `services/router/src/contextunity/router/cortex/services/graph/local.py`

GraphService - file-based knowledge graph access.

### Class `GraphService`

```python
class GraphService
```

Singleton service for knowledge graph access at runtime.

### Function `load_graph_secure`

```python
load_graph_secure(file_path: Path, hash_file_path: Path | None = None) -> [str]
```

Fallback implementation if contextunity.brain is not available.

## `contextunity.router.cortex.services.graph.local.GraphService`

Path: `services/router/src/contextunity/router/cortex/services/graph/local.py`

### Function `get_all_categories`

```python
get_all_categories() -> list[str]
```

Return all taxonomy category names.

### Function `get_canonical_map`

```python
get_canonical_map() -> dict[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': 'get_canonical_map', 'name': 'str'}, {'cls': 'ExprName', 'member': 'get_canonical_map', 'name': 'str'}], 'implicit': True}]
```

Return the synonym-to-canonical-term mapping from the taxonomy.

### Function `get_category_for_concept`

```python
get_category_for_concept(concept: str) -> str | None
```

Resolve a concept to its taxonomy category.

### Function `get_context`

```python
get_context(concept: str) -> str
```

Get a compact graph context string for a single concept.

### Function `get_context_for_concepts`

```python
get_context_for_concepts(concepts: list[str]) -> str
```

Get graph context for multiple concepts in a single call.

### Function `get_facts`

```python
get_facts(concepts: list[str]) -> list[str]
```

Extract explicit relationship facts for a list of concepts.

## `contextunity.router.cortex.services.graph.postgres`

Path: `services/router/src/contextunity/router/cortex/services/graph/postgres.py`

PostgresGraphService - Postgres-backed knowledge graph access.

### Class `PostgresGraphService`

```python
class PostgresGraphService
```

PostgreSQL-backed knowledge graph service.

## `contextunity.router.cortex.services.graph.postgres.PostgresGraphService`

Path: `services/router/src/contextunity/router/cortex/services/graph/postgres.py`

### Function `get_facts`

```python
get_facts(concepts: list[str]) -> list[str]
```

Retrieve relationship facts from the PostgreSQL knowledge graph.

## `contextunity.router.cortex.services.graph.tenant_context`

Path: `services/router/src/contextunity/router/cortex/services/graph/tenant_context.py`

Request-scoped tenant id for Postgres-backed graph reads.

### Function `get_request_tenant_id`

```python
get_request_tenant_id() -> str | None
```

Return the request-scoped tenant id when set.

### Function `set_request_tenant_id`

```python
set_request_tenant_id(tenant_id: str) -> None
```

Bind the active tenant for the current async/thread context.

## `contextunity.router.cortex.services.redis_saver`

Path: `services/router/src/contextunity/router/cortex/services/redis_saver.py`

Redis-based checkpoint saver for LangGraph.

### Class `RedisCheckpointSaver`

```python
class RedisCheckpointSaver
```

Redis-based checkpoint saver for LangGraph state persistence.

## `contextunity.router.cortex.services.redis_saver.RedisCheckpointSaver`

Path: `services/router/src/contextunity/router/cortex/services/redis_saver.py`

### Function `aget_tuple`

```python
aget_tuple(config: RunnableConfig) -> CheckpointTuple | None
```

Fetch the latest checkpoint tuple for a thread from Redis.

### Function `alist`

```python
alist(config: RunnableConfig | None, filter: dict[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': 'alist', 'name': 'str'}, {'cls': 'ExprName', 'member': 'alist', 'name': 'object'}], 'implicit': True}] | None = None, before: RunnableConfig | None = None, limit: int | None = None) -> AsyncIterator[CheckpointTuple]
```

List available checkpoints. Returns only the current checkpoint (minimal implementation).

### Function `aput`

```python
aput(config: RunnableConfig, checkpoint: Checkpoint, metadata: CheckpointMetadata, new_versions: ChannelVersions) -> RunnableConfig
```

Persist a checkpoint to Redis with the configured TTL.

### Function `aput_writes`

```python
aput_writes(config: RunnableConfig, writes: Sequence[tuple[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': 'aput_writes', 'name': 'str'}, {'cls': 'ExprName', 'member': 'aput_writes', 'name': 'object'}], 'implicit': True}]], task_id: str, task_path: str = '') -> None
```

Append intermediate channel writes to a checkpoint's pending writes in Redis.

## `contextunity.router.cortex.subagents`

Path: `services/router/src/contextunity/router/cortex/subagents/__init__.py`

Sub-agent orchestration -- spawn, manage, and aggregate results from child agent instances.

## `contextunity.router.cortex.subagents.orchestrator`

Path: `services/router/src/contextunity/router/cortex/subagents/orchestrator.py`

Sub-agent orchestrator -- coordinates parallel child agent execution with result aggregation.

### Class `SubAgentOrchestrator`

```python
class SubAgentOrchestrator
```

Coordinates multi-strategy sub-agent execution with result aggregation.

## `contextunity.router.cortex.subagents.orchestrator.SubAgentOrchestrator`

Path: `services/router/src/contextunity/router/cortex/subagents/orchestrator.py`

### Function `orchestrate_subagents`

```python
orchestrate_subagents(parent_agent_id: str, tasks: list[SpawnTask], strategy: str = 'parallel', tenant_id: str | None = None, session_id: str | None = None, trace_id: str | None = None) -> OrchestrationResult
```

Orchestrate multiple sub-agents.

## `contextunity.router.cortex.subagents.prompt_generator`

Path: `services/router/src/contextunity/router/cortex/subagents/prompt_generator.py`

Sub-Agent Prompt Generator - Generates system prompts using Brain Semantic Memory.

### Class `SubAgentPromptGenerator`

```python
class SubAgentPromptGenerator
```

Generate system prompts for sub-agents using Brain Semantic Memory.

## `contextunity.router.cortex.subagents.prompt_generator.SubAgentPromptGenerator`

Path: `services/router/src/contextunity/router/cortex/subagents/prompt_generator.py`

### Function `generate_manifest`

```python
generate_manifest(task: SpawnTask, agent_type: str, tenant_id: str = 'default', limit: int = 5) -> str
```

Generate sub-agent manifest (system prompt) from Brain knowledge.

## `contextunity.router.cortex.subagents.spawner`

Path: `services/router/src/contextunity/router/cortex/subagents/spawner.py`

Sub-agent spawner -- instantiates child agent graphs with scoped tokens and tool subsets.

### Class `SubAgentSpawner`

```python
class SubAgentSpawner
```

Instantiates child agent graphs with scoped tokens and tool subsets.

## `contextunity.router.cortex.subagents.spawner.SubAgentSpawner`

Path: `services/router/src/contextunity/router/cortex/subagents/spawner.py`

### Function `spawn_subagent`

```python
spawn_subagent(parent_agent_id: str, task: SpawnTask, tenant_id: str | None = None, session_id: str | None = None, trace_id: str | None = None, agent_type: str = 'task_executor', config: SubAgentConfig | None = None, parent_trace_id: str | None = None, token: ContextToken | None = None) -> str
```

Spawn a new sub-agent.

## `contextunity.router.cortex.subagents.types`

Path: `services/router/src/contextunity/router/cortex/subagents/types.py`

Type definitions for sub-agents -- state schemas, result containers, and orchestration contracts.

### Class `IsolationContext`

```python
class IsolationContext
```

Multi-tenant isolation context propagated to child sub-agents.

### Class `KnowledgeChunk`

```python
class KnowledgeChunk
```

A single chunk of knowledge retrieved from Brain semantic or procedural memory.

### Class `OrchestrationResult`

```python
class OrchestrationResult
```

Aggregated results from an orchestrated batch of sub-agent executions.

### Class `SpawnTask`

```python
class SpawnTask
```

Task descriptor passed to the sub-agent spawner.

### Class `SubAgentConfig`

```python
class SubAgentConfig
```

Configuration dictionary controlling sub-agent behavior.

### Class `SubAgentResult`

```python
class SubAgentResult
```

Result container from a single sub-agent execution.

## `contextunity.router.cortex.subagents.types.IsolationContext`

Path: `services/router/src/contextunity/router/cortex/subagents/types.py`

### Function `from_dict`

```python
from_dict(cls, data: dict[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': 'from_dict', 'name': 'str'}, {'cls': 'ExprBinOp', 'left': {'cls': 'ExprName', 'member': 'from_dict', 'name': 'str'}, 'operator': '|', 'right': 'None'}], 'implicit': True}]) -> IsolationContext
```

Reconstruct an IsolationContext from a serialized dictionary.

### Function `to_dict`

```python
to_dict() -> dict[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': 'to_dict', 'name': 'str'}, {'cls': 'ExprBinOp', 'left': {'cls': 'ExprName', 'member': 'to_dict', 'name': 'str'}, 'operator': '|', 'right': 'None'}], 'implicit': True}]
```

Serialize the isolation context to a plain dictionary.

## `contextunity.router.cortex.tenant_scope`

Path: `services/router/src/contextunity/router/cortex/tenant_scope.py`

Runtime tenant scope resolution for secure nodes and tools.

### Function `resolve_node_effective_tenants`

```python
resolve_node_effective_tenants(state: GraphState, node_name: str, token: ContextToken | None = None, node_spec: CompilerNodeSpec | None = None) -> tuple[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': 'resolve_node_effective_tenants', 'name': 'str'}, '...'], 'implicit': True}]
```

Resolve effective tenant scope for a graph node at execution time.

## `contextunity.router.cortex.types`

Path: `services/router/src/contextunity/router/cortex/types.py`

Cortex-wide shared types.

### Class `BaseGraphStateUpdate`

```python
class BaseGraphStateUpdate
```

Minimal state update contract shared by all cortex graphs.

### Class `BlockedToolCall`

```python
class BlockedToolCall
```

A tool call that was denied by the security guard.

### Class `ConfirmToolCall`

```python
class ConfirmToolCall
```

A tool call that requires human-in-the-loop confirmation.

### Class `CortexGraph`

```python
class CortexGraph
```

StateGraph subclass bound to ``GraphState``.

### Class `ExecutionMetadata`

```python
class ExecutionMetadata
```

Metadata passed from client request for execution and observability.

### Class `GraphNodeExecutor`

```python
class GraphNodeExecutor
```

Single compiled-graph node runnable (``ExecuteNode`` path).

### Class `GraphState`

```python
class GraphState
```

Minimal full state contract shared by all cortex graphs.

### Class `LLMStartEventData`

```python
class LLMStartEventData
```

Model identifier and prompt version sent with ``llm_start`` telemetry events.

### Class `LLMUsageData`

```python
class LLMUsageData
```

Token counts, cost estimate, and model identifier attached to ``llm_end`` telemetry events.

### Class `LegacyMessageDumpable`

```python
class LegacyMessageDumpable
```

Pydantic v1 ``dict()`` surface for LangChain messages.

### Class `MessageDict`

```python
class MessageDict
```

Dict-format message input (alternative to BaseMessage).

### Class `MessageDumpable`

```python
class MessageDumpable
```

Pydantic v2 ``model_dump`` surface for LangChain messages.

### Class `MessageRoleContent`

```python
class MessageRoleContent
```

Message object exposing ``role`` and ``content`` attributes.

### Class `NodeEventData`

```python
class NodeEventData
```

Payload for ``node_start`` / ``node_end`` events identifying the executing node.

### Class `NodeFunc`

```python
class NodeFunc
```

Protocol for graph node executor functions.

### Class `OntologyData`

```python
class OntologyData
```

Schema of ontology.json.

### Class `OntologyRelations`

```python
class OntologyRelations
```

Relations section of ontology.json.

### Class `RegisteredProjectConfig`

```python
class RegisteredProjectConfig
```

Runtime projection stored in ``_project_configs[project_id]`` after RegisterManifest.

### Class `RegisteredToolEntry`

```python
class RegisteredToolEntry
```

Inline tool registration entry persisted in ``RegisteredProjectConfig.tools``.

### Class `RunnableGraph`

```python
class RunnableGraph
```

Compiled LangGraph boundary used by execution mixins (``ainvoke`` / ``astream_events``).

### Class `RunnableGraphFactory`

```python
class RunnableGraphFactory
```

Registry graph factory (distinct from Brain ``GraphBuilder`` / ``RouterGraphBuilderError``).

### Class `SecurityFlag`

```python
class SecurityFlag
```

Event emitted by security_guard_node when a tool call is intercepted.

### Class `TaxonomyCategoryData`

```python
class TaxonomyCategoryData
```

Single category entry in taxonomy.json.

### Class `TaxonomyData`

```python
class TaxonomyData
```

Schema of taxonomy.json.

### Class `TokenEventData`

```python
class TokenEventData
```

Payload for incremental ``token`` events carrying streamed LLM output chunks.

### Class `TokenInfoDict`

```python
class TokenInfoDict
```

Metadata dictionary for tracking token access usage in traces.

### Class `ToolErrorData`

```python
class ToolErrorData
```

Error details attached to ``tool_error`` telemetry events with retry eligibility flag.

### Class `ToolTelemetryData`

```python
class ToolTelemetryData
```

Aggregated tool execution metrics written to trace spans — timing, provenance, and outcome.

### Class `ToolTelemetryPayload`

```python
class ToolTelemetryPayload
```

Full tool invocation record: status, timing, binding provenance, and result/error payload.

### Function `extract_message_content`

```python
extract_message_content(message: object) -> str
```

Extract plain-text content from LangChain or dict messages.

_Module has 6 more public symbols; see JSON index for the complete list._

## `contextunity.router.cortex.types.CortexGraph`

Path: `services/router/src/contextunity/router/cortex/types.py`

### Function `add_typed_conditional_edges`

```python
add_typed_conditional_edges(source: str, path: Callable[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprList', 'elements': [{'cls': 'ExprName', 'member': 'add_typed_conditional_edges', 'name': 'GraphState'}]}, {'cls': 'ExprBinOp', 'left': {'cls': 'ExprName', 'member': 'add_typed_conditional_edges', 'name': 'Hashable'}, 'operator': '|', 'right': {'cls': 'ExprSubscript', 'left': {'cls': 'ExprName', 'member': 'add_typed_conditional_edges', 'name': 'Sequence'}, 'slice': {'cls': 'ExprName', 'member': 'add_typed_conditional_edges', 'name': 'Hashable'}}}], 'implicit': True}], path_map: Mapping[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': 'add_typed_conditional_edges', 'name': 'str'}, {'cls': 'ExprName', 'member': 'add_typed_conditional_edges', 'name': 'str'}], 'implicit': True}]) -> None
```

Add conditional routing with a simple string path map.

### Function `add_typed_edge`

```python
add_typed_edge(start_key: str, end_key: str) -> None
```

Add a fixed edge between two nodes.

### Function `add_typed_node`

```python
add_typed_node(node: str, action: NodeFunc | Runnable[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': 'add_typed_node', 'name': 'object'}, {'cls': 'ExprName', 'member': 'add_typed_node', 'name': 'object'}], 'implicit': True}]) -> None
```

Add a named node without leaking LangGraph overload details.

### Function `compile_typed`

```python
compile_typed(checkpointer: BaseCheckpointSaver[str] | None = None) -> RunnableGraph
```

Compile the graph behind a target-local typed wrapper.

### Function `set_typed_entry_point`

```python
set_typed_entry_point(key: str) -> None
```

Set the graph entry point using a narrow signature.

## `contextunity.router.cortex.types.GraphNodeExecutor`

Path: `services/router/src/contextunity/router/cortex/types.py`

### Function `ainvoke`

```python
ainvoke(input: object, config: RunnableConfig | None = None) -> object
```

Execute this node only.

## `contextunity.router.cortex.types.LegacyMessageDumpable`

Path: `services/router/src/contextunity/router/cortex/types.py`

### Function `dict`

```python
dict() -> dict[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': 'dict', 'name': 'str'}, {'cls': 'ExprName', 'member': 'dict', 'name': 'object'}], 'implicit': True}]
```

Serialize to a plain dict.

## `contextunity.router.cortex.types.MessageDumpable`

Path: `services/router/src/contextunity/router/cortex/types.py`

### Function `model_dump`

```python
model_dump() -> dict[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': 'model_dump', 'name': 'str'}, {'cls': 'ExprName', 'member': 'model_dump', 'name': 'object'}], 'implicit': True}]
```

Serialize to a plain dict.

## `contextunity.router.cortex.types.RunnableGraph`

Path: `services/router/src/contextunity/router/cortex/types.py`

### Function `ainvoke`

```python
ainvoke(input: object, config: RunnableConfig | None = None, kwargs: object = {}) -> object
```

Run the graph to completion.

### Function `astream_events`

```python
astream_events(input: object, config: RunnableConfig | None = None, version: str = 'v2', kwargs: object = {}) -> AsyncIterator[dict[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': 'astream_events', 'name': 'str'}, {'cls': 'ExprName', 'member': 'astream_events', 'name': 'object'}], 'implicit': True}]]
```

Stream LangGraph v2 events.

## `contextunity.router.cortex.types.RunnableGraphFactory`

Path: `services/router/src/contextunity/router/cortex/types.py`

### Function `build`

```python
build() -> GraphFactoryProduct
```

Build or return a graph topology for registry resolution.

## `contextunity.router.cortex.utils`

Path: `services/router/src/contextunity/router/cortex/utils/__init__.py`

Cortex utilities -- JSON helpers, formatting, and shared constants for graph nodes.

## `contextunity.router.cortex.utils.json`

Path: `services/router/src/contextunity/router/cortex/utils/json.py`

JSON helpers -- safe parsing, extraction, and repair for LLM-generated JSON outputs.

### Function `safe_json_loads`

```python
safe_json_loads(text: str, default: _DefaultT | None = None) -> WireValue | _DefaultT | None
```

Safely parse a JSON string, stripping markdown fences and returning a default value on failure.

### Function `strip_json_fence`

```python
strip_json_fence(text: str) -> str
```

Remove common markdown code fences (e.g. ```json ... ```) from LLM output.

## `contextunity.router.cortex.utils.messages`

Path: `services/router/src/contextunity/router/cortex/utils/messages.py`

Message helpers shared across cortex graph nodes.

### Function `format_conversation_history`

```python
format_conversation_history(messages: Sequence[BaseMessage | MessageDict] | None, last_n: int = 10, max_content_len: int = 500, exclude_last: bool = False) -> str
```

Format recent conversation messages as simplified ``Role: content`` text lines.

### Function `get_last_human_text`

```python
get_last_human_text(messages: Sequence[BaseMessage] | None) -> str
```

Return the text content of the most recent human message in the history.

## `contextunity.router.cortex.utils.pii`

Path: `services/router/src/contextunity/router/cortex/utils/pii.py`

PII helpers — anonymize/deanonymize text around LLM calls.

### Class `PiiSession`

```python
class PiiSession
```

Infrastructure-level PII anonymization session around LLM nodes.

### Function `should_apply_prompt_pii`

```python
should_apply_prompt_pii() -> bool
```

Return true when the active node token has permissions to use Router privacy masking.

## `contextunity.router.cortex.utils.pii.PiiSession`

Path: `services/router/src/contextunity/router/cortex/utils/pii.py`

### Function `destroy`

```python
destroy() -> None
```

Destroy the session, wiping PII mappings and ephemeral keys from RAM.

### Function `emit_tool_result`

```python
emit_tool_result(tool_name: str, result: dict[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': 'emit_tool_result', 'name': 'str'}, {'cls': 'ExprName', 'member': 'emit_tool_result', 'name': 'object'}], 'implicit': True}], node_name: str | None = None) -> None
```

Emits prompt-level privacy operations as tool_result events in the Graph Journey.

### Function `entities_masked_total`

```python
entities_masked_total() -> int
```

Return the total number of unique PII entities masked in this session.

### Function `hide_dict`

```python
hide_dict(data: dict[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': 'hide_dict', 'name': 'str'}, {'cls': 'ExprName', 'member': 'hide_dict', 'name': 'object'}], 'implicit': True}]) -> dict[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': 'hide_dict', 'name': 'str'}, {'cls': 'ExprName', 'member': 'hide_dict', 'name': 'object'}], 'implicit': True}]
```

Anonymize PII inside a dictionary, recursing into nested JSON structures.

### Function `hide_messages`

```python
hide_messages(messages: list[object]) -> list[object]
```

Anonymize a list of conversation messages by masking user string content.

### Function `hide_model_request`

```python
hide_model_request(request: ModelRequest) -> ModelRequest
```

Anonymize the ModelRequest payload before emitting telemetry or calling the provider.

### Function `hide_text`

```python
hide_text(text: str) -> str
```

Anonymize a single string by replacing PII with generated placeholders.

### Function `hide_trace_messages`

```python
hide_trace_messages(messages: list[BaseMessage]) -> list[BaseMessage]
```

Anonymize a list of BaseMessage objects for tracing visibility.

### Function `hide_value`

```python
hide_value(value: object) -> object
```

Anonymize PII inside arbitrary JSON-like values (scalars, lists, dicts).

### Function `reveal_dict`

```python
reveal_dict(data: dict[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': 'reveal_dict', 'name': 'str'}, {'cls': 'ExprName', 'member': 'reveal_dict', 'name': 'object'}], 'implicit': True}]) -> dict[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': 'reveal_dict', 'name': 'str'}, {'cls': 'ExprName', 'member': 'reveal_dict', 'name': 'object'}], 'implicit': True}]
```

Deanonymize surrogate PII tokens inside a dictionary.

### Function `reveal_text`

```python
reveal_text(text: str) -> str
```

Deanonymize surrogate PII tokens inside a string.

## `contextunity.router.cortex.utils.pipeline`

Path: `services/router/src/contextunity/router/cortex/utils/pipeline.py`

Small utilities shared by LangGraph nodes.

### Function `pipeline_log`

```python
pipeline_log(event: str, fields: object = {}) -> None
```

Log a structured pipeline event when debug logging is enabled.

### Function `safe_preview`

```python
safe_preview(val: object, limit: int = 240) -> str
```

Create a single-line preview of a value for logs, truncating if it exceeds the limit.

## `contextunity.router.cortex.utils.taxonomy_loader`

Path: `services/router/src/contextunity/router/cortex/utils/taxonomy_loader.py`

Runtime taxonomy loader utilities.

### Function `get_taxonomy_canonical_map`

```python
get_taxonomy_canonical_map(taxonomy_path: str | None = None) -> dict[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': 'get_taxonomy_canonical_map', 'name': 'str'}, {'cls': 'ExprName', 'member': 'get_taxonomy_canonical_map', 'name': 'str'}], 'implicit': True}]
```

Build a mapping from lowercased synonyms to their canonical category names.

### Function `get_taxonomy_top_level_categories`

```python
get_taxonomy_top_level_categories(taxonomy_path: str | None = None, limit: int = 20) -> str
```

Retrieve and format a list of top-level taxonomy categories for prompt injection.

### Function `load_taxonomy`

```python
load_taxonomy(taxonomy_path: str | None = None) -> JsonDict | None
```

Load and parse the taxonomy JSON file, caching the result.

## `contextunity.router.langchain_boundaries`

Path: `services/router/src/contextunity/router/langchain_boundaries.py`

LangChain vendor boundaries — shared by cortex, modules, and tools.

### Function `invoke_runnable_ainvoke`

```python
invoke_runnable_ainvoke(runnable: object, input: object, config: RunnableConfig | None = None) -> object
```

Invoke ``ainvoke`` on a LangGraph/LangChain runnable at the vendor boundary.

### Function `invoke_tool_arun`

```python
invoke_tool_arun(tool: BaseTool, args: object = (), kwargs: object = {}) -> object
```

Run a LangChain tool asynchronously at the vendor boundary.

### Function `invoke_tool_run`

```python
invoke_tool_run(tool: BaseTool, args: object = (), kwargs: object = {}) -> object
```

Run a LangChain tool synchronously at the vendor boundary.

### Function `langchain_tool`

```python
langchain_tool(args: object = (), kwargs: object = {}) -> StructuredTool | Callable[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprList', 'elements': [{'cls': 'ExprSubscript', 'left': {'cls': 'ExprName', 'member': 'langchain_tool', 'name': 'Callable'}, 'slice': {'cls': 'ExprTuple', 'elements': ['...', {'cls': 'ExprName', 'member': 'langchain_tool', 'name': 'object'}], 'implicit': True}}]}, {'cls': 'ExprName', 'member': 'langchain_tool', 'name': 'StructuredTool'}], 'implicit': True}]
```

Typed facade over LangChain's ``tool`` decorator factory.

### Function `structured_tool_from_function`

```python
structured_tool_from_function(func: Callable[{'cls': 'ExprTuple', 'elements': ['...', {'cls': 'ExprName', 'member': 'structured_tool_from_function', 'name': 'object'}], 'implicit': True}], name: str, description: str, tags: list[str], handle_tool_error: bool) -> StructuredTool
```

Build a LangChain ``StructuredTool`` with inferred ``args_schema``.

### Function `tool_arun_method`

```python
tool_arun_method(tool: BaseTool) -> Callable[{'cls': 'ExprTuple', 'elements': ['...', {'cls': 'ExprName', 'member': 'tool_arun_method', 'name': 'object'}], 'implicit': True}]
```

Return the vendor private async runner for wrapped tool delegation.

### Function `tool_run_method`

```python
tool_run_method(tool: BaseTool) -> Callable[{'cls': 'ExprTuple', 'elements': ['...', {'cls': 'ExprName', 'member': 'tool_run_method', 'name': 'object'}], 'implicit': True}]
```

Return the vendor private sync runner for wrapped tool delegation.

## `contextunity.router.modules`

Path: `services/router/src/contextunity/router/modules/__init__.py`

Pluggable capabilities for contextunity.router.

## `contextunity.router.modules.connectors`

Path: `services/router/src/contextunity/router/modules/connectors/__init__.py`

Data connectors (sources) -- pluggable adapters for ingesting external data into the pipeline.

## `contextunity.router.modules.connectors.api`

Path: `services/router/src/contextunity/router/modules/connectors/api.py`

API connector -- HTTP/REST data source adapter (stub, extend per integration).

### Class `APIConnector`

```python
class APIConnector
```

Stub connector for HTTP/REST APIs — subclass and implement ``connect()`` per integration.

## `contextunity.router.modules.connectors.api.APIConnector`

Path: `services/router/src/contextunity/router/modules/connectors/api.py`

### Function `connect`

```python
connect() -> AsyncIterator[ContextUnit]
```

## `contextunity.router.modules.connectors.file`

Path: `services/router/src/contextunity/router/modules/connectors/file.py`

File connector -- local and cloud file ingestion adapter (PDF, DOCX, CSV, etc.).

### Class `FileConnector`

```python
class FileConnector
```

Walk a directory tree and yield each matching file as a binary ``ContextUnit``.

## `contextunity.router.modules.connectors.file.FileConnector`

Path: `services/router/src/contextunity/router/modules/connectors/file.py`

### Function `connect`

```python
connect() -> AsyncIterator[ContextUnit]
```

## `contextunity.router.modules.connectors.rss`

Path: `services/router/src/contextunity/router/modules/connectors/rss.py`

RSS connector -- feed polling and article extraction adapter (stub, extend per integration).

### Class `RSSConnector`

```python
class RSSConnector
```

Stub connector for RSS/Atom feeds — subclass and implement ``connect()`` to parse entries.

## `contextunity.router.modules.connectors.rss.RSSConnector`

Path: `services/router/src/contextunity/router/modules/connectors/rss.py`

### Function `connect`

```python
connect() -> AsyncIterator[ContextUnit]
```

## `contextunity.router.modules.connectors.serper`

Path: `services/router/src/contextunity/router/modules/connectors/serper.py`

Serper Search Connector.

### Class `SerperSearchConnector`

```python
class SerperSearchConnector
```

Connector for Serper.dev search API.

## `contextunity.router.modules.connectors.serper.SerperSearchConnector`

Path: `services/router/src/contextunity/router/modules/connectors/serper.py`

### Function `search`

```python
search() -> list[dict[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': 'search', 'name': 'str'}, {'cls': 'ExprName', 'member': 'search', 'name': 'str'}], 'implicit': True}]]
```

Execute search and return normalized results.

### Function `search_raw`

```python
search_raw() -> list[dict[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': 'search_raw', 'name': 'str'}, {'cls': 'ExprName', 'member': 'search_raw', 'name': 'object'}], 'implicit': True}]]
```

Execute search and return raw results.

## `contextunity.router.modules.connectors.web`

Path: `services/router/src/contextunity/router/modules/connectors/web.py`

Web connectors (raw sources).

### Class `WebScraperConnector`

```python
class WebScraperConnector
```

Stub connector for full-page scraping — subclass and implement ``connect()``.

### Class `WebSearchConnector`

```python
class WebSearchConnector
```

Google CSE connector (site-limited) that yields RetrievedDoc units.

## `contextunity.router.modules.connectors.web.WebScraperConnector`

Path: `services/router/src/contextunity/router/modules/connectors/web.py`

### Function `connect`

```python
connect() -> AsyncIterator[ContextUnit]
```

## `contextunity.router.modules.connectors.web.WebSearchConnector`

Path: `services/router/src/contextunity/router/modules/connectors/web.py`

### Function `connect`

```python
connect() -> AsyncIterator[ContextUnit]
```

## `contextunity.router.modules.grpc`

Path: `services/router/src/contextunity/router/modules/grpc.py`

gRPC client utilities -- channel creation, stub caching, and health-check helpers for Router.

### Function `get_worker_client`

```python
get_worker_client(token: ContextToken | None = None) -> WorkerClient
```

Get or create Worker gRPC client.

## `contextunity.router.modules.models`

Path: `services/router/src/contextunity/router/modules/models/__init__.py`

Model layer (LLM + embeddings) decoupled from agents.

## `contextunity.router.modules.models.base`

Path: `services/router/src/contextunity/router/modules/models/base.py`

Base interfaces for model providers (multimodal LLM + embeddings).

### Class `BaseEmbeddings`

```python
class BaseEmbeddings
```

Vectorization model interface.

### Class `BaseLLM`

```python
class BaseLLM
```

Multimodal LLM interface.

### Class `BaseModel`

```python
class BaseModel
```

Type-agnostic model base class.

## `contextunity.router.modules.models.base.BaseEmbeddings`

Path: `services/router/src/contextunity/router/modules/models/base.py`

### Function `embed_documents`

```python
embed_documents(texts: list[str]) -> list[list[float]]
```

Return embedding vectors for a batch of document strings.

### Function `embed_query`

```python
embed_query(text: str) -> list[float]
```

Return a dense embedding vector for a single query string.

## `contextunity.router.modules.models.base.BaseLLM`

Path: `services/router/src/contextunity/router/modules/models/base.py`

### Function `generate`

```python
generate(request: ModelRequest, retry_policy: RetryPolicy | None = None, kwargs: object = {}) -> ModelResponse
```

Generate a response with automatic retry.

### Function `generate_batch`

```python
generate_batch(requests: list[ModelRequest]) -> list[ModelResponse]
```

Generate responses for multiple requests.

### Function `get_token_count`

```python
get_token_count(text: str) -> int
```

Count tokens in text.

### Function `stream`

```python
stream(request: ModelRequest) -> AsyncIterator[ModelStreamEvent]
```

Stream tokens from the model.

## `contextunity.router.modules.models.boundary_common`

Path: `services/router/src/contextunity/router/modules/models/boundary_common.py`

Shared helpers for optional third-party SDK boundary modules.

### Function `await_call`

```python
await_call(fn: object, args: object = (), kwargs: object = {}) -> object
```

Invoke *fn* and await the result when it returns an awaitable.

### Function `await_method`

```python
await_method(target: object, name: str, args: object = (), kwargs: object = {}) -> object
```

Call ``getattr(target, name)(*args, **kwargs)`` through :func:`await_call`.

### Function `build_kwargs`

```python
build_kwargs(kwargs: object = {}) -> dict[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': 'build_kwargs', 'name': 'str'}, {'cls': 'ExprName', 'member': 'build_kwargs', 'name': 'object'}], 'implicit': True}]
```

Drop ``None`` values so SDK optional params are omitted, not sent as null.

### Function `ensure_json_hint_in_openai_messages`

```python
ensure_json_hint_in_openai_messages(messages: Sequence[object]) -> None
```

OpenAI requires the word ``json`` in messages when using json_object format.

### Function `first_list_item`

```python
first_list_item(items: object) -> object | None
```

Return the first element when *items* is a non-empty list.

### Function `invoke_openai_chat_create`

```python
invoke_openai_chat_create(client: object, kwargs: object = {}) -> object
```

Call ``client.chat.completions.create`` with None-stripped kwargs.

### Function `iter_openai_stream_text`

```python
iter_openai_stream_text(stream: object) -> AsyncIterator[str]
```

Yield non-empty text deltas from an OpenAI-compatible stream.

### Function `load_sdk_attribute`

```python
load_sdk_attribute(module_names: tuple[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': 'load_sdk_attribute', 'name': 'str'}, '...'], 'implicit': True}], attribute_name: str, error_message: str) -> object
```

Import the first available module and return ``attribute_name``.

### Function `load_sdk_factory`

```python
load_sdk_factory(module_names: tuple[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': 'load_sdk_factory', 'name': 'str'}, '...'], 'implicit': True}], factory_name: str, error_message: str, kwargs: object = {}) -> object
```

Import the first available module and construct ``factory_name(**kwargs)``.

### Function `openai_choice_text`

```python
openai_choice_text(choice: object) -> str
```

Extract assistant text from a single OpenAI-compatible completion choice.

### Function `openai_finish_reason`

```python
openai_finish_reason(choice: object) -> str | None
```

Read ``finish_reason`` from an OpenAI-compatible completion choice.

### Function `openai_first_choice_text`

```python
openai_first_choice_text(response: object) -> str
```

Extract assistant text from an OpenAI-compatible chat completion response.

### Function `openai_stream_delta_text`

```python
openai_stream_delta_text(chunk: object) -> str | None
```

Extract incremental text from an OpenAI-compatible stream chunk.

### Function `resolve_json_object_mode`

```python
resolve_json_object_mode(request_response_format: object, provider_response_format: object) -> bool
```

Return True when either request or provider config requests JSON output.

### Function `resolve_max_output_tokens`

```python
resolve_max_output_tokens(request_max_output_tokens: int | None, provider_max_tokens: int | None) -> int | None
```

Prefer ``ModelRequest.max_output_tokens`` over provider config.

### Function `resolve_request_field`

```python
resolve_request_field(request_value: T | None, provider_value: T | None) -> T | None
```

Prefer ``ModelRequest`` field over ``provider_config`` when set.

### Function `resolve_temperature`

```python
resolve_temperature(request_temperature: float | None, provider_temperature: float | None) -> float | None
```

Prefer ``ModelRequest.temperature`` over provider config.

## `contextunity.router.modules.models.embeddings`

Path: `services/router/src/contextunity/router/modules/models/embeddings/__init__.py`

Embedding providers -- OpenAI, Vertex AI, and custom embedding model adapters.

## `contextunity.router.modules.models.embeddings.boundary`

Path: `services/router/src/contextunity/router/modules/models/embeddings/boundary.py`

Typed Protocol boundaries for optional embedding SDKs.

### Class `SentenceTransformerModel`

```python
class SentenceTransformerModel
```

### Class `VertexEmbeddingValues`

```python
class VertexEmbeddingValues
```

### Class `VertexTextEmbeddingModel`

```python
class VertexTextEmbeddingModel
```

### Function `first_encode_row`

```python
first_encode_row(batch: object) -> object
```

Return the first embedding row from a batch ``encode`` result.

### Function `float_vector_from_encode`

```python
float_vector_from_encode(result: object) -> list[float]
```

Normalize a single ``encode`` result row to ``list[float]``.

### Function `float_vectors_from_encode_batch`

```python
float_vectors_from_encode_batch(result: object) -> list[list[float]]
```

Normalize a batch ``encode`` result to ``list[list[float]]``.

### Function `init_vertexai`

```python
init_vertexai(project_id: str, location: str) -> None
```

Initialize the Vertex AI SDK for the given project and region.

### Function `load_sentence_transformer`

```python
load_sentence_transformer(model_name: str) -> SentenceTransformerModel
```

Load ``SentenceTransformer`` when the optional dependency is installed.

### Function `load_vertex_text_embedding_model`

```python
load_vertex_text_embedding_model(model_name: str) -> VertexTextEmbeddingModel
```

Load Vertex ``TextEmbeddingModel`` when the optional SDK is installed.

### Function `vertex_embedding_values`

```python
vertex_embedding_values(model: VertexTextEmbeddingModel, texts: list[str]) -> list[list[float]]
```

Return embedding value rows from a Vertex text embedding model.

## `contextunity.router.modules.models.embeddings.boundary.SentenceTransformerModel`

Path: `services/router/src/contextunity/router/modules/models/embeddings/boundary.py`

### Function `encode`

```python
encode(sentences: list[str]) -> object
```

## `contextunity.router.modules.models.embeddings.boundary.VertexTextEmbeddingModel`

Path: `services/router/src/contextunity/router/modules/models/embeddings/boundary.py`

### Function `from_pretrained`

```python
from_pretrained(cls, model_name: str) -> VertexTextEmbeddingModel
```

### Function `get_embeddings`

```python
get_embeddings(texts: list[str]) -> list[VertexEmbeddingValues]
```

## `contextunity.router.modules.models.embeddings.huggingface`

Path: `services/router/src/contextunity/router/modules/models/embeddings/huggingface.py`

HuggingFace embeddings provider.

### Class `HuggingFaceEmbeddings`

```python
class HuggingFaceEmbeddings
```

HuggingFace Sentence Transformers embeddings provider.

## `contextunity.router.modules.models.embeddings.huggingface.HuggingFaceEmbeddings`

Path: `services/router/src/contextunity/router/modules/models/embeddings/huggingface.py`

### Function `embed_documents`

```python
embed_documents(texts: list[str]) -> list[list[float]]
```

Return embedding vectors for a batch of documents.

### Function `embed_query`

```python
embed_query(text: str) -> list[float]
```

Return the embedding vector for a single query string.

## `contextunity.router.modules.models.embeddings.vertex`

Path: `services/router/src/contextunity/router/modules/models/embeddings/vertex.py`

Vertex AI embedding provider -- Google Cloud text-embedding model adapter.

### Class `VertexEmbeddings`

```python
class VertexEmbeddings
```

Vertex AI ``TextEmbeddingModel`` adapter — delegates to the Google Cloud SDK via a thread executor.

## `contextunity.router.modules.models.embeddings.vertex.VertexEmbeddings`

Path: `services/router/src/contextunity/router/modules/models/embeddings/vertex.py`

### Function `embed_documents`

```python
embed_documents(texts: list[str]) -> list[list[float]]
```

Return embedding vectors for a batch of documents.

### Function `embed_query`

```python
embed_query(text: str) -> list[float]
```

Return the embedding vector for a single query string.

## `contextunity.router.modules.models.langchain_boundary`

Path: `services/router/src/contextunity/router/modules/models/langchain_boundary.py`

Typed Protocol boundary for LangChain runnable tool-binding.

### Class `LangchainToolBinder`

```python
class LangchainToolBinder
```

### Function `is_langchain_tool_binder`

```python
is_langchain_tool_binder(model: object) -> TypeGuard[LangchainToolBinder]
```

Return True when *model* exposes LangChain tool-binding methods.

### Function `langchain_tool_binder`

```python
langchain_tool_binder(model: object) -> LangchainToolBinder | None
```

Return *model* when it implements LangChain tool binding.

## `contextunity.router.modules.models.langchain_boundary.LangchainToolBinder`

Path: `services/router/src/contextunity/router/modules/models/langchain_boundary.py`

### Function `bind_tools`

```python
bind_tools(tools: Sequence[object], kwargs: object = {}) -> object
```

Return a runnable with tools bound.

### Function `with_fallbacks`

```python
with_fallbacks(fallbacks: Sequence[object]) -> object
```

Return a runnable with fallback models chained.

## `contextunity.router.modules.models.llm`

Path: `services/router/src/contextunity/router/modules/models/llm/__init__.py`

LLM providers -- OpenAI, Anthropic, Google, Mistral, and custom model adapters.

## `contextunity.router.modules.models.llm._openai_compat`

Path: `services/router/src/contextunity/router/modules/models/llm/_openai_compat.py`

Shared utilities for OpenAI-compatible providers.

### Function `build_native_openai_messages`

```python
build_native_openai_messages(request: 'ModelRequest', is_reasoning_model: bool = False) -> list[dict[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': 'build_native_openai_messages', 'name': 'str'}, {'cls': 'ExprName', 'member': 'build_native_openai_messages', 'name': 'object'}], 'implicit': True}]]
```

Build native OpenAI API compatible messages with multimodal support.

### Function `build_openai_messages`

```python
build_openai_messages(request: 'ModelRequest', is_reasoning_model: bool = False) -> list[object]
```

Build OpenAI-compatible messages with multimodal support.

### Function `generate_asr_openai_compat`

```python
generate_asr_openai_compat(request: 'ModelRequest', base_url: str, api_key: str | None, provider: str, whisper_model: str = 'whisper-1') -> 'ModelResponse'
```

Generate ASR (speech-to-text) using OpenAI-compatible /audio/transcriptions.

## `contextunity.router.modules.models.llm.anthropic`

Path: `services/router/src/contextunity/router/modules/models/llm/anthropic.py`

Anthropic LLM provider (Claude) via `langchain-anthropic`.

### Class `AnthropicLLM`

```python
class AnthropicLLM
```

Claude via langchain-anthropic (text-only in this abstraction).

## `contextunity.router.modules.models.llm.anthropic.AnthropicLLM`

Path: `services/router/src/contextunity/router/modules/models/llm/anthropic.py`

### Function `get_token_count`

```python
get_token_count(text: str) -> int
```

Estimate token count via a conservative heuristic.

## `contextunity.router.modules.models.llm.groq`

Path: `services/router/src/contextunity/router/modules/models/llm/groq.py`

Groq LLM provider (OpenAI-compatible API).

### Class `GroqLLM`

```python
class GroqLLM
```

Groq provider (OpenAI-compatible).

## `contextunity.router.modules.models.llm.hf_hub`

Path: `services/router/src/contextunity/router/modules/models/llm/hf_hub.py`

HuggingFace Hub LLM provider (Remote Inference API).

### Class `HuggingFaceHubLLM`

```python
class HuggingFaceHubLLM
```

HuggingFace Hub provider (Remote Inference API).

## `contextunity.router.modules.models.llm.hf_hub_boundary`

Path: `services/router/src/contextunity/router/modules/models/llm/hf_hub_boundary.py`

Typed Protocol boundary for optional ``huggingface_hub.AsyncInferenceClient``.

### Class `HFHubAsyncClient`

```python
class HFHubAsyncClient
```

### Function `load_async_inference_client`

```python
load_async_inference_client(kwargs: object = {}) -> HFHubAsyncClient
```

Construct a typed ``AsyncInferenceClient`` when the optional dependency is installed.

## `contextunity.router.modules.models.llm.hf_hub_boundary.HFHubAsyncClient`

Path: `services/router/src/contextunity/router/modules/models/llm/hf_hub_boundary.py`

### Function `automatic_speech_recognition`

```python
automatic_speech_recognition(data: bytes) -> object
```

### Function `chat_completion`

```python
chat_completion(messages: list[dict[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': 'chat_completion', 'name': 'str'}, {'cls': 'ExprName', 'member': 'chat_completion', 'name': 'str'}], 'implicit': True}]], max_tokens: int, temperature: float, stream: bool = False) -> object | AsyncIterator[object]
```

### Function `image_to_text`

```python
image_to_text(image: bytes) -> object
```

### Function `text_classification`

```python
text_classification(prompt: str) -> object
```

### Function `text_generation`

```python
text_generation(prompt: str, max_new_tokens: int, temperature: float) -> object
```

### Function `visual_question_answering`

```python
visual_question_answering(image: bytes, question: str) -> object
```

## `contextunity.router.modules.models.llm.huggingface`

Path: `services/router/src/contextunity/router/modules/models/llm/huggingface.py`

HuggingFace Transformers LLM provider.

### Class `HuggingFaceLLM`

```python
class HuggingFaceLLM
```

HuggingFace Transformers provider for local inference.

## `contextunity.router.modules.models.llm.huggingface.HuggingFaceLLM`

Path: `services/router/src/contextunity/router/modules/models/llm/huggingface.py`

### Function `get_token_count`

```python
get_token_count(text: str) -> int
```

Tokenise *text* via the pipeline’s tokenizer; fall back to whitespace approximation.

## `contextunity.router.modules.models.llm.inception`

Path: `services/router/src/contextunity/router/modules/models/llm/inception.py`

Inception Labs LLM provider (OpenAI-compatible API).

### Class `InceptionLLM`

```python
class InceptionLLM
```

Inception Labs provider (OpenAI-compatible).

## `contextunity.router.modules.models.llm.langchain_anthropic_boundary`

Path: `services/router/src/contextunity/router/modules/models/llm/langchain_anthropic_boundary.py`

Typed boundary for optional ``langchain_anthropic.ChatAnthropic``.

### Function `load_chat_anthropic_factory`

```python
load_chat_anthropic_factory() -> _ChatAnthropicFactory
```

Return a callable that constructs ``ChatAnthropic`` instances.

## `contextunity.router.modules.models.llm.local_openai`

Path: `services/router/src/contextunity/router/modules/models/llm/local_openai.py`

Local OpenAI-compatible LLM provider (vLLM/Ollama/etc).

### Class `LocalOllamaLLM`

```python
class LocalOllamaLLM
```

Local OpenAI-compatible provider (defaulted to Ollama base URL).

### Class `LocalVllmLLM`

```python
class LocalVllmLLM
```

Local OpenAI-compatible provider (defaulted to vLLM base URL).

## `contextunity.router.modules.models.llm.openai`

Path: `services/router/src/contextunity/router/modules/models/llm/openai.py`

OpenAI LLM provider (OpenAI API).

### Class `OpenAILLM`

```python
class OpenAILLM
```

OpenAI LLM provider.

## `contextunity.router.modules.models.llm.openai_batch`

Path: `services/router/src/contextunity/router/modules/models/llm/openai_batch.py`

OpenAI Batch API provider for async batch processing.

### Class `BatchJob`

```python
class BatchJob
```

Batch job status.

### Class `BatchRequest`

```python
class BatchRequest
```

Single request in a batch job.

### Class `BatchResult`

```python
class BatchResult
```

Result from a completed batch job.

### Class `OpenAIBatchClient`

```python
class OpenAIBatchClient
```

Client for OpenAI Batch API.

### Function `run_batch_completions`

```python
run_batch_completions(config: RouterConfig, requests: list[JsonDict], model: str = 'gpt-4o-mini', description: str | None = None, wait: bool = True) -> list[BatchResult]
```

Run batch completions with simple interface.

## `contextunity.router.modules.models.llm.openai_batch.OpenAIBatchClient`

Path: `services/router/src/contextunity/router/modules/models/llm/openai_batch.py`

### Function `cancel_batch`

```python
cancel_batch(batch_id: str) -> BatchJob
```

Cancel a batch job.

### Function `create_batch`

```python
create_batch(requests: list[BatchRequest], description: str | None = None) -> BatchJob
```

Create a new batch job.

### Function `get_batch`

```python
get_batch(batch_id: str) -> BatchJob
```

Get batch job status.

### Function `get_batch_results`

```python
get_batch_results(job: BatchJob) -> list[BatchResult]
```

Get results from a completed batch job.

### Function `list_batches`

```python
list_batches(limit: int = 20) -> list[BatchJob]
```

List recent batch jobs.

### Function `wait_for_completion`

```python
wait_for_completion(batch_id: str, poll_interval: int = 60, max_wait: int = 86400) -> BatchJob
```

Wait for batch job to complete.

## `contextunity.router.modules.models.llm.openai_boundary`

Path: `services/router/src/contextunity/router/modules/models/llm/openai_boundary.py`

Typed Protocol boundary for optional ``openai`` / ``langfuse.openai`` AsyncOpenAI clients.

### Class `OpenAIAsyncClient`

```python
class OpenAIAsyncClient
```

### Function `choice_finish_reason`

```python
choice_finish_reason(choice: object) -> str | None
```

Read ``finish_reason`` from a chat completion choice object.

### Function `load_async_openai_client`

```python
load_async_openai_client(kwargs: object = {}) -> object
```

Load ``AsyncOpenAI`` from Langfuse wrapper, falling back to ``openai``.

### Function `openai_chat_content`

```python
openai_chat_content(choice: _OpenAIChatChoice) -> str
```

Extract string content from a chat completion choice.

### Function `openai_stream_delta`

```python
openai_stream_delta(chunk: _OpenAIChatStreamChunk) -> str | None
```

Extract incremental text from a streaming chunk, if present.

### Function `responses_output_text`

```python
responses_output_text(response: object) -> str
```

Extract assistant text from an OpenAI Responses API payload.

## `contextunity.router.modules.models.llm.openai_compat`

Path: `services/router/src/contextunity/router/modules/models/llm/openai_compat.py`

Shared utilities for OpenAI-compatible providers.

### Function `build_native_openai_messages`

```python
build_native_openai_messages(request: 'ModelRequest', is_reasoning_model: bool = False) -> list[ChatCompletionMessageParam]
```

Build native OpenAI API compatible messages with multimodal support.

### Function `build_openai_messages`

```python
build_openai_messages(request: 'ModelRequest', is_reasoning_model: bool = False) -> list[object]
```

Build OpenAI-compatible messages with multimodal support.

### Function `generate_asr_openai_compat`

```python
generate_asr_openai_compat(request: 'ModelRequest', base_url: str, api_key: str | None, provider: str, whisper_model: str = 'whisper-1') -> 'ModelResponse'
```

Generate ASR (speech-to-text) using OpenAI-compatible /audio/transcriptions.

## `contextunity.router.modules.models.llm.openrouter`

Path: `services/router/src/contextunity/router/modules/models/llm/openrouter.py`

OpenRouter LLM provider (OpenAI-compatible API).

### Class `OpenRouterLLM`

```python
class OpenRouterLLM
```

OpenRouter provider (OpenAI-compatible).

## `contextunity.router.modules.models.llm.perplexity`

Path: `services/router/src/contextunity/router/modules/models/llm/perplexity.py`

Perplexity LLM provider (Perplexity Sonar API).

### Class `PerplexityLLM`

```python
class PerplexityLLM
```

Perplexity LLM provider with built-in search.

## `contextunity.router.modules.models.llm.rlm`

Path: `services/router/src/contextunity/router/modules/models/llm/rlm.py`

Recursive Language Model (RLM) provider.

### Class `RLMContextHandler`

```python
class RLMContextHandler
```

Helper for preparing large contexts for RLM processing.

### Class `RLMLLM`

```python
class RLMLLM
```

Recursive Language Model provider.

## `contextunity.router.modules.models.llm.rlm.RLMContextHandler`

Path: `services/router/src/contextunity/router/modules/models/llm/rlm.py`

### Function `prepare_product_matching_prompt`

```python
prepare_product_matching_prompt(supplier_products: list[dict[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': 'prepare_product_matching_prompt', 'name': 'str'}, {'cls': 'ExprName', 'member': 'prepare_product_matching_prompt', 'name': 'object'}], 'implicit': True}]], site_products: list[dict[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': 'prepare_product_matching_prompt', 'name': 'str'}, {'cls': 'ExprName', 'member': 'prepare_product_matching_prompt', 'name': 'object'}], 'implicit': True}]], matching_instructions: str | None = None) -> str
```

Prepare RLM prompt for bulk product matching.

### Function `prepare_taxonomy_classification_prompt`

```python
prepare_taxonomy_classification_prompt(products: list[dict[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': 'prepare_taxonomy_classification_prompt', 'name': 'str'}, {'cls': 'ExprName', 'member': 'prepare_taxonomy_classification_prompt', 'name': 'object'}], 'implicit': True}]], taxonomy_tree: dict[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': 'prepare_taxonomy_classification_prompt', 'name': 'str'}, {'cls': 'ExprName', 'member': 'prepare_taxonomy_classification_prompt', 'name': 'object'}], 'implicit': True}], classification_rules: str | None = None) -> str
```

Prepare RLM prompt for bulk taxonomy classification.

## `contextunity.router.modules.models.llm.rlm_boundary`

Path: `services/router/src/contextunity/router/modules/models/llm/rlm_boundary.py`

Typed Protocol boundary for optional ``rlm`` package imports.

### Class `RLMEngine`

```python
class RLMEngine
```

### Class `RLMUsageSummary`

```python
class RLMUsageSummary
```

### Function `ensure_rlm_installed`

```python
ensure_rlm_installed() -> None
```

Import ``rlm`` or raise ``ImportError`` with install guidance.

### Function `load_rlm_engine`

```python
load_rlm_engine(kwargs: object = {}) -> RLMEngine
```

Construct an ``RLM`` runtime instance.

### Function `load_rlm_logger`

```python
load_rlm_logger(log_dir: str) -> object
```

Construct an ``RLMLogger`` for trajectory logging.

### Function `rlm_response_text`

```python
rlm_response_text(result: object) -> str
```

Extract completion text from an RLM result object.

### Function `rlm_usage_tokens`

```python
rlm_usage_tokens(result: object) -> tuple[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': 'rlm_usage_tokens', 'name': 'int'}, {'cls': 'ExprName', 'member': 'rlm_usage_tokens', 'name': 'int'}], 'implicit': True}] | None
```

Extract input/output token counts from an RLM result object.

## `contextunity.router.modules.models.llm.rlm_boundary.RLMEngine`

Path: `services/router/src/contextunity/router/modules/models/llm/rlm_boundary.py`

### Function `completion`

```python
completion(prompt: str) -> object
```

## `contextunity.router.modules.models.llm.runpod`

Path: `services/router/src/contextunity/router/modules/models/llm/runpod.py`

RunPod LLM provider (OpenAI-compatible API).

### Class `RunPodLLM`

```python
class RunPodLLM
```

RunPod provider (OpenAI-compatible).

## `contextunity.router.modules.models.llm.transformers_boundary`

Path: `services/router/src/contextunity/router/modules/models/llm/transformers_boundary.py`

Typed boundaries for optional HuggingFace ``transformers`` / ``torch`` imports.

### Function `classification_label_score`

```python
classification_label_score(row: object) -> tuple[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprBinOp', 'left': {'cls': 'ExprName', 'member': 'classification_label_score', 'name': 'str'}, 'operator': '|', 'right': 'None'}, {'cls': 'ExprBinOp', 'left': {'cls': 'ExprName', 'member': 'classification_label_score', 'name': 'float'}, 'operator': '|', 'right': 'None'}], 'implicit': True}]
```

Extract label/score from a transformers classification row.

### Function `load_transformers_pipeline`

```python
load_transformers_pipeline() -> _TransformersPipelineFactory
```

Return ``transformers.pipeline`` when installed.

### Function `object_dict_get_str`

```python
object_dict_get_str(data: object, key: str) -> str | None
```

Read a string field from an object dict payload.

### Function `tokenizer_encode_length`

```python
tokenizer_encode_length(tokenizer: object, text: str) -> int | None
```

Return token count from a tokenizer ``encode`` call when supported.

### Function `torch_cuda_device_index`

```python
torch_cuda_device_index() -> int
```

Return ``0`` when CUDA is available, otherwise ``-1`` for CPU pipelines.

## `contextunity.router.modules.models.llm.types`

Path: `services/router/src/contextunity/router/modules/models/llm/types.py`

Typed LLM provider configurations.

### Class `AnthropicProviderConfig`

```python
class AnthropicProviderConfig
```

Anthropic-specific generation parameters.

### Class `BaseLLMProviderConfig`

```python
class BaseLLMProviderConfig
```

Universal LLM generation parameters shared across all providers.

### Class `GroqProviderConfig`

```python
class GroqProviderConfig
```

Groq-specific generation parameters.

### Class `HFHubProviderConfig`

```python
class HFHubProviderConfig
```

HuggingFace Hub / Inference API parameters.

### Class `InceptionProviderConfig`

```python
class InceptionProviderConfig
```

Inception (Mercury) provider parameters.

### Class `LocalProviderConfig`

```python
class LocalProviderConfig
```

Local OpenAI-compatible server parameters.

### Class `OpenAIProviderConfig`

```python
class OpenAIProviderConfig
```

OpenAI-specific generation parameters.

### Class `OpenRouterProviderConfig`

```python
class OpenRouterProviderConfig
```

OpenRouter-specific generation parameters.

### Class `PerplexityProviderConfig`

```python
class PerplexityProviderConfig
```

Perplexity-specific generation parameters.

### Class `RunPodProviderConfig`

```python
class RunPodProviderConfig
```

RunPod serverless provider parameters.

### Class `VertexProviderConfig`

```python
class VertexProviderConfig
```

Google Vertex AI generation parameters.

### Function `parse_reasoning_effort`

```python
parse_reasoning_effort(raw: object) -> ReasoningEffort | None
```

Validate and narrow a raw config value to ReasoningEffort.

## `contextunity.router.modules.models.llm.types.BaseLLMProviderConfig`

Path: `services/router/src/contextunity/router/modules/models/llm/types.py`

### Function `get_max_tokens`

```python
get_max_tokens() -> int | None
```

Return whichever max-token field is set (prefer explicit).

## `contextunity.router.modules.models.llm.vertex`

Path: `services/router/src/contextunity/router/modules/models/llm/vertex.py`

Vertex AI-backed LLM provider (ported from `contextunity.router.cortex.llm`).

### Class `VertexLLM`

```python
class VertexLLM
```

Vertex Gemini via langchain-google-genai.

## `contextunity.router.modules.models.llm.vertex.VertexLLM`

Path: `services/router/src/contextunity/router/modules/models/llm/vertex.py`

### Function `get_token_count`

```python
get_token_count(text: str) -> int
```

Count tokens using the underlying model tokenizer.

## `contextunity.router.modules.models.llm.vertex_boundary`

Path: `services/router/src/contextunity/router/modules/models/llm/vertex_boundary.py`

Typed Protocol boundary for langchain-google-vertexai and Google auth.

### Class `GoogleCredentialsProtocol`

```python
class GoogleCredentialsProtocol
```

### Class `VertexRawModel`

```python
class VertexRawModel
```

### Function `load_adc_credentials`

```python
load_adc_credentials() -> GoogleCredentialsProtocol | None
```

Load Application Default Credentials when available.

### Function `load_chat_vertex_ai`

```python
load_chat_vertex_ai(kwargs: object = {}) -> VertexRawModel
```

Construct ``ChatVertexAI`` when the optional dependency is installed.

### Function `load_credentials_from_file`

```python
load_credentials_from_file(path: str) -> GoogleCredentialsProtocol
```

Load service-account credentials from *path*.

### Function `refresh_credentials`

```python
refresh_credentials(creds: GoogleCredentialsProtocol) -> None
```

Refresh *creds* using the Google auth transport request helper.

### Function `vertex_ai_message_text`

```python
vertex_ai_message_text(msg: object) -> str
```

Extract assistant text from a LangChain AIMessage-like object.

### Function `vertex_chunk_content_text`

```python
vertex_chunk_content_text(raw_content: object) -> str
```

Normalize streaming chunk content to plain text.

### Function `vertex_response_metadata`

```python
vertex_response_metadata(msg: object) -> JsonDict | None
```

Read ``response_metadata`` from a LangChain message when present.

### Function `vertex_usage_metadata_mapping`

```python
vertex_usage_metadata_mapping(um: object) -> JsonDict
```

Normalize usage metadata objects to a token-count mapping.

## `contextunity.router.modules.models.llm.vertex_boundary.GoogleCredentialsProtocol`

Path: `services/router/src/contextunity/router/modules/models/llm/vertex_boundary.py`

### Function `refresh`

```python
refresh(request: object) -> None
```

## `contextunity.router.modules.models.llm.vertex_boundary.VertexRawModel`

Path: `services/router/src/contextunity/router/modules/models/llm/vertex_boundary.py`

### Function `ainvoke`

```python
ainvoke(input: list[BaseMessage]) -> object
```

### Function `astream`

```python
astream(input: list[BaseMessage]) -> AsyncIterator[object]
```

### Function `bind`

```python
bind(kwargs: object = {}) -> object
```

### Function `get_num_tokens`

```python
get_num_tokens(text: str) -> int
```

## `contextunity.router.modules.models.registry`

Path: `services/router/src/contextunity/router/modules/models/registry/__init__.py`

Model registry -- unified provider resolution, fallback chains, and cost tracking for LLMs and embeddings.

## `contextunity.router.modules.models.registry.core`

Path: `services/router/src/contextunity/router/modules/models/registry/core.py`

Registry core -- provider instantiation, caching, and lookup by model identifier.

### Class `ModelKey`

```python
class ModelKey
```

Parsed model provider and name identifiers.

### Class `Registry`

```python
class Registry
```

Generic registry for lazy-loaded provider classes.

## `contextunity.router.modules.models.registry.core.ModelKey`

Path: `services/router/src/contextunity/router/modules/models/registry/core.py`

### Function `as_str`

```python
as_str() -> str
```

Format the key as a standard provider/name string.

## `contextunity.router.modules.models.registry.core.Registry`

Path: `services/router/src/contextunity/router/modules/models/registry/core.py`

### Function `get`

```python
get(key: str) -> type[TProvider]
```

Retrieve a registered item by its key, resolving and loading it lazily if needed.

### Function `register`

```python
register(key: str, value: type[TProvider], overwrite: bool = False) -> None
```

Explicitly register an item in the registry.

## `contextunity.router.modules.models.registry.fallback`

Path: `services/router/src/contextunity/router/modules/models/registry/fallback.py`

Fallback strategies -- automatic provider failover on rate-limit, timeout, or model unavailability.

### Class `FallbackModel`

```python
class FallbackModel
```

Model wrapper that implements fallback strategies.

## `contextunity.router.modules.models.registry.fallback.FallbackModel`

Path: `services/router/src/contextunity/router/modules/models/registry/fallback.py`

### Function `bind_tools`

```python
bind_tools(tools: Sequence[object], kwargs: object = {}) -> object
```

Bind tools to all candidate langchain models with fallback chain.

### Function `generate`

```python
generate(request: ModelRequest, retry_policy: RetryPolicy | None = None, kwargs: object = {}) -> ModelResponse
```

Bypass wrapper-level brain events — delegates directly to ``_generate``.

### Function `get_token_count`

```python
get_token_count(text: str) -> int
```

Use first available model for token counting.

### Function `stream`

```python
stream(request: ModelRequest) -> AsyncIterator[ModelStreamEvent]
```

Yield stream events via ``super().stream()`` which enriches usage cost.

## `contextunity.router.modules.models.registry.main`

Path: `services/router/src/contextunity/router/modules/models/registry/main.py`

Main Model Registry -- singleton that loads provider config and exposes the unified model resolution API.

### Class `ModelRegistry`

```python
class ModelRegistry
```

Registry for AI models.

## `contextunity.router.modules.models.registry.main.ModelRegistry`

Path: `services/router/src/contextunity/router/modules/models/registry/main.py`

### Function `create_embeddings`

```python
create_embeddings(key: str, config: RouterConfig | None = None, kwargs: object = {}) -> BaseEmbeddings
```

Instantiate an embeddings model by explicit key with optional provider kwargs.

### Function `create_llm`

```python
create_llm(key: str, config: RouterConfig | None = None, kwargs: object = {}) -> BaseLLM
```

Instantiate an LLM by explicit key, resolving API credentials via Shield or inline secrets.

### Function `get_embeddings`

```python
get_embeddings(key: str | None = None, config: RouterConfig | None = None) -> BaseEmbeddings
```

Resolve and instantiate an embeddings model.

### Function `get_llm`

```python
get_llm(key: str | None = None, config: RouterConfig | None = None) -> BaseLLM
```

Resolve and instantiate an LLM by ``provider/model`` key.

### Function `get_llm_with_fallback`

```python
get_llm_with_fallback(key: str | None = None, fallback_keys: list[str] | None = None, strategy: ModelSelectionStrategy = 'fallback', config: RouterConfig | None = None, budget_usd: float | None = None) -> BaseLLM
```

Get a model with fallback support.

### Function `register_embeddings`

```python
register_embeddings(provider: str, name: str) -> Callable[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprList', 'elements': [{'cls': 'ExprSubscript', 'left': {'cls': 'ExprName', 'member': 'register_embeddings', 'name': 'type'}, 'slice': {'cls': 'ExprName', 'member': 'register_embeddings', 'name': 'BaseEmbeddings'}}]}, {'cls': 'ExprSubscript', 'left': {'cls': 'ExprName', 'member': 'register_embeddings', 'name': 'type'}, 'slice': {'cls': 'ExprName', 'member': 'register_embeddings', 'name': 'BaseEmbeddings'}}], 'implicit': True}]
```

Decorator: register an embeddings class under ``provider/name`` in the embeddings registry.

### Function `register_llm`

```python
register_llm(provider: str, name: str) -> Callable[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprList', 'elements': [{'cls': 'ExprSubscript', 'left': {'cls': 'ExprName', 'member': 'register_llm', 'name': 'type'}, 'slice': {'cls': 'ExprName', 'member': 'register_llm', 'name': 'BaseLLM'}}]}, {'cls': 'ExprSubscript', 'left': {'cls': 'ExprName', 'member': 'register_llm', 'name': 'type'}, 'slice': {'cls': 'ExprName', 'member': 'register_llm', 'name': 'BaseLLM'}}], 'implicit': True}]
```

Decorator: register an LLM class under ``provider/name`` in the LLM registry.

## `contextunity.router.modules.models.registry.types`

Path: `services/router/src/contextunity/router/modules/models/registry/types.py`

Types and built-in mappings for the registry.

## `contextunity.router.modules.models.types`

Path: `services/router/src/contextunity/router/modules/models/types.py`

Strongly-typed Pydantic models for multimodal model contracts.

### Class `AudioPart`

```python
class AudioPart
```

Audio input part.

### Class `ErrorEvent`

```python
class ErrorEvent
```

Error during generation.

### Class `FinalTextEvent`

```python
class FinalTextEvent
```

Final complete text.

### Class `ImagePart`

```python
class ImagePart
```

Image input part.

### Class `ModelBudgetExceededError`

```python
class ModelBudgetExceededError
```

Raised when cumulative cost exceeds the per-request ``budget_usd`` cap.

### Class `ModelCapabilities`

```python
class ModelCapabilities
```

Model capabilities declaration.

### Class `ModelCapabilityError`

```python
class ModelCapabilityError
```

Raised when a model doesn't support required modalities.

### Class `ModelError`

```python
class ModelError
```

Base exception for model-related errors.

### Class `ModelExhaustedError`

```python
class ModelExhaustedError
```

Raised when all candidate models fail for reasons other than capability mismatch.

### Class `ModelPart`

```python
class ModelPart
```

Base class for model input parts (text, image, audio).

### Class `ModelQuotaExhaustedError`

```python
class ModelQuotaExhaustedError
```

Raised when API quota/billing is exhausted (NOT transient, should fallback immediately).

### Class `ModelRateLimitError`

```python
class ModelRateLimitError
```

Raised on rate limiting (transient, can retry after delay).

### Class `ModelRequest`

```python
class ModelRequest
```

Multimodal model request.

### Class `ModelResponse`

```python
class ModelResponse
```

Complete generation result returned by a provider’s ``_generate()`` method.

### Class `ModelResponseFormatError`

```python
class ModelResponseFormatError
```

Raised when the model returns a response that violates the requested format.

### Class `ModelStreamEvent`

```python
class ModelStreamEvent
```

Base class for streaming events.

### Class `ModelTimeoutError`

```python
class ModelTimeoutError
```

Raised on generation timeout.

### Class `ModelType`

```python
class ModelType
```

Discriminator for model registry variants.

### Class `ProviderInfo`

```python
class ProviderInfo
```

Normalized provider information.

### Class `ResponseFormat`

```python
class ResponseFormat
```

Strict output contract for LLM nodes.

### Class `TextDeltaEvent`

```python
class TextDeltaEvent
```

Incremental text delta.

### Class `TextPart`

```python
class TextPart
```

Text input part.

### Class `UsageEvent`

```python
class UsageEvent
```

Trailing stream event carrying token usage and cost data.

### Class `UsageStats`

```python
class UsageStats
```

Token usage statistics.

### Class `VideoPart`

```python
class VideoPart
```

Video input part.

## `contextunity.router.modules.models.types.ModelCapabilities`

Path: `services/router/src/contextunity/router/modules/models/types.py`

### Function `supports`

```python
supports(required: set[str]) -> bool
```

Check if this model supports all required modalities.

## `contextunity.router.modules.models.types.ModelRequest`

Path: `services/router/src/contextunity/router/modules/models/types.py`

### Function `required_modalities`

```python
required_modalities() -> set[str]
```

Extract the set of required modalities from parts.

### Function `to_text_prompt`

```python
to_text_prompt(include_system: bool = False) -> str
```

Concatenate text-only parts (and optionally the system prompt) into a single plain string.

## `contextunity.router.modules.models.types.UsageStats`

Path: `services/router/src/contextunity/router/modules/models/types.py`

### Function `estimate_cost`

```python
estimate_cost(model_name: str) -> 'UsageStats'
```

Fill in cost fields from token counts and model price table.

## `contextunity.router.modules.observability`

Path: `services/router/src/contextunity/router/modules/observability/__init__.py`

Observability module -- pluggable tracing, metrics, and event handlers (Langfuse, Brain tracer).

## `contextunity.router.modules.observability.astream_tracer_replay`

Path: `services/router/src/contextunity/router/modules/observability/astream_tracer_replay.py`

Replay LangGraph ``astream_events`` v2 payloads into ``BrainAutoTracer``.

### Function `replay_astream_event_to_tracer`

```python
replay_astream_event_to_tracer(tracer: BrainAutoTracer, event: dict[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': 'replay_astream_event_to_tracer', 'name': 'str'}, {'cls': 'ExprName', 'member': 'replay_astream_event_to_tracer', 'name': 'object'}], 'implicit': True}]) -> None
```

Feed one ``astream_events`` v2 event into ``BrainAutoTracer`` callbacks.

## `contextunity.router.modules.observability.auto_tracer`

Path: `services/router/src/contextunity/router/modules/observability/auto_tracer.py`

Universal automatic LangGraph tracer for contextunity.brain.

### Class `BrainAutoTracer`

```python
class BrainAutoTracer
```

Automatically records all Langchain/LangGraph execution steps into a hierarchical

## `contextunity.router.modules.observability.auto_tracer.BrainAutoTracer`

Path: `services/router/src/contextunity/router/modules/observability/auto_tracer.py`

### Function `find_span_by_node`

```python
find_span_by_node(node_name: str) -> SpanDict | None
```

Find an active group span by its node name.

### Function `get_active_parent_list`

```python
get_active_parent_list(parent_run_id: UUID | None) -> list[SpanDict]
```

Resolve the active parent span's children list for nesting.

### Function `get_nested_steps`

```python
get_nested_steps() -> list[SpanDict]
```

Return the fully built hierarchical steps tree.

### Function `get_token_usage`

```python
get_token_usage() -> dict[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': 'get_token_usage', 'name': 'str'}, {'cls': 'ExprName', 'member': 'get_token_usage', 'name': 'float'}], 'implicit': True}]
```

Aggregate token usage and cost across all llm spans.

### Function `get_tool_calls_summary`

```python
get_tool_calls_summary() -> list[dict[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': 'get_tool_calls_summary', 'name': 'str'}, {'cls': 'ExprName', 'member': 'get_tool_calls_summary', 'name': 'str'}], 'implicit': True}]]
```

Return a flat list of executed tool calls for summary.

### Function `on_chain_error`

```python
on_chain_error(error: BaseException, run_id: UUID, parent_run_id: UUID | None = None, kwargs: object = {}) -> None
```

On chain error.

### Function `on_chat_model_error`

```python
on_chat_model_error(error: BaseException, run_id: UUID, parent_run_id: UUID | None = None, kwargs: object = {}) -> None
```

On chat model error.

### Function `on_tool_error`

```python
on_tool_error(error: BaseException, run_id: UUID, parent_run_id: UUID | None = None, kwargs: object = {}) -> None
```

On tool error.

## `contextunity.router.modules.observability.brain_event_handlers`

Path: `services/router/src/contextunity/router/modules/observability/brain_event_handlers.py`

BrainEvent custom event handler mixin for BrainAutoTracer.

### Class `BrainEventMixin`

```python
class BrainEventMixin
```

Mixin providing BrainEvent custom event handling.

## `contextunity.router.modules.observability.brain_event_handlers.BrainEventMixin`

Path: `services/router/src/contextunity/router/modules/observability/brain_event_handlers.py`

### Function `handle_llm_end`

```python
handle_llm_end(node_name: str | None, data: dict[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': 'handle_llm_end', 'name': 'str'}, {'cls': 'ExprName', 'member': 'handle_llm_end', 'name': 'object'}], 'implicit': True}], run_id: UUID) -> None
```

Close the active LLM span with timing, tokens, and cost.

### Function `handle_llm_error`

```python
handle_llm_error(node_name: str | None, data: dict[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': 'handle_llm_error', 'name': 'str'}, {'cls': 'ExprName', 'member': 'handle_llm_error', 'name': 'object'}], 'implicit': True}], run_id: UUID) -> None
```

Mark the active LLM span as errored.

### Function `handle_llm_start`

```python
handle_llm_start(node_name: str | None, data: dict[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': 'handle_llm_start', 'name': 'str'}, {'cls': 'ExprName', 'member': 'handle_llm_start', 'name': 'object'}], 'implicit': True}], run_id: UUID) -> None
```

Create a child LLM span under the active node group.

### Function `handle_tool_result`

```python
handle_tool_result(node_name: str | None, data: dict[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': 'handle_tool_result', 'name': 'str'}, {'cls': 'ExprName', 'member': 'handle_tool_result', 'name': 'object'}], 'implicit': True}], run_id: UUID) -> None
```

Create a completed tool span from a federated/platform tool_result event.

### Function `on_custom_event`

```python
on_custom_event(name: str, data: object, run_id: UUID, tags: list[str] | None = None, metadata: dict[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': 'on_custom_event', 'name': 'str'}, {'cls': 'ExprName', 'member': 'on_custom_event', 'name': 'object'}], 'implicit': True}] | None = None, kwargs: object = {}) -> None
```

Handle BrainEvent custom events from graph node executors.

## `contextunity.router.modules.observability.brain_event_parse`

Path: `services/router/src/contextunity/router/modules/observability/brain_event_parse.py`

Parse ``brain_event`` custom callback payloads into typed fields.

### Function `parse_brain_custom_event`

```python
parse_brain_custom_event(data: object) -> tuple[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': 'parse_brain_custom_event', 'name': 'str'}, {'cls': 'ExprBinOp', 'left': {'cls': 'ExprName', 'member': 'parse_brain_custom_event', 'name': 'str'}, 'operator': '|', 'right': 'None'}, {'cls': 'ExprSubscript', 'left': {'cls': 'ExprName', 'member': 'parse_brain_custom_event', 'name': 'dict'}, 'slice': {'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': 'parse_brain_custom_event', 'name': 'str'}, {'cls': 'ExprName', 'member': 'parse_brain_custom_event', 'name': 'object'}], 'implicit': True}}], 'implicit': True}] | None
```

Return ``(event_type, node_name, payload)`` from a custom callback payload.

## `contextunity.router.modules.observability.brain_tracer`

Path: `services/router/src/contextunity/router/modules/observability/brain_tracer.py`

Brain trace callback handler — collects LLM step spans for Brain storage.

### Class `BrainTraceCallbackHandler`

```python
class BrainTraceCallbackHandler
```

Langchain callback that collects LLM step spans for Brain trace storage.

## `contextunity.router.modules.observability.contracts`

Path: `services/router/src/contextunity/router/modules/observability/contracts.py`

Shared contracts for observability tracer mixins.

### Class `BrainEventMixinHost`

```python
class BrainEventMixinHost
```

Host protocol for ``BrainEventMixin`` custom event handlers.

### Class `LangchainCallbackMixinHost`

```python
class LangchainCallbackMixinHost
```

Host protocol for ``LangchainCallbackMixin`` callback methods.

### Class `TracerHost`

```python
class TracerHost
```

Minimum host interface required by tracer mixins.

### Function `copy_object_dict`

```python
copy_object_dict(raw: object) -> dict[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': 'copy_object_dict', 'name': 'str'}, {'cls': 'ExprName', 'member': 'copy_object_dict', 'name': 'object'}], 'implicit': True}]
```

Copy a runtime object mapping into ``dict[str, object]`` when possible.

### Function `is_span_dict`

```python
is_span_dict(value: object) -> TypeGuard[SpanDict]
```

Narrow callback span payloads; validates known keys when present.

### Function `run_key`

```python
run_key(run_id: UUID | str | None) -> str
```

Normalize callback run ids to dict-safe string keys.

### Function `span_children`

```python
span_children(parent: SpanDict) -> list[SpanDict]
```

Return (and initialize) the mutable ``children`` list on a span dict.

## `contextunity.router.modules.observability.contracts.BrainEventMixinHost`

Path: `services/router/src/contextunity/router/modules/observability/contracts.py`

### Function `handle_llm_end`

```python
handle_llm_end(node_name: str | None, data: dict[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': 'handle_llm_end', 'name': 'str'}, {'cls': 'ExprName', 'member': 'handle_llm_end', 'name': 'object'}], 'implicit': True}], run_id: UUID) -> None
```

### Function `handle_llm_error`

```python
handle_llm_error(node_name: str | None, data: dict[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': 'handle_llm_error', 'name': 'str'}, {'cls': 'ExprName', 'member': 'handle_llm_error', 'name': 'object'}], 'implicit': True}], run_id: UUID) -> None
```

### Function `handle_llm_start`

```python
handle_llm_start(node_name: str | None, data: dict[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': 'handle_llm_start', 'name': 'str'}, {'cls': 'ExprName', 'member': 'handle_llm_start', 'name': 'object'}], 'implicit': True}], run_id: UUID) -> None
```

### Function `handle_tool_result`

```python
handle_tool_result(node_name: str | None, data: dict[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': 'handle_tool_result', 'name': 'str'}, {'cls': 'ExprName', 'member': 'handle_tool_result', 'name': 'object'}], 'implicit': True}], run_id: UUID) -> None
```

## `contextunity.router.modules.observability.contracts.LangchainCallbackMixinHost`

Path: `services/router/src/contextunity/router/modules/observability/contracts.py`

### Function `handle_model_end`

```python
handle_model_end(response: object, run_id: UUID, parent_run_id: UUID | None = None, kwargs: object = {}) -> None
```

### Function `read_token_delta`

```python
read_token_delta(outputs: object) -> tuple[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': 'read_token_delta', 'name': 'int'}, {'cls': 'ExprName', 'member': 'read_token_delta', 'name': 'int'}, {'cls': 'ExprName', 'member': 'read_token_delta', 'name': 'float'}], 'implicit': True}] | None
```

## `contextunity.router.modules.observability.contracts.TracerHost`

Path: `services/router/src/contextunity/router/modules/observability/contracts.py`

### Function `find_span_by_node`

```python
find_span_by_node(node_name: str) -> SpanDict | None
```

### Function `get_active_parent_list`

```python
get_active_parent_list(parent_run_id: UUID | None) -> list[SpanDict]
```

## `contextunity.router.modules.observability.langchain_handlers`

Path: `services/router/src/contextunity/router/modules/observability/langchain_handlers.py`

LangChain callback handler mixin for BrainAutoTracer.

### Class `LangchainCallbackMixin`

```python
class LangchainCallbackMixin
```

Mixin providing standard LangChain AsyncCallbackHandler methods.

### Function `propagate_chain_tokens_to_assistants`

```python
propagate_chain_tokens_to_assistants(span: SpanDict) -> None
```

Copy chain node token deltas onto assistant children still at zero.

## `contextunity.router.modules.observability.langchain_handlers.LangchainCallbackMixin`

Path: `services/router/src/contextunity/router/modules/observability/langchain_handlers.py`

### Function `handle_model_end`

```python
handle_model_end(response: object, run_id: UUID, parent_run_id: UUID | None = None, kwargs: object = {}) -> None
```

Shared logic for LLM completion — token extraction, timing, cost.

### Function `on_chain_end`

```python
on_chain_end(outputs: dict[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': 'on_chain_end', 'name': 'str'}, {'cls': 'ExprName', 'member': 'on_chain_end', 'name': 'object'}], 'implicit': True}], run_id: UUID, parent_run_id: UUID | None = None, kwargs: object = {}) -> None
```

On chain end.

### Function `on_chain_start`

```python
on_chain_start(serialized: dict[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': 'on_chain_start', 'name': 'str'}, {'cls': 'ExprName', 'member': 'on_chain_start', 'name': 'object'}], 'implicit': True}], inputs: dict[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': 'on_chain_start', 'name': 'str'}, {'cls': 'ExprName', 'member': 'on_chain_start', 'name': 'object'}], 'implicit': True}], run_id: UUID, parent_run_id: UUID | None = None, tags: list[str] | None = None, kwargs: object = {}) -> None
```

On chain start.

### Function `on_chat_model_end`

```python
on_chat_model_end(response: object, run_id: UUID, parent_run_id: UUID | None = None, kwargs: object = {}) -> None
```

On chat model end.

### Function `on_chat_model_start`

```python
on_chat_model_start(serialized: dict[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': 'on_chat_model_start', 'name': 'str'}, {'cls': 'ExprName', 'member': 'on_chat_model_start', 'name': 'object'}], 'implicit': True}], messages: list[list[BaseMessage]], run_id: UUID, parent_run_id: UUID | None = None, kwargs: object = {}) -> None
```

On chat model start.

### Function `on_llm_end`

```python
on_llm_end(response: object, run_id: UUID, parent_run_id: UUID | None = None, kwargs: object = {}) -> None
```

On llm end.

### Function `on_tool_end`

```python
on_tool_end(output: object, run_id: UUID, parent_run_id: UUID | None = None, kwargs: object = {}) -> None
```

On tool end.

### Function `on_tool_start`

```python
on_tool_start(serialized: dict[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': 'on_tool_start', 'name': 'str'}, {'cls': 'ExprName', 'member': 'on_tool_start', 'name': 'object'}], 'implicit': True}], input_str: str, run_id: UUID, parent_run_id: UUID | None = None, kwargs: object = {}) -> None
```

On tool start.

### Function `read_token_delta`

```python
read_token_delta(outputs: object) -> tuple[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': 'read_token_delta', 'name': 'int'}, {'cls': 'ExprName', 'member': 'read_token_delta', 'name': 'int'}, {'cls': 'ExprName', 'member': 'read_token_delta', 'name': 'float'}], 'implicit': True}] | None
```

Read cumulative token usage from ``outputs`` (or its ``update`` envelope).

## `contextunity.router.modules.observability.langchain_usage`

Path: `services/router/src/contextunity/router/modules/observability/langchain_usage.py`

Token usage extraction helpers for LangChain callback responses.

### Class `AttributeCarrier`

```python
class AttributeCarrier
```

Generic attribute carrier for token usage metadata objects.

### Class `LangchainGeneration`

```python
class LangchainGeneration
```

Single generation chunk from a LangChain LLM result.

### Class `LangchainLLMResult`

```python
class LangchainLLMResult
```

Minimal LangChain LLM result surface for token extraction.

### Class `LangchainMessage`

```python
class LangchainMessage
```

Chat message attached to a generation chunk.

### Class `LangchainUsageDict`

```python
class LangchainUsageDict
```

Normalized token usage extracted from LangChain LLM responses.

### Function `extract_generation_text`

```python
extract_generation_text(response: object) -> str
```

Extract primary generation text from a LangChain LLM response object.

### Function `extract_langchain_usage`

```python
extract_langchain_usage(response: object) -> LangchainUsageDict
```

Extract token usage from classic and modern LangChain LLM response shapes.

## `contextunity.router.modules.observability.langfuse`

Path: `services/router/src/contextunity/router/modules/observability/langfuse.py`

Langfuse telemetry for LangGraph/LangChain.

### Class `LangfuseRequestCtx`

```python
class LangfuseRequestCtx
```

Trusted Langfuse settings plus request-controlled enablement.

### Function `flush`

```python
flush(langfuse_ctx: LangfuseRequestCtx | None = None) -> None
```

Flush pending langfuse events.

### Function `get_current_trace_context`

```python
get_current_trace_context() -> dict[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': 'get_current_trace_context', 'name': 'str'}, {'cls': 'ExprName', 'member': 'get_current_trace_context', 'name': 'str'}], 'implicit': True}] | None
```

Retrieve the requested current trace context.

### Function `get_langfuse_callbacks`

```python
get_langfuse_callbacks(session_id: str | None = None, user_id: str | None = None, platform: str | None = None, tags: list[str] | None = None, langfuse_ctx: LangfuseRequestCtx | None = None) -> list['BaseCallbackHandler']
```

Return LangChain callback handlers for Langfuse tracing.

### Function `get_langfuse_trace_id`

```python
get_langfuse_trace_id() -> str
```

Extract the current Langfuse/OTel trace ID.

### Function `get_langfuse_trace_url`

```python
get_langfuse_trace_url(langfuse_ctx: LangfuseRequestCtx | None = None) -> str
```

Build a direct langfuse dashboard url for the current active trace.

### Function `retrieval_span`

```python
retrieval_span(name: str, input_data: dict[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': 'retrieval_span', 'name': 'str'}, {'cls': 'ExprName', 'member': 'retrieval_span', 'name': 'object'}], 'implicit': True}] | None = None, langfuse_ctx: LangfuseRequestCtx | None = None) -> Generator[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprSubscript', 'left': {'cls': 'ExprName', 'member': 'retrieval_span', 'name': 'dict'}, 'slice': {'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': 'retrieval_span', 'name': 'str'}, {'cls': 'ExprName', 'member': 'retrieval_span', 'name': 'object'}], 'implicit': True}}, 'None', 'None'], 'implicit': True}]
```

Create a Langfuse span for a retrieval-like operation.

### Function `trace_context`

```python
trace_context(session_id: str, platform: str, name: str = 'rag_request', user_id: str | None = None, trace_input: object | None = None, trace_metadata: dict[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': 'trace_context', 'name': 'str'}, {'cls': 'ExprName', 'member': 'trace_context', 'name': 'object'}], 'implicit': True}] | None = None, trace_tags: list[str] | None = None, trace_id: str | None = None, parent_span_id: str | None = None, tenant_id: str | None = None, agent_id: str | None = None, graph_name: str | None = None, langfuse_ctx: LangfuseRequestCtx | None = None) -> Generator[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprBinOp', 'left': {'cls': 'ExprName', 'member': 'trace_context', 'name': 'object'}, 'operator': '|', 'right': 'None'}, 'None', 'None'], 'implicit': True}]
```

Open a Langfuse trace span for the current request; yield the trace object and flush on exit.

## `contextunity.router.modules.observability.langfuse.LangfuseRequestCtx`

Path: `services/router/src/contextunity/router/modules/observability/langfuse.py`

### Function `effective_host`

```python
effective_host() -> str
```

Return the Langfuse host URL, falling back to the shared config.

### Function `effective_project_id`

```python
effective_project_id() -> str
```

Return the Langfuse project ID, falling back to the shared config.

### Function `effective_public_key`

```python
effective_public_key() -> str
```

Return the instance public key, falling back to the shared config.

### Function `effective_secret_key`

```python
effective_secret_key() -> str
```

Effective secret key.

### Function `from_metadata`

```python
from_metadata(cls, metadata: dict[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': 'from_metadata', 'name': 'str'}, {'cls': 'ExprName', 'member': 'from_metadata', 'name': 'object'}], 'implicit': True}] | None) -> 'LangfuseRequestCtx'
```

Extract langfuse settings from request execution metadata.

## `contextunity.router.modules.protocols`

Path: `services/router/src/contextunity/router/modules/protocols/__init__.py`

Protocols (external communication contracts).

## `contextunity.router.modules.protocols.a2a`

Path: `services/router/src/contextunity/router/modules/protocols/a2a.py`

A2A protocol -- agent-to-agent communication stubs for federated multi-agent workflows.

### Class `A2AMessage`

```python
class A2AMessage
```

Delegation message between agents.

## `contextunity.router.modules.protocols.a2ui`

Path: `services/router/src/contextunity/router/modules/protocols/a2ui.py`

A2UI protocol -- agent-to-UI event streaming stubs for real-time frontend updates.

### Class `A2UIWidget`

```python
class A2UIWidget
```

Structured UI widget emitted by agents.

## `contextunity.router.modules.protocols.agui`

Path: `services/router/src/contextunity/router/modules/protocols/agui/__init__.py`

AG-UI protocol adapter (migrated from `contextunity.router.integrations.agui`).

## `contextunity.router.modules.protocols.agui.contextunit_mapper`

Path: `services/router/src/contextunity/router/modules/protocols/agui/contextunit_mapper.py`

ContextUnit -> AG-UI mapping helpers.

### Function `contextunit_to_agui_event`

```python
contextunit_to_agui_event(unit: ContextUnit) -> AguiEventDict
```

Convert ContextUnit into a generic AG-UI event payload.

## `contextunity.router.modules.protocols.agui.events`

Path: `services/router/src/contextunity/router/modules/protocols/agui/events.py`

AG-UI tool event definitions.

### Class `AguiEventDict`

```python
class AguiEventDict
```

Wire-format envelope for AG-UI tool-call events (serialized to JSON).

### Class `ToolCallArgs`

```python
class ToolCallArgs
```

Carries the resolved arguments for a tool invocation.

### Class `ToolCallEnd`

```python
class ToolCallEnd
```

Marks the end of a tool invocation (before result is available).

### Class `ToolCallResult`

```python
class ToolCallResult
```

Carries the return value of a completed tool invocation.

### Class `ToolCallStart`

```python
class ToolCallStart
```

Emitted when the agent begins a tool invocation.

## `contextunity.router.modules.protocols.agui.events.ToolCallArgs`

Path: `services/router/src/contextunity/router/modules/protocols/agui/events.py`

### Function `to_dict`

```python
to_dict() -> AguiEventDict
```

Serialize to an ``AguiEventDict`` wire-format envelope.

## `contextunity.router.modules.protocols.agui.events.ToolCallEnd`

Path: `services/router/src/contextunity/router/modules/protocols/agui/events.py`

### Function `to_dict`

```python
to_dict() -> AguiEventDict
```

Serialize to an ``AguiEventDict`` wire-format envelope.

## `contextunity.router.modules.protocols.agui.events.ToolCallResult`

Path: `services/router/src/contextunity/router/modules/protocols/agui/events.py`

### Function `to_dict`

```python
to_dict() -> AguiEventDict
```

Serialize to an ``AguiEventDict`` wire-format envelope.

## `contextunity.router.modules.protocols.agui.events.ToolCallStart`

Path: `services/router/src/contextunity/router/modules/protocols/agui/events.py`

### Function `to_dict`

```python
to_dict() -> AguiEventDict
```

Serialize to an ``AguiEventDict`` wire-format envelope.

## `contextunity.router.modules.protocols.agui.mapper`

Path: `services/router/src/contextunity/router/modules/protocols/agui/mapper.py`

AG-UI event mapper.

### Class `AguiMapper`

```python
class AguiMapper
```

Maps tool events to AG-UI protocol events.

## `contextunity.router.modules.protocols.agui.mapper.AguiMapper`

Path: `services/router/src/contextunity/router/modules/protocols/agui/mapper.py`

### Function `clear_tool_call`

```python
clear_tool_call(tool_name: str, tool_key: str | None = None) -> None
```

Clear tool call.

### Function `map_tool_args`

```python
map_tool_args(tool_name: str, args: JsonDict, tool_key: str | None = None) -> ToolCallArgs
```

Map tool args.

### Function `map_tool_end`

```python
map_tool_end(tool_name: str, tool_key: str | None = None) -> ToolCallEnd
```

Map tool end.

### Function `map_tool_result`

```python
map_tool_result(tool_name: str, result: JsonValue, tool_key: str | None = None) -> ToolCallResult
```

Map tool result.

### Function `map_tool_start`

```python
map_tool_start(tool_name: str, args: JsonDict | None = None, tool_key: str | None = None) -> ToolCallStart
```

Map tool start.

## `contextunity.router.modules.providers`

Path: `services/router/src/contextunity/router/modules/providers/__init__.py`

Data providers (sinks) -- storage backends, rate limiters, and external service adapters.

## `contextunity.router.modules.providers._async_iterate`

Path: `services/router/src/contextunity/router/modules/providers/_async_iterate.py`

Shared async-iteration helper for vendor SDK objects at provider boundaries.

### Function `async_iterate`

```python
async_iterate(stream_obj: object) -> AsyncIterator[object]
```

Iterate an async stream from a vendor SDK object.

## `contextunity.router.modules.providers.rate_limiter`

Path: `services/router/src/contextunity/router/modules/providers/rate_limiter.py`

Rate limiter for contextunity.router.

### Class `RateLimitExceeded`

```python
class RateLimitExceeded
```

Raised when a rate limit is exceeded.

### Class `RateLimitRemaining`

```python
class RateLimitRemaining
```

### Class `RateLimiter`

```python
class RateLimiter
```

Redis-based sliding window rate limiter for contextunity.router.

## `contextunity.router.modules.providers.rate_limiter.RateLimiter`

Path: `services/router/src/contextunity/router/modules/providers/rate_limiter.py`

### Function `check_or_raise`

```python
check_or_raise(identifier: str, limit: int, window_seconds: int) -> None
```

Check rate limit and raise RateLimitExceeded if exceeded.

### Function `get_remaining`

```python
get_remaining(identifier: str, limit: int, window_seconds: int) -> RateLimitRemaining
```

Return ``{limit, remaining, reset}`` for HTTP rate-limit response headers.

### Function `is_allowed`

```python
is_allowed(identifier: str, limit: int, window_seconds: int) -> bool
```

Check if the identifier is allowed to make a request.

## `contextunity.router.modules.providers.redis`

Path: `services/router/src/contextunity/router/modules/providers/redis.py`

Redis provider — shared async Redis pool for rate limiting, checkpointing, and revocation.

### Class `RedisProvider`

```python
class RedisProvider
```

Redis provider for AI Gateway shared state.

### Class `RedisRateLimitPipeline`

```python
class RedisRateLimitPipeline
```

Narrow redis-py pipeline surface used by ``RateLimiter``.

## `contextunity.router.modules.providers.redis.RedisProvider`

Path: `services/router/src/contextunity/router/modules/providers/redis.py`

### Function `close`

```python
close()
```

Close the Redis client connection pool.

### Function `connect`

```python
connect()
```

Establish connection to the Redis server.

### Function `delete`

```python
delete(key: str)
```

Delete a key from Redis.

### Function `from_url`

```python
from_url(cls, url: str) -> RedisProvider
```

Construct from a ``redis://`` URL (password and db encoded in the URL).

### Function `get`

```python
get(key: str) -> str | None
```

Fetch a value by key, auto-connecting if needed. Returns ``None`` when unavailable.

### Function `pipeline`

```python
pipeline() -> RedisRateLimitPipeline
```

Return a Redis pipeline for batching commands.

### Function `set`

```python
set(key: str, value: str, ex: int | None = None) -> None
```

Set a value for a key in Redis with optional expiration.

## `contextunity.router.modules.providers.redis.RedisRateLimitPipeline`

Path: `services/router/src/contextunity/router/modules/providers/redis.py`

### Function `execute`

```python
execute() -> list[object]
```

### Function `expire`

```python
expire(name: str, time: int) -> object
```

### Function `zadd`

```python
zadd(name: str, mapping: dict[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': 'zadd', 'name': 'str'}, {'cls': 'ExprName', 'member': 'zadd', 'name': 'float'}], 'implicit': True}]) -> object
```

### Function `zcard`

```python
zcard(name: str) -> object
```

### Function `zremrangebyscore`

```python
zremrangebyscore(name: str, min: float, max: float) -> object
```

## `contextunity.router.modules.providers.storage`

Path: `services/router/src/contextunity/router/modules/providers/storage/__init__.py`

Storage providers.

## `contextunity.router.modules.providers.storage.brain`

Path: `services/router/src/contextunity/router/modules/providers/storage/brain.py`

Brain provider (calls contextunity.brain service via gRPC).

### Class `BrainProvider`

```python
class BrainProvider
```

Provider that delegates to contextunity.brain service using ContextUnit protocol.

## `contextunity.router.modules.providers.storage.brain.BrainProvider`

Path: `services/router/src/contextunity/router/modules/providers/storage/brain.py`

### Function `close`

```python
close()
```

Clean up resources.

### Function `read`

```python
read(query: str, limit: int = 5, filters: JsonDict | None = None) -> list[ContextUnit]
```

Retrieve from brain using contextunit protocol.

### Function `sink`

```python
sink(unit: ContextUnit) -> None
```

Sink delegates to brain upsert via protobuf stub.

### Function `upsert`

```python
upsert(content: str, tenant_id: str = 'default', source_type: str = 'document', metadata: JsonDict | None = None) -> str
```

Upsert content to brain using contextunit protocol.

## `contextunity.router.modules.providers.storage.gcs`

Path: `services/router/src/contextunity/router/modules/providers/storage/gcs.py`

GCS provider (Google Cloud Storage).

### Class `GCSBlob`

```python
class GCSBlob
```

### Class `GCSBucket`

```python
class GCSBucket
```

### Class `GCSClient`

```python
class GCSClient
```

### Class `GCSListBlob`

```python
class GCSListBlob
```

Blob metadata returned by ``Bucket.list_blobs``.

### Class `GCSProvider`

```python
class GCSProvider
```

Google Cloud Storage provider.

### Function `list_gcs_blobs`

```python
list_gcs_blobs(bucket_name: str, prefix: str = '', max_results: int = 50) -> list[GCSBlobEntry]
```

List blobs in a bucket using a lazily imported GCS client.

## `contextunity.router.modules.providers.storage.gcs.GCSBlob`

Path: `services/router/src/contextunity/router/modules/providers/storage/gcs.py`

### Function `download_as_bytes`

```python
download_as_bytes() -> bytes
```

### Function `exists`

```python
exists() -> bool
```

### Function `upload_from_string`

```python
upload_from_string(data: str | bytes, content_type: str | None = None) -> None
```

## `contextunity.router.modules.providers.storage.gcs.GCSBucket`

Path: `services/router/src/contextunity/router/modules/providers/storage/gcs.py`

### Function `blob`

```python
blob(blob_name: str) -> GCSBlob
```

### Function `list_blobs`

```python
list_blobs(prefix: str = '', max_results: int | None = None) -> Iterable[GCSListBlob]
```

## `contextunity.router.modules.providers.storage.gcs.GCSClient`

Path: `services/router/src/contextunity/router/modules/providers/storage/gcs.py`

### Function `bucket`

```python
bucket(bucket_name: str) -> GCSBucket
```

## `contextunity.router.modules.providers.storage.gcs.GCSProvider`

Path: `services/router/src/contextunity/router/modules/providers/storage/gcs.py`

### Function `read`

```python
read(query: str, limit: int = 1, filters: JsonDict | None = None) -> list[ContextUnit]
```

Read a blob from gcs.

### Function `sink`

```python
sink(unit: ContextUnit) -> None
```

Sink delegates to write.

### Function `write`

```python
write(data: ContextUnit) -> None
```

Write a blob to GCS.

## `contextunity.router.modules.providers.storage.postgres`

Path: `services/router/src/contextunity/router/modules/providers/storage/postgres/__init__.py`

PostgreSQL storage -- async connection pool, knowledge graph queries, and conversation persistence.

## `contextunity.router.modules.providers.storage.postgres.kg_queries`

Path: `services/router/src/contextunity/router/modules/providers/storage/postgres/kg_queries.py`

Knowledge graph queries -- ltree-based traversal, path queries, and entity resolution against PostgreSQL.

### Function `fetch_kg_facts`

```python
fetch_kg_facts(conn: DictConnection, tenant_id: str, entrypoints: Iterable[str], allowed_relations: list[str] | None, max_depth: int, max_facts: int) -> list[tuple[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': 'fetch_kg_facts', 'name': 'str'}, {'cls': 'ExprName', 'member': 'fetch_kg_facts', 'name': 'str'}, {'cls': 'ExprName', 'member': 'fetch_kg_facts', 'name': 'str'}], 'implicit': True}]]
```

Fetch kg facts.

## `contextunity.router.modules.providers.storage.postgres.models`

Path: `services/router/src/contextunity/router/modules/providers/storage/postgres/models.py`

Postgres knowledge store models and interfaces.

### Class `GraphEdge`

```python
class GraphEdge
```

Weighted, typed relationship between two ``GraphNode`` IDs.

### Class `GraphNode`

```python
class GraphNode
```

A knowledge-graph node (concept or source chunk) with optional embedding.

### Class `KnowledgeStoreInterface`

```python
class KnowledgeStoreInterface
```

Abstract backend for storing and querying a knowledge graph.

### Class `SearchResult`

```python
class SearchResult
```

A ranked search hit: the matched node with its fused + per-channel scores.

### Class `TaxonomyPath`

```python
class TaxonomyPath
```

A hierarchical taxonomy scope encoded as an ltree-compatible string.

## `contextunity.router.modules.providers.storage.postgres.models.KnowledgeStoreInterface`

Path: `services/router/src/contextunity/router/modules/providers/storage/postgres/models.py`

### Function `hybrid_search`

```python
hybrid_search(query_text: str, query_vec: list[float], candidate_k: int = 50, limit: int = 8, scope: TaxonomyPath | None = None, source_types: list[str] | None = None, graph_depth: int = 2, allowed_relations: list[str] | None = None, fusion: str = 'weighted', rrf_k: int = 60, vector_weight: float = 0.8, text_weight: float = 0.2, tenant_id: str, user_id: str | None = None) -> list[SearchResult]
```

Run hybrid vector + keyword search with optional graph-walk enrichment.

### Function `upsert_graph`

```python
upsert_graph(nodes: list[GraphNode], edges: list[GraphEdge], tenant_id: str, user_id: str | None = None) -> None
```

Store nodes and edges transactionally (upsert semantics).

## `contextunity.router.modules.providers.storage.postgres.provider`

Path: `services/router/src/contextunity/router/modules/providers/storage/postgres/provider.py`

Postgres provider (storage + retrieval).

### Class `PostgresProvider`

```python
class PostgresProvider
```

ContextUnit facade over ``PostgresKnowledgeStore`` for hybrid search and ingestion.

## `contextunity.router.modules.providers.storage.postgres.provider.PostgresProvider`

Path: `services/router/src/contextunity/router/modules/providers/storage/postgres/provider.py`

### Function `read`

```python
read(query: str, limit: int = 5, filters: JsonDict | None = None) -> list[ContextUnit]
```

Read.

### Function `sink`

```python
sink(unit: ContextUnit) -> None
```

Sink.

### Function `write`

```python
write(data: ContextUnit) -> None
```

Upsert a ``RetrievedDoc`` (from ``payload.content``) as a graph node.

## `contextunity.router.modules.providers.storage.postgres.schema`

Path: `services/router/src/contextunity/router/modules/providers/storage/postgres/schema.py`

Postgres schema DDL for knowledge store (pgvector + ltree).

### Function `build_schema_sql`

```python
build_schema_sql(vector_dim: int) -> Sequence[str]
```

Build schema sql.

## `contextunity.router.modules.providers.storage.postgres.store`

Path: `services/router/src/contextunity/router/modules/providers/storage/postgres/store.py`

Postgres knowledge store implementation (pgvector + ltree).

### Class `PostgresKnowledgeStore`

```python
class PostgresKnowledgeStore
```

pgvector + ltree knowledge store backed by an async connection pool.

## `contextunity.router.modules.providers.storage.postgres.store.PostgresKnowledgeStore`

Path: `services/router/src/contextunity/router/modules/providers/storage/postgres/store.py`

### Function `hybrid_search`

```python
hybrid_search(query_text: str, query_vec: list[float], candidate_k: int = 50, limit: int = 8, scope: TaxonomyPath | None = None, source_types: list[str] | None = None, graph_depth: int = 2, allowed_relations: list[str] | None = None, fusion: str = 'weighted', rrf_k: int = 60, vector_weight: float = 0.8, text_weight: float = 0.2, tenant_id: str, user_id: str | None = None) -> list[SearchResult]
```

Run vector + full-text search, fuse scores, and return ranked nodes.

### Function `upsert_graph`

```python
upsert_graph(nodes: list[GraphNode], edges: list[GraphEdge], tenant_id: str, user_id: str | None = None) -> None
```

Insert or update langgraph graph definitions.

## `contextunity.router.modules.providers.storage.vertex`

Path: `services/router/src/contextunity/router/modules/providers/storage/vertex.py`

Vertex provider (storage).

### Class `VertexProvider`

```python
class VertexProvider
```

Vertex AI Search retrieval provider — queries Discovery Engine datastores.

## `contextunity.router.modules.providers.storage.vertex.VertexProvider`

Path: `services/router/src/contextunity/router/modules/providers/storage/vertex.py`

### Function `read`

```python
read(query: str, limit: int = 5, filters: JsonDict | None = None) -> list[ContextUnit]
```

Read.

### Function `sink`

```python
sink(unit: ContextUnit) -> None
```

Sink.

### Function `write`

```python
write(data: ContextUnit) -> None
```

Not yet implemented — reserved for future ingestion sink.

## `contextunity.router.modules.providers.storage.vertex_grounding`

Path: `services/router/src/contextunity/router/modules/providers/storage/vertex_grounding.py`

Vertex Grounding provider (native LLM grounding).

### Class `VertexGroundingCitation`

```python
class VertexGroundingCitation
```

Citation record extracted from Vertex grounding metadata.

### Function `generate_with_grounding`

```python
generate_with_grounding(query: str, messages: Sequence[object] | None = None, system_prompt: str | None = None, graph_facts: list[str] | None = None, style_prompt: str | None = None, filter: str | None = None) -> tuple[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': 'generate_with_grounding', 'name': 'str'}, {'cls': 'ExprSubscript', 'left': {'cls': 'ExprName', 'member': 'generate_with_grounding', 'name': 'list'}, 'slice': {'cls': 'ExprName', 'member': 'generate_with_grounding', 'name': 'VertexGroundingCitation'}}], 'implicit': True}]
```

Generate response using Vertex AI Gemini with native grounding.

## `contextunity.router.modules.providers.storage.vertex_search`

Path: `services/router/src/contextunity/router/modules/providers/storage/vertex_search.py`

Vertex AI Search — low-level async Discovery Engine client.

### Class `DiscoveryEngineSearchClient`

```python
class DiscoveryEngineSearchClient
```

### Function `search_vertex_ai_async`

```python
search_vertex_ai_async(query: str, max_results: int, source_type_filter: str | None = None, project_id: str, location: str = 'global', data_store_id: str) -> list[RetrievedDoc]
```

Execute a Discovery Engine search and return parsed results.

## `contextunity.router.modules.providers.storage.vertex_search.DiscoveryEngineSearchClient`

Path: `services/router/src/contextunity/router/modules/providers/storage/vertex_search.py`

### Function `search`

```python
search(request: object) -> AsyncIterable[object]
```

## `contextunity.router.modules.retrieval`

Path: `services/router/src/contextunity/router/modules/retrieval/__init__.py`

Retrieval module (orchestration and multi-source knowledge retrieval).

## `contextunity.router.modules.retrieval.orchestrator`

Path: `services/router/src/contextunity/router/modules/retrieval/orchestrator.py`

RetrievalOrchestrator: coordinate search across registered providers.

### Class `RetrievalOrchestrator`

```python
class RetrievalOrchestrator
```

Fan-out retrieval across IRead providers and merge results.

### Class `RetrievalResult`

```python
class RetrievalResult
```

Immutable result of a fan-out retrieval across multiple IRead providers.

## `contextunity.router.modules.retrieval.orchestrator.RetrievalOrchestrator`

Path: `services/router/src/contextunity/router/modules/retrieval/orchestrator.py`

### Function `search`

```python
search(query: QueryLike, limit: int = 5, filters: JsonDict | None = None, providers: list[str] | None = None) -> RetrievalResult
```

Search.

## `contextunity.router.modules.retrieval.pipeline`

Path: `services/router/src/contextunity/router/modules/retrieval/pipeline.py`

Generic retrieval pipeline (non-RAG).

### Class `BaseRetrievalPipeline`

```python
class BaseRetrievalPipeline
```

A generic provider-based retrieval pipeline.

### Class `PipelineResult`

```python
class PipelineResult
```

Immutable result of a provider-based retrieval pipeline execution.

## `contextunity.router.modules.retrieval.pipeline.BaseRetrievalPipeline`

Path: `services/router/src/contextunity/router/modules/retrieval/pipeline.py`

### Function `execute`

```python
execute(query: QueryLike, limit: int = 5, filters: JsonDict | None = None, providers: list[str] | None = None) -> PipelineResult
```

Execute the operation task.

## `contextunity.router.modules.retrieval.rag`

Path: `services/router/src/contextunity/router/modules/retrieval/rag/__init__.py`

RAG retrieval module (orchestration + ranking + formatting).

## `contextunity.router.modules.retrieval.rag._ranking_vendor`

Path: `services/router/src/contextunity/router/modules/retrieval/rag/_ranking_vendor.py`

Typed boundaries for Vertex AI Ranking API.

### Class `RankRequest`

```python
class RankRequest
```

### Class `RankResponse`

```python
class RankResponse
```

### Class `RankServiceAsyncClient`

```python
class RankServiceAsyncClient
```

### Class `RankedRecord`

```python
class RankedRecord
```

### Class `RankingRecord`

```python
class RankingRecord
```

### Function `load_rank_client`

```python
load_rank_client() -> RankServiceAsyncClient
```

Load and construct a Ranking API client.

### Function `load_rank_request_factory`

```python
load_rank_request_factory() -> type[RankRequest]
```

Return the ``RankRequest`` message constructor.

### Function `load_ranking_record_factory`

```python
load_ranking_record_factory() -> type[RankingRecord]
```

Return the ``RankingRecord`` message constructor.

## `contextunity.router.modules.retrieval.rag._ranking_vendor.RankServiceAsyncClient`

Path: `services/router/src/contextunity/router/modules/retrieval/rag/_ranking_vendor.py`

### Function `rank`

```python
rank(request: object) -> RankResponse
```

### Function `ranking_config_path`

```python
ranking_config_path(project: str, location: str, ranking_config: str) -> str
```

## `contextunity.router.modules.retrieval.rag.background_tasks`

Path: `services/router/src/contextunity/router/modules/retrieval/rag/background_tasks.py`

Strong references for fire-and-forget asyncio tasks in RAG retrieval.

### Function `spawn_background_task`

```python
spawn_background_task(coro: Coroutine[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': 'spawn_background_task', 'name': 'object'}, {'cls': 'ExprName', 'member': 'spawn_background_task', 'name': 'object'}, {'cls': 'ExprName', 'member': 'spawn_background_task', 'name': '_T'}], 'implicit': True}]) -> [_T]
```

Schedule *coro* and retain a strong reference until it completes.

## `contextunity.router.modules.retrieval.rag.citations`

Path: `services/router/src/contextunity/router/modules/retrieval/rag/citations.py`

Citation extraction and deduplication for the RAG capability.

### Function `build_citations`

```python
build_citations(documents: list[RetrievedDoc], citations_books: int | None = None, citations_videos: int | None = None, citations_qa: int | None = None, citations_web: int | None = None, builders: dict[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': 'build_citations', 'name': 'str'}, {'cls': 'ExprName', 'member': 'build_citations', 'name': 'CitationBuilder'}], 'implicit': True}] | None = None) -> list[Citation]
```

Build citations from RetrievedDoc list.

## `contextunity.router.modules.retrieval.rag.formatting`

Path: `services/router/src/contextunity/router/modules/retrieval/rag/formatting/__init__.py`

Citation formatting -- renders RAG source references into markdown, numbered lists, or inline annotations.

## `contextunity.router.modules.retrieval.rag.formatting.citations`

Path: `services/router/src/contextunity/router/modules/retrieval/rag/formatting/citations.py`

Citation formatter for UI schemas.

### Function `format_citations_to_ui`

```python
format_citations_to_ui(raw_citations: list[Citation], allowed_types: Iterable[str] | None = None) -> list[UICitation]
```

Convert brain Citation models to canonical UI citation schema (camelCase).

## `contextunity.router.modules.retrieval.rag.mmr`

Path: `services/router/src/contextunity/router/modules/retrieval/rag/mmr.py`

Lightweight MMR selection to reduce near-duplicates.

### Function `mmr_select`

```python
mmr_select(query: str, candidates: list[RetrievedDoc], k: int, lambda_mult: float) -> list[RetrievedDoc]
```

Greedily select up to *k* documents by Maximal Marginal Relevance using Jaccard token overlap.

## `contextunity.router.modules.retrieval.rag.models`

Path: `services/router/src/contextunity/router/modules/retrieval/rag/models.py`

RAG-specific runtime models.

### Class `BaseEntity`

```python
class BaseEntity
```

Pydantic base for RAG data models: allows field aliases and ignores unknown keys.

### Class `Citation`

```python
class Citation
```

UI-facing citation emitted by the RAG capability.

### Class `RetrievedDoc`

```python
class RetrievedDoc
```

Normalized document returned by RAG retrievers/providers/connectors.

## `contextunity.router.modules.retrieval.rag.parity`

Path: `services/router/src/contextunity/router/modules/retrieval/rag/parity.py`

Dual-read parity harness for RAG retrieval providers.

### Class `DualReadHarness`

```python
class DualReadHarness
```

Runs a shadow retrieval in parallel and logs parity metrics.

### Class `ParityConfig`

```python
class ParityConfig
```

Settings controlling the dual-read shadow harness (sample rate, timeout, backend).

### Class `ParityMetrics`

```python
class ParityMetrics
```

Overlap and latency comparison between primary and shadow retrieval runs.

## `contextunity.router.modules.retrieval.rag.parity.DualReadHarness`

Path: `services/router/src/contextunity/router/modules/retrieval/rag/parity.py`

### Function `compare`

```python
compare(query: str, primary_docs: list[RetrievedDoc], primary_ms: float, limit: int) -> None
```

Run shadow retrieval, compute overlap metrics, and log results.

### Function `should_run`

```python
should_run() -> bool
```

Return ``True`` if dual-read is enabled and this request is sampled.

## `contextunity.router.modules.retrieval.rag.pipeline`

Path: `services/router/src/contextunity/router/modules/retrieval/rag/pipeline.py`

Retrieval pipeline (pure orchestration).

### Class `RetrievalPipeline`

```python
class RetrievalPipeline
```

Orchestrates retrieval from multiple sources and builds citations.

### Class `RetrievalResult`

```python
class RetrievalResult
```

Return value for `RetrievalPipeline.execute`.

## `contextunity.router.modules.retrieval.rag.pipeline.RetrievalPipeline`

Path: `services/router/src/contextunity/router/modules/retrieval/rag/pipeline.py`

### Function `execute`

```python
execute(state: GraphState) -> RetrievalResult
```

Execute retrieval pipeline and return results.

## `contextunity.router.modules.retrieval.rag.pipeline_helpers`

Path: `services/router/src/contextunity/router/modules/retrieval/rag/pipeline_helpers.py`

Pipeline helper functions for post-processing and utilities.

### Class `ContentEnvelope`

```python
class ContentEnvelope
```

### Function `coerce_doc_from_envelope`

```python
coerce_doc_from_envelope(env: object) -> RetrievedDoc | None
```

Convert ContextUnit envelope into RetrievedDoc when possible.

### Function `deduplicate_docs`

```python
deduplicate_docs(docs: list[RetrievedDoc]) -> list[RetrievedDoc]
```

Deduplicate retrieved documents by content hash.

### Function `get_graph_facts`

```python
get_graph_facts(state: GraphState) -> list[str]
```

Get graph facts from taxonomy concepts in state.

### Function `get_type_limits`

```python
get_type_limits(cfg: RagRetrievalSettings) -> dict[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': 'get_type_limits', 'name': 'str'}, {'cls': 'ExprName', 'member': 'get_type_limits', 'name': 'int'}], 'implicit': True}]
```

Resolve per-type limits for RAG retrieval.

### Function `normalize_queries`

```python
normalize_queries(state: GraphState, user_query: str) -> list[str]
```

Normalize and limit retrieval queries.

### Function `select_top_per_type`

```python
select_top_per_type(ranked: list[RetrievedDoc], cfg: RagRetrievalSettings) -> list[RetrievedDoc]
```

Select top documents per source type based on config limits.

## `contextunity.router.modules.retrieval.rag.pipeline_retrieval`

Path: `services/router/src/contextunity/router/modules/retrieval/rag/pipeline_retrieval.py`

Pipeline retrieval methods - providers, connectors, web.

### Class `RetrievalMixin`

```python
class RetrievalMixin
```

Mixin providing retrieval methods for RetrievalPipeline.

## `contextunity.router.modules.retrieval.rag.ranking`

Path: `services/router/src/contextunity/router/modules/retrieval/rag/ranking.py`

Vertex AI Ranking API integration.

### Function `rerank_documents`

```python
rerank_documents(query: str, documents: list[RetrievedDoc], top_n: int | None = None, source_type: str | None = None) -> list[RetrievedDoc]
```

Rerank documents using Vertex AI Ranking API (async).

## `contextunity.router.modules.retrieval.rag.rerankers`

Path: `services/router/src/contextunity/router/modules/retrieval/rag/rerankers/__init__.py`

Reranker factory -- selects and instantiates the configured reranker backend (Vertex, none).

### Function `get_reranker`

```python
get_reranker(cfg: RagRetrievalSettings, provider: str) -> BaseReranker
```

Instantiate the reranker backend selected by *cfg*; fall back to ``NoopReranker`` when disabled or unknown.

## `contextunity.router.modules.retrieval.rag.rerankers.base`

Path: `services/router/src/contextunity/router/modules/retrieval/rag/rerankers/base.py`

Reranker abstraction -- base class defining the reranking contract for RAG result re-scoring.

### Class `BaseReranker`

```python
class BaseReranker
```

Abstract contract for reranking a list of ``RetrievedDoc`` by relevance.

## `contextunity.router.modules.retrieval.rag.rerankers.base.BaseReranker`

Path: `services/router/src/contextunity/router/modules/retrieval/rag/rerankers/base.py`

### Function `rerank`

```python
rerank(query: str, documents: list[RetrievedDoc], top_n: int | None = None, source_type: str | None = None) -> list[RetrievedDoc]
```

Return documents sorted by relevance.

## `contextunity.router.modules.retrieval.rag.rerankers.none`

Path: `services/router/src/contextunity/router/modules/retrieval/rag/rerankers/none.py`

No-op reranker -- pass-through that preserves original retrieval order (default fallback).

### Class `NoopReranker`

```python
class NoopReranker
```

Pass-through reranker — returns documents as-is (used when reranking is disabled).

## `contextunity.router.modules.retrieval.rag.rerankers.none.NoopReranker`

Path: `services/router/src/contextunity/router/modules/retrieval/rag/rerankers/none.py`

### Function `rerank`

```python
rerank(query: str, documents: list[RetrievedDoc], top_n: int | None = None, source_type: str | None = None) -> list[RetrievedDoc]
```

Return *documents* truncated to *top_n* without reordering.

## `contextunity.router.modules.retrieval.rag.rerankers.vertex`

Path: `services/router/src/contextunity/router/modules/retrieval/rag/rerankers/vertex.py`

Vertex AI Ranking API reranker -- re-scores RAG results using Google Cloud semantic ranking.

### Class `VertexReranker`

```python
class VertexReranker
```

Reranker backed by Vertex AI Discovery Engine ranking API.

## `contextunity.router.modules.retrieval.rag.rerankers.vertex.VertexReranker`

Path: `services/router/src/contextunity/router/modules/retrieval/rag/rerankers/vertex.py`

### Function `rerank`

```python
rerank(query: str, documents: list[RetrievedDoc], top_n: int | None = None, source_type: str | None = None) -> list[RetrievedDoc]
```

Send *documents* to the Vertex Ranking API and return them re-scored by semantic relevance to *query*.

## `contextunity.router.modules.retrieval.rag.runtime`

Path: `services/router/src/contextunity/router/modules/retrieval/rag/runtime.py`

Per-request runtime settings for RAG (contextvars).

### Function `get_runtime_settings`

```python
get_runtime_settings() -> RuntimeRagSettings
```

Return the current task-local RAG settings, defaulting to an empty dict.

### Function `use_runtime_settings`

```python
use_runtime_settings(settings: RuntimeRagSettings | None) -> Generator[None]
```

Set *settings* as the active RAG runtime config for the current context; reset on exit.

## `contextunity.router.modules.retrieval.rag.settings`

Path: `services/router/src/contextunity/router/modules/retrieval/rag/settings.py`

RAG / retrieval configuration (capability-specific).

### Class `RagRetrievalSettings`

```python
class RagRetrievalSettings
```

RAG retrieval and citation settings (UI-facing knobs).

### Function `get_effective_data_store_id`

```python
get_effective_data_store_id(runtime: RuntimeRagSettings | None = None) -> str
```

Resolve datastore id using runtime override when provided.

### Function `get_rag_retrieval_settings`

```python
get_rag_retrieval_settings(runtime: RuntimeRagSettings | None = None) -> RagRetrievalSettings
```

Load RagRetrievalSettings from env + apply runtime overrides.

### Function `resolve_data_store_id`

```python
resolve_data_store_id(rag_db_name: str | None = None) -> str
```

Resolve RAG datastore selection to an actual Vertex datastore id.

## `contextunity.router.modules.retrieval.rag.settings.RagRetrievalSettings`

Path: `services/router/src/contextunity/router/modules/retrieval/rag/settings.py`

### Function `apply_runtime_overrides`

```python
apply_runtime_overrides(runtime: RuntimeRagSettings) -> 'RagRetrievalSettings'
```

Return a copy with runtime overrides applied, respecting env locks.

## `contextunity.router.modules.retrieval.rag.types`

Path: `services/router/src/contextunity/router/modules/retrieval/rag/types.py`

RAG-specific types and schemas (citations, retrieval metadata).

### Class `RawCitation`

```python
class RawCitation
```

Raw citation dict produced by the brain (snake_case keys).

### Class `RetrievedDoc`

```python
class RetrievedDoc
```

Normalized document dict emitted by retrievers (snake_case keys).

### Class `RuntimeRagSettings`

```python
class RuntimeRagSettings
```

Per-user persisted runtime settings for RAG (host-owned).

### Class `UICitationBase`

```python
class UICitationBase
```

Base UI citation envelope (camelCase keys matching frontend contract).

### Class `UICitationBook`

```python
class UICitationBook
```

Book-source citation with chapter, page range, and optional quote.

### Class `UICitationQA`

```python
class UICitationQA
```

Q&A-source citation with original question and answer text.

### Class `UICitationUnknown`

```python
class UICitationUnknown
```

Fallback citation for sources that don't match a known type.

### Class `UICitationVideo`

```python
class UICitationVideo
```

Video-source citation with timestamp, video ID, and optional quote.

### Class `UICitationWeb`

```python
class UICitationWeb
```

Web-source citation with URL and summary.

## `contextunity.router.modules.retrieval.rag.vertex_parser`

Path: `services/router/src/contextunity/router/modules/retrieval/rag/vertex_parser.py`

Vertex AI Search result parser — RAG domain logic.

### Class `SearchDocumentEnvelope`

```python
class SearchDocumentEnvelope
```

### Class `SearchResultEnvelope`

```python
class SearchResultEnvelope
```

### Function `parse_search_result`

```python
parse_search_result(result: object) -> RetrievedDoc | None
```

Parse Discovery Engine search result to RetrievedDoc.

## `contextunity.router.modules.tools`

Path: `services/router/src/contextunity/router/modules/tools/__init__.py`

Tool discovery and registration for dispatcher agent.

### Function `deregister_tool`

```python
deregister_tool(name: str, project_id: str = '') -> bool
```

Remove a tool from the registry by name.

### Function `discover_all_tools`

```python
discover_all_tools() -> list[BaseTool]
```

Discover all available tools from various sources.

### Function `discover_tools_for_project`

```python
discover_tools_for_project(project_id: str) -> list[BaseTool]
```

Discover shared tools plus tools registered for one project.

### Function `get_tool`

```python
get_tool(name: str) -> SecureTool | None
```

Get a tool by name from the global registry.

### Function `get_tool_for_project`

```python
get_tool_for_project(project_id: str, name: str) -> SecureTool | None
```

Get a tool by (project_id, name).

### Function `list_project_tools`

```python
list_project_tools(project_id: str) -> list[str]
```

List tool names registered for *project_id* via ``register_tool(project_id=...)``.

### Function `list_tools`

```python
list_tools() -> list[str]
```

List all registered tool names.

### Function `register_tool`

```python
register_tool(tool_instance: BaseTool, permission: str = '', scope: str = 'read', tenant: str = '', allowed_tenants: tuple[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': 'register_tool', 'name': 'str'}, '...'], 'implicit': True}] = {'cls': 'ExprTuple', 'elements': [], 'implicit': False}, project_id: str = '') -> None
```

Register a tool instance in the global or per-project registry.

## `contextunity.router.modules.tools.auth_context`

Path: `services/router/src/contextunity/router/modules/tools/auth_context.py`

Resolve the active ContextToken for Router tool execution.

### Function `resolve_tool_context_token`

```python
resolve_tool_context_token() -> ContextToken
```

Return the verified caller token for Brain-backed tools.

## `contextunity.router.modules.tools.brain_admin_tools`

Path: `services/router/src/contextunity/router/modules/tools/brain_admin_tools.py`

Router admin platform tools — Brain Admin RPC observability (admin:read gated).

### Function `get_analytics_summary`

```python
get_analytics_summary(tenant_id: str | None = None, hours: int | None = 24) -> JsonDict
```

Rich analytics summary via Brain AdminGetAnalyticsSummary (admin:read required).

### Function `list_platform_tenants`

```python
list_platform_tenants() -> list[JsonDict]
```

List tenants visible to the admin token via Brain ListTenants (admin:read required).

### Function `query_traces`

```python
query_traces(tenant_id: str | None = None, agent_id: str | None = None, hours: int | None = 24, limit: int = 50, offset: int = 0) -> ContextUnitPayload
```

Search agent traces via Brain AdminSearchTraces (admin:read required).

## `contextunity.router.modules.tools.brain_memory_tools`

Path: `services/router/src/contextunity/router/modules/tools/brain_memory_tools.py`

Brain Memory Tools for Dispatcher Agent.

### Function `learn_user_fact`

```python
learn_user_fact(user_id: str, key: str, value: str, tenant_id: str = 'default', confidence: float = 1.0) -> MemoryRecallResult
```

Store a persistent fact about the user.

### Function `recall_episodes`

```python
recall_episodes(user_id: str, tenant_id: str = 'default', limit: int = 5) -> MemoryStoreResult
```

Recall recent conversation episodes from long-term memory.

### Function `recall_user_facts`

```python
recall_user_facts(user_id: str, tenant_id: str = 'default') -> MemoryRecallResult
```

Recall all known facts about a user.

### Function `remember_episode`

```python
remember_episode(content: str, user_id: str, session_id: str, tenant_id: str = 'default', metadata: JsonDict | None = None) -> MemoryStoreResult
```

Store a conversation episode in long-term memory.

## `contextunity.router.modules.tools.brain_trace_tools`

Path: `services/router/src/contextunity/router/modules/tools/brain_trace_tools.py`

Brain Trace Tools for Router graphs.

### Function `log_execution_trace`

```python
log_execution_trace(tenant_id: str, agent_id: str, session_id: str, user_id: str | None, graph_name: str, tool_calls: list[ToolCallSummary], token_usage: TotalTokenUsage, timing_ms: int, steps: list[JsonDict] | None = None, platform: str = '', model_key: str = '', iterations: int = 0, message_count: int = 0, user_query: str = '', final_answer: str = '', metadata: JsonDict | None = None, provenance: list[str] | None = None, security_flags: JsonDict | None = None, record_episode: bool = True) -> TraceResult
```

Log a full execution trace to contextunity.brain for observability.

### Function `record_execution_episode`

```python
record_execution_episode(tenant_id: str, user_id: str | None, session_id: str, agent_id: str, user_query: str, final_answer: str, trace_id: str = '', tool_calls: list[ToolCallSummary] | None = None, token_usage: TotalTokenUsage | None = None, timing_ms: int = 0, platform: str = '') -> EpisodeResult
```

Record an execution episode in Brain's episodic memory.

## `contextunity.router.modules.tools.cognee`

Path: `services/router/src/contextunity/router/modules/tools/cognee.py`

Cognee graph building tool for local knowledge graph extraction.

### Class `CogneeGraphBuilder`

```python
class CogneeGraphBuilder
```

Local graph builder using cognee (no LLM calls required).

### Class `CogneeGraphTool`

```python
class CogneeGraphTool
```

Tool wrapper for cognee graph building.

## `contextunity.router.modules.tools.cognee.CogneeGraphBuilder`

Path: `services/router/src/contextunity/router/modules/tools/cognee.py`

### Function `build_graph`

```python
build_graph(content: str) -> tuple[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprSubscript', 'left': {'cls': 'ExprName', 'member': 'build_graph', 'name': 'list'}, 'slice': {'cls': 'ExprName', 'member': 'build_graph', 'name': 'JsonDict'}}, {'cls': 'ExprSubscript', 'left': {'cls': 'ExprName', 'member': 'build_graph', 'name': 'list'}, 'slice': {'cls': 'ExprName', 'member': 'build_graph', 'name': 'JsonDict'}}], 'implicit': True}]
```

Build knowledge graph from text content using cognee.

### Function `is_available`

```python
is_available() -> bool
```

Check if cognee is available.

## `contextunity.router.modules.tools.cognee.CogneeGraphTool`

Path: `services/router/src/contextunity/router/modules/tools/cognee.py`

### Function `run`

```python
run(content: str) -> CogneeResult
```

Run cognee graph extraction on content.

## `contextunity.router.modules.tools.connectors`

Path: `services/router/src/contextunity/router/modules/tools/connectors.py`

Connector tool wrappers.

### Class `ConnectorTool`

```python
class ConnectorTool
```

Minimal connector-as-tool wrapper.

## `contextunity.router.modules.tools.connectors.ConnectorTool`

Path: `services/router/src/contextunity/router/modules/tools/connectors.py`

### Function `run`

```python
run() -> list[ContextUnit]
```

Run the core execution loop.

## `contextunity.router.modules.tools.gcs_tools`

Path: `services/router/src/contextunity/router/modules/tools/gcs_tools.py`

GCS storage tools for Dispatcher Agent.

### Function `gcs_download`

```python
gcs_download(path: str, bucket: str = '') -> GCSResult
```

Download content from Google Cloud Storage.

### Function `gcs_list`

```python
gcs_list(prefix: str = '', bucket: str = '', max_results: int = 50) -> GCSResult
```

List blobs in a Google Cloud Storage bucket.

### Function `gcs_upload`

```python
gcs_upload(content: str, path: str, bucket: str = '', content_type: str = 'text/plain') -> GCSResult
```

Upload content to Google Cloud Storage.

## `contextunity.router.modules.tools.redis_memory`

Path: `services/router/src/contextunity/router/modules/tools/redis_memory.py`

Redis Memory Tool for Dispatcher Agent.

### Function `cache_query_result`

```python
cache_query_result(query: str, result: str, tenant_id: str | None = None, ttl_seconds: int = 1800) -> RedisMemoryResult
```

Cache a query result for faster future retrieval.

### Function `clear_memory`

```python
clear_memory(key: str | None = None, session_id: str | None = None, tenant_id: str | None = None) -> RedisMemoryResult
```

Clear memory entries from Redis.

### Function `get_cached_query`

```python
get_cached_query(query: str, tenant_id: str | None = None) -> RedisMemoryResult
```

Retrieve a cached query result.

### Function `get_redis_provider`

```python
get_redis_provider() -> RedisProvider
```

Get or create Redis provider singleton.

### Function `get_session_data`

```python
get_session_data(session_id: str, tenant_id: str | None = None) -> RedisMemoryResult
```

Retrieve all session data from Redis.

### Function `retrieve_memory`

```python
retrieve_memory(key: str, session_id: str, tenant_id: str | None = None) -> RedisMemoryResult
```

Retrieve a value from Redis memory.

### Function `store_memory`

```python
store_memory(key: str, value: str, session_id: str, tenant_id: str | None = None, ttl_seconds: int = 3600) -> RedisMemoryResult
```

Store a value in Redis memory with session and tenant isolation.

## `contextunity.router.modules.tools.schemas`

Path: `services/router/src/contextunity/router/modules/tools/schemas.py`

Centralized type definitions and models for contextunity.router.tools.

### Class `BaseToolResult`

```python
class BaseToolResult
```

The fundamental contract for all tool returns.

### Class `CogneeResult`

```python
class CogneeResult
```

Result of cognee graph extraction.

### Class `EpisodeResult`

```python
class EpisodeResult
```

Result of recording an episodic memory.

### Class `GCSBlobEntry`

```python
class GCSBlobEntry
```

Serialised blob metadata for GCS list operations.

### Class `GCSResult`

```python
class GCSResult
```

Result of GCS storage operations (upload/download/list).

### Class `MemoryRecallResult`

```python
class MemoryRecallResult
```

Result of fetching semantic/episodic memory.

### Class `MemoryRecord`

```python
class MemoryRecord
```

A single memory record returned from semantic/episodic recall.

### Class `MemoryStoreResult`

```python
class MemoryStoreResult
```

Result of storing short/long term context or knowledge.

### Class `PrivacyResult`

```python
class PrivacyResult
```

Result of privacy operations (anonymize, check_pii).

### Class `RedisMemoryResult`

```python
class RedisMemoryResult
```

Result of Redis memory operations.

### Class `SQLResult`

```python
class SQLResult
```

Result of SQL validation and execution.

### Class `SecurityResult`

```python
class SecurityResult
```

Result of security operations (shield scan, policy check, compliance).

### Class `SubAgentResult`

```python
class SubAgentResult
```

Result of sub-agent spawning.

### Class `ToolCallSummary`

```python
class ToolCallSummary
```

Summary of a single tool invocation.

### Class `TotalTokenUsage`

```python
class TotalTokenUsage
```

Total token usage for a graph run.

### Class `TraceResult`

```python
class TraceResult
```

Result of logging a full execution trace.

### Class `TraceStep`

```python
class TraceStep
```

A detailed step in the execution graph (rendered in contextunity.view).

### Class `TraceTokens`

```python
class TraceTokens
```

Token usage for a single evaluation step.

## `contextunity.router.modules.tools.secure`

Path: `services/router/src/contextunity/router/modules/tools/secure.py`

SecureTool — BaseTool subclass with mandatory permission enforcement.

### Class `SecureTool`

```python
class SecureTool
```

BaseTool with mandatory permission enforcement.

## `contextunity.router.modules.tools.secure.SecureTool`

Path: `services/router/src/contextunity/router/modules/tools/secure.py`

### Function `mark_infra`

```python
mark_infra(cls, tool: BaseTool) -> SecureTool
```

Mark a tool as infrastructure — exempt from permission checks.

### Function `wrap`

```python
wrap(cls, tool: BaseTool, permission: str = '', scope: str = 'read', tenant: str = '', allowed_tenants: tuple[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': 'wrap', 'name': 'str'}, '...'], 'implicit': True}] = {'cls': 'ExprTuple', 'elements': [], 'implicit': False}) -> SecureTool
```

Wrap a raw BaseTool in SecureTool with permission enforcement.

## `contextunity.router.modules.tools.security_tools`

Path: `services/router/src/contextunity/router/modules/tools/security_tools.py`

contextunity.shield security tools for Dispatcher Agent.

### Function `audit_event`

```python
audit_event(event_type: str, description: str, tenant_id: str = 'default', actor: str = '', metadata: dict[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': 'audit_event', 'name': 'str'}, {'cls': 'ExprName', 'member': 'audit_event', 'name': 'str'}], 'implicit': True}] | None = None) -> str
```

Log a security audit event to the contextunity.shield audit trail.

### Function `check_compliance`

```python
check_compliance(standards: list[str] | None = None) -> SecurityResult
```

Run a compliance audit on the current security posture.

### Function `check_policy`

```python
check_policy(action: str, resource: str, tenant_id: str = 'default', permissions: list[str] | None = None, token_id: str | None = None) -> SecurityResult
```

Check if an action is allowed by the contextunity.shield policy engine.

### Function `shield_scan`

```python
shield_scan(text: str, context: str = '', validators: list[str] | None = None) -> SecurityResult
```

Scan text for prompt injection, jailbreak attempts, and PII leaks.

## `contextunity.router.modules.tools.sql`

Path: `services/router/src/contextunity/router/modules/tools/sql.py`

Agnostic SQL tools for LangGraph-based agents.

### Class `SQLToolConfig`

```python
class SQLToolConfig
```

Configuration for SQL tools.

### Function `create_sql_tools`

```python
create_sql_tools(config: SQLToolConfig) -> list[BaseTool]
```

Create LangChain-compatible SQL tools bound to a specific config.

### Function `execute_sql`

```python
execute_sql(sql: str, config: SQLToolConfig) -> SQLResult
```

Execute validated SQL via the project-provided ``db_executor``.

### Function `validate_sql`

```python
validate_sql(sql: str, config: SQLToolConfig | None = None) -> SQLResult
```

Validate and sanitize SQL.  Return ``{"valid": True, "sql": cleaned}``

## `contextunity.router.modules.tools.subagent_tools`

Path: `services/router/src/contextunity/router/modules/tools/subagent_tools.py`

Sub-agent spawning tools for Dispatcher Agent.

### Function `spawn_subagent`

```python
spawn_subagent(task: JsonDict, agent_type: str = 'task_executor', strategy: str = 'sequential', tenant_id: str | None = None, session_id: str | None = None) -> SubAgentResult
```

Spawn a sub-agent to handle a specific task.

## `contextunity.router.modules.transformers`

Path: `services/router/src/contextunity/router/modules/transformers/__init__.py`

Framework adapters (Transformers) for ingestion stages.

## `contextunity.router.modules.transformers._ingestion_helpers`

Path: `services/router/src/contextunity/router/modules/transformers/_ingestion_helpers.py`

Shared helpers for RAG ingestion transformers resolving config from ContextUnit payloads.

### Function `payload_metadata`

```python
payload_metadata(unit_payload: ContextUnitPayload | None) -> tuple[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': 'payload_metadata', 'name': 'ContextUnitPayload'}, {'cls': 'ExprName', 'member': 'payload_metadata', 'name': 'JsonDict'}], 'implicit': True}]
```

Return typed payload and L2 metadata dict from a ContextUnit wire payload.

### Function `resolve_rag_ingestion_config`

```python
resolve_rag_ingestion_config(payload: ContextUnitPayload, metadata: JsonDict, configured: RagIngestionConfig | None, default_loader: Callable[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprList', 'elements': []}, {'cls': 'ExprName', 'member': 'resolve_rag_ingestion_config', 'name': 'RagIngestionConfig'}], 'implicit': True}]) -> RagIngestionConfig
```

Resolve ``RagIngestionConfig`` from payload content, metadata, or fallbacks.

## `contextunity.router.modules.transformers.base`

Path: `services/router/src/contextunity/router/modules/transformers/base.py`

Transformer base utilities -- shared helpers and abstract contracts for data transformation steps.

### Class `Transformer`

```python
class Transformer
```

Convenience base for JSON-configured Router transformers.

## `contextunity.router.modules.transformers.base.Transformer`

Path: `services/router/src/contextunity/router/modules/transformers/base.py`

### Function `transform`

```python
transform(unit: ContextUnit) -> ContextUnit
```

Apply this transformer’s logic to *unit* and return the mutated result.

### Function `with_provenance`

```python
with_provenance(unit: ContextUnit, step: str) -> ContextUnit
```

Append *step* to *unit.provenance* and return the unit for chaining.

## `contextunity.router.modules.transformers.graph`

Path: `services/router/src/contextunity/router/modules/transformers/graph.py`

Transformer: CleanText + taxonomy.json -> knowledge_graph.pickle.

### Class `GraphTransformer`

```python
class GraphTransformer
```

Ingestion-stage transformer: wraps ``build_graph_from_clean_text`` as a ContextUnit pipeline step.

### Function `build_graph_from_clean_text`

```python
build_graph_from_clean_text(config: RagIngestionConfig, core_cfg: BrainConfig, workers: int = 0, overwrite: bool = True) -> str
```

Aggregate clean-text JSONL for each source type, run ``GraphBuilder``

## `contextunity.router.modules.transformers.graph.GraphTransformer`

Path: `services/router/src/contextunity/router/modules/transformers/graph.py`

### Function `configure`

```python
configure(params: dict[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': 'configure', 'name': 'str'}, {'cls': 'ExprName', 'member': 'configure', 'name': 'object'}], 'implicit': True}] | None) -> None
```

Extract ``RagIngestionConfig`` and ``BrainConfig`` from *params* for later use in ``transform``.

### Function `transform`

```python
transform(unit: ContextUnit) -> ContextUnit
```

Resolve ingestion config (payload → metadata → self._config → default),

## `contextunity.router.modules.transformers.keyphrases`

Path: `services/router/src/contextunity/router/modules/transformers/keyphrases.py`

Keyphrase extraction transformer.

### Class `Keyphrase`

```python
class Keyphrase
```

JSON-serializable keyphrase record stored in metadata / struct_data.

### Class `KeyphraseConfig`

```python
class KeyphraseConfig
```

Configuration for KeyphraseTransformer.

### Class `KeyphraseTransformer`

```python
class KeyphraseTransformer
```

Extract keyphrases from document content and enrich metadata.

## `contextunity.router.modules.transformers.keyphrases.KeyphraseTransformer`

Path: `services/router/src/contextunity/router/modules/transformers/keyphrases.py`

### Function `configure`

```python
configure(params: dict[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': 'configure', 'name': 'str'}, {'cls': 'ExprName', 'member': 'configure', 'name': 'object'}], 'implicit': True}] | None) -> None
```

Validate *params* via ``KeyphraseConfig`` and replace the active config.

### Function `transform`

```python
transform(unit: ContextUnit) -> ContextUnit
```

Extract keyphrases from unit content via LLM and store them in

## `contextunity.router.modules.transformers.metadata`

Path: `services/router/src/contextunity/router/modules/transformers/metadata.py`

Metadata mapping transformer (pure-ish).

### Class `MetadataTransformer`

```python
class MetadataTransformer
```

Deterministic metadata normalization hook — ensures ``payload`` is a dict.

## `contextunity.router.modules.transformers.metadata.MetadataTransformer`

Path: `services/router/src/contextunity/router/modules/transformers/metadata.py`

### Function `transform`

```python
transform(unit: ContextUnit) -> ContextUnit
```

Normalize payload to a shallow dict copy and mark provenance.

## `contextunity.router.modules.transformers.ner`

Path: `services/router/src/contextunity/router/modules/transformers/ner.py`

Named Entity Recognition (NER) transformer.

### Class `NERConfig`

```python
class NERConfig
```

Configuration for NERTransformer.

### Class `NEREntity`

```python
class NEREntity
```

JSON-serializable NER entity record stored in metadata / struct_data.

### Class `NERTransformer`

```python
class NERTransformer
```

Extract named entities from document content and enrich metadata.

## `contextunity.router.modules.transformers.ner.NERTransformer`

Path: `services/router/src/contextunity/router/modules/transformers/ner.py`

### Function `configure`

```python
configure(params: dict[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': 'configure', 'name': 'str'}, {'cls': 'ExprName', 'member': 'configure', 'name': 'object'}], 'implicit': True}] | None) -> None
```

Configure ner transformer.

### Function `transform`

```python
transform(unit: ContextUnit) -> ContextUnit
```

Extract named entities from unit content and enrich metadata.

## `contextunity.router.modules.transformers.ontology`

Path: `services/router/src/contextunity/router/modules/transformers/ontology.py`

Transformer: taxonomy.json -> ontology.json (schema-first).

### Class `OntologyTransformer`

```python
class OntologyTransformer
```

Ingestion stage transformer: taxonomy.json -> ontology.json.

### Function `build_ontology_from_taxonomy`

```python
build_ontology_from_taxonomy(config: RagIngestionConfig, overwrite: bool = True) -> Path
```

Generate ``ontology.json`` containing entity type and relation label whitelists

## `contextunity.router.modules.transformers.ontology.OntologyTransformer`

Path: `services/router/src/contextunity/router/modules/transformers/ontology.py`

### Function `configure`

```python
configure(params: dict[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': 'configure', 'name': 'str'}, {'cls': 'ExprName', 'member': 'configure', 'name': 'object'}], 'implicit': True}] | None) -> None
```

Extract ``RagIngestionConfig`` from *params* for later use in ``transform``.

### Function `transform`

```python
transform(unit: ContextUnit) -> ContextUnit
```

Resolve ingestion config (payload → metadata → self._config → default),

## `contextunity.router.modules.transformers.shadow`

Path: `services/router/src/contextunity/router/modules/transformers/shadow.py`

Transformer: CleanText + taxonomy + graph -> ShadowRecords (per type).

### Class `ShadowTransformer`

```python
class ShadowTransformer
```

Ingestion-stage transformer: wraps ``build_shadow_records`` as a ContextUnit pipeline step.

### Function `build_shadow_records`

```python
build_shadow_records(config: RagIngestionConfig, core_cfg: BrainConfig, only_types: list[str], overwrite: bool = True, workers: int = 1) -> dict[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': 'build_shadow_records', 'name': 'str'}, {'cls': 'ExprName', 'member': 'build_shadow_records', 'name': 'str'}], 'implicit': True}]
```

Run all source-type plugins in parallel to produce shadow JSONL files.

## `contextunity.router.modules.transformers.shadow.ShadowTransformer`

Path: `services/router/src/contextunity/router/modules/transformers/shadow.py`

### Function `configure`

```python
configure(params: dict[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': 'configure', 'name': 'str'}, {'cls': 'ExprName', 'member': 'configure', 'name': 'object'}], 'implicit': True}] | None) -> None
```

Extract ``RagIngestionConfig`` and ``BrainConfig`` from *params* for later use in ``transform``.

### Function `transform`

```python
transform(unit: ContextUnit) -> ContextUnit
```

Resolve ingestion config (payload → metadata → self._config → default),

## `contextunity.router.modules.transformers.summarization`

Path: `services/router/src/contextunity/router/modules/transformers/summarization.py`

Summarization transformer (stub).

### Class `SummarizationTransformer`

```python
class SummarizationTransformer
```

Stub — registered as ``summarizer`` but not yet wired to an LLM; only marks provenance.

## `contextunity.router.modules.transformers.summarization.SummarizationTransformer`

Path: `services/router/src/contextunity/router/modules/transformers/summarization.py`

### Function `transform`

```python
transform(unit: ContextUnit) -> ContextUnit
```

No-op: append provenance tag and return the unit unchanged.

## `contextunity.router.modules.transformers.taxonomy`

Path: `services/router/src/contextunity/router/modules/transformers/taxonomy.py`

Transformer: CleanText -> taxonomy.json.

### Class `TaxonomyTransformer`

```python
class TaxonomyTransformer
```

Ingestion stage transformer: CleanText -> taxonomy.json.

### Function `build_taxonomy_from_clean_text`

```python
build_taxonomy_from_clean_text(config: RagIngestionConfig, core_cfg: BrainConfig, force: bool = False, workers: int = 0) -> str
```

Delegate to ``build_taxonomy`` to extract a concept hierarchy from clean-text JSONL.

## `contextunity.router.modules.transformers.taxonomy.TaxonomyTransformer`

Path: `services/router/src/contextunity/router/modules/transformers/taxonomy.py`

### Function `configure`

```python
configure(params: dict[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': 'configure', 'name': 'str'}, {'cls': 'ExprName', 'member': 'configure', 'name': 'object'}], 'implicit': True}] | None) -> None
```

Extract ``RagIngestionConfig`` and ``BrainConfig`` from *params* for later use in ``transform``.

### Function `transform`

```python
transform(unit: ContextUnit) -> ContextUnit
```

Resolve ingestion config (payload → metadata → self._config → default),

## `contextunity.router.modules.types`

Path: `services/router/src/contextunity/router/modules/types/__init__.py`

Shared router-level wire types (no service domain models).

## `contextunity.router.modules.types.json_wire`

Path: `services/router/src/contextunity/router/modules/types/json_wire.py`

JSON-like wire values for tool results, AG-UI payloads, and tracing.

## `contextunity.router.service`

Path: `services/router/src/contextunity/router/service/__init__.py`

Router gRPC service package.

## `contextunity.router.service.decorators`

Path: `services/router/src/contextunity/router/service/decorators.py`

gRPC error handling decorators for contextunity.router dispatcher service.

### Function `grpc_error_handler`

```python
grpc_error_handler(method: Callable[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': 'grpc_error_handler', 'name': 'P'}, {'cls': 'ExprSubscript', 'left': {'cls': 'ExprName', 'member': 'grpc_error_handler', 'name': 'Coroutine'}, 'slice': {'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': 'grpc_error_handler', 'name': 'object'}, {'cls': 'ExprName', 'member': 'grpc_error_handler', 'name': 'object'}, {'cls': 'ExprName', 'member': 'grpc_error_handler', 'name': 'ContextUnit'}], 'implicit': True}}], 'implicit': True}]) -> Callable[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': 'grpc_error_handler', 'name': 'P'}, {'cls': 'ExprSubscript', 'left': {'cls': 'ExprName', 'member': 'grpc_error_handler', 'name': 'Coroutine'}, 'slice': {'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': 'grpc_error_handler', 'name': 'object'}, {'cls': 'ExprName', 'member': 'grpc_error_handler', 'name': 'object'}, {'cls': 'ExprName', 'member': 'grpc_error_handler', 'name': 'ContextUnit'}], 'implicit': True}}], 'implicit': True}]
```

Wrap a unary gRPC method with the router's error response factory.

### Function `grpc_stream_error_handler`

```python
grpc_stream_error_handler(method: Callable[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': 'grpc_stream_error_handler', 'name': 'P'}, {'cls': 'ExprSubscript', 'left': {'cls': 'ExprName', 'member': 'grpc_stream_error_handler', 'name': 'AsyncIterator'}, 'slice': {'cls': 'ExprName', 'member': 'grpc_stream_error_handler', 'name': 'ContextUnit'}}], 'implicit': True}]) -> Callable[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': 'grpc_stream_error_handler', 'name': 'P'}, {'cls': 'ExprSubscript', 'left': {'cls': 'ExprName', 'member': 'grpc_stream_error_handler', 'name': 'AsyncIterator'}, 'slice': {'cls': 'ExprName', 'member': 'grpc_stream_error_handler', 'name': 'ContextUnit'}}], 'implicit': True}]
```

Wrap a streaming gRPC method with the router's error response factory.

## `contextunity.router.service.dispatcher_service`

Path: `services/router/src/contextunity/router/service/dispatcher_service.py`

Dispatcher Agent gRPC Service.

### Class `DispatcherService`

```python
class DispatcherService
```

Dispatcher Agent gRPC Service implementation.

## `contextunity.router.service.graph_registration`

Path: `services/router/src/contextunity/router/service/graph_registration.py`

Graph registration helpers for RegisterManifest.

### Function `deregister_project_graphs`

```python
deregister_project_graphs(project_tools: ProjectToolMap, project_graphs: ProjectGraphMap, project_router_callbacks: RouterCallbackMap, project_configs: ProjectConfigMap | None = None, project_id: str) -> list[str]
```

Remove all tools and graph registry entries for a project.

### Function `register_graph_for_project`

```python
register_graph_for_project(project_id: str, graph_config: GraphEntry, available_tools: set[str] | None = None) -> str
```

Compile and register a project graph under a namespaced registry key.

## `contextunity.router.service.helpers`

Path: `services/router/src/contextunity/router/service/helpers.py`

Payload construction and config extraction for Router gRPC service handlers.

## `contextunity.router.service.interceptors`

Path: `services/router/src/contextunity/router/service/interceptors.py`

gRPC interceptor for contextunity.router permission enforcement.

### Class `RouterPermissionInterceptor`

```python
class RouterPermissionInterceptor
```

Router-specific permission interceptor.

## `contextunity.router.service.introspection_contract`

Path: `services/router/src/contextunity/router/service/introspection_contract.py`

Shared wire contract and sanitizers for ``IntrospectRegistrations``.

### Class `IntrospectionGraphEdgeWire`

```python
class IntrospectionGraphEdgeWire
```

Graph edge in client typed view (CLI/TUI); JSON wire uses key ``from``.

### Class `IntrospectionGraphJsonWire`

```python
class IntrospectionGraphJsonWire
```

Single graph as emitted on the introspection JSON wire.

### Class `IntrospectionGraphNodeWire`

```python
class IntrospectionGraphNodeWire
```

Graph node in introspection output.

### Class `IntrospectionGraphWire`

```python
class IntrospectionGraphWire
```

Single graph in client typed view (CLI/TUI); router contract, not CLI-only.

### Class `IntrospectionPolicyWire`

```python
class IntrospectionPolicyWire
```

Sanitized policy section from introspection.

### Class `IntrospectionProjectJsonWire`

```python
class IntrospectionProjectJsonWire
```

One project as emitted by router ``IntrospectionMixin`` (L2, pre-client parse).

### Class `IntrospectionProjectWire`

```python
class IntrospectionProjectWire
```

One project in client typed view after parse (CLI implements parse today).

### Class `IntrospectionServiceWire`

```python
class IntrospectionServiceWire
```

Service toggles in introspection output.

### Class `IntrospectionToolWire`

```python
class IntrospectionToolWire
```

Tool entry in introspection output.

### Function `build_introspection_project_json`

```python
build_introspection_project_json(project_id: str, tools: list[IntrospectionToolWire], graphs: dict[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': 'build_introspection_project_json', 'name': 'str'}, {'cls': 'ExprName', 'member': 'build_introspection_project_json', 'name': 'IntrospectionGraphJsonWire'}], 'implicit': True}], services: dict[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': 'build_introspection_project_json', 'name': 'str'}, {'cls': 'ExprName', 'member': 'build_introspection_project_json', 'name': 'IntrospectionServiceWire'}], 'implicit': True}], policy: IntrospectionPolicyWire) -> IntrospectionProjectJsonWire
```

Assemble one project record for ``IntrospectRegistrations`` payload.

### Function `build_introspection_tools_from_config`

```python
build_introspection_tools_from_config(tools_raw: object) -> list[IntrospectionToolWire]
```

Build tool rows from in-memory manifest ``tools`` config.

### Function `introspection_registrations_payload`

```python
introspection_registrations_payload(projects: list[IntrospectionProjectJsonWire]) -> dict[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': 'introspection_registrations_payload', 'name': 'str'}, {'cls': 'ExprName', 'member': 'introspection_registrations_payload', 'name': 'object'}], 'implicit': True}]
```

Wrap projects for ``make_response`` (L3 ``ContextUnit`` open map).

### Function `sanitize_introspection_edge`

```python
sanitize_introspection_edge(edge: dict[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': 'sanitize_introspection_edge', 'name': 'str'}, {'cls': 'ExprName', 'member': 'sanitize_introspection_edge', 'name': 'object'}], 'implicit': True}]) -> IntrospectionGraphEdgeJsonWire
```

Keep edge structure for JSON wire (key ``from``), drop internals.

### Function `sanitize_introspection_graph`

```python
sanitize_introspection_graph(graph_key: str, gdata: dict[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': 'sanitize_introspection_graph', 'name': 'str'}, {'cls': 'ExprName', 'member': 'sanitize_introspection_graph', 'name': 'object'}], 'implicit': True}]) -> IntrospectionGraphJsonWire
```

Sanitize a single graph entry for introspection JSON wire.

### Function `sanitize_introspection_node`

```python
sanitize_introspection_node(node: dict[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': 'sanitize_introspection_node', 'name': 'str'}, {'cls': 'ExprName', 'member': 'sanitize_introspection_node', 'name': 'object'}], 'implicit': True}]) -> IntrospectionGraphNodeWire
```

Strip secrets from a manifest node dict, keep observable fields.

### Function `sanitize_introspection_policy`

```python
sanitize_introspection_policy(policy: dict[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': 'sanitize_introspection_policy', 'name': 'str'}, {'cls': 'ExprName', 'member': 'sanitize_introspection_policy', 'name': 'object'}], 'implicit': True}]) -> IntrospectionPolicyWire
```

Strip secret refs from policy for introspection wire.

### Function `sanitize_introspection_services`

```python
sanitize_introspection_services(raw: object) -> dict[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': 'sanitize_introspection_services', 'name': 'str'}, {'cls': 'ExprName', 'member': 'sanitize_introspection_services', 'name': 'IntrospectionServiceWire'}], 'implicit': True}]
```

Narrow manifest ``services`` map for introspection wire.

## `contextunity.router.service.local`

Path: `services/router/src/contextunity/router/service/local.py`

Local factory for ContextRouter gracefully degraded execution.

### Function `create_local_router`

```python
create_local_router()
```

Create a gracefully degraded local Router service.

## `contextunity.router.service.mixins`

Path: `services/router/src/contextunity/router/service/mixins/__init__.py`

Dispatcher service mixins -- modular RPC handler groups (execution, registration, persistence, introspection).

## `contextunity.router.service.mixins.execution`

Path: `services/router/src/contextunity/router/service/mixins/execution/__init__.py`

Execution mixin package -- agent, node, and dispatcher execution RPC handlers.

### Class `ExecutionMixin`

```python
class ExecutionMixin
```

Mixin providing ExecuteAgent, ExecuteDispatcher, StreamDispatcher, ExecuteNode handlers.

## `contextunity.router.service.mixins.execution.agent`

Path: `services/router/src/contextunity/router/service/mixins/execution/agent.py`

ExecuteAgent and StreamAgent mixin -- handles unary and streaming agent invocation RPCs.

### Class `AgentExecutionMixin`

```python
class AgentExecutionMixin
```

Mixin providing ``ExecuteAgent`` and ``StreamAgent`` gRPC handlers.

## `contextunity.router.service.mixins.execution.agent.AgentExecutionMixin`

Path: `services/router/src/contextunity/router/service/mixins/execution/agent.py`

### Function `ExecuteAgent`

```python
ExecuteAgent(request: ContextUnit, context: ServicerContext[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': 'ExecuteAgent', 'name': 'ContextUnit'}, {'cls': 'ExprName', 'member': 'ExecuteAgent', 'name': 'ContextUnit'}], 'implicit': True}]) -> ContextUnit
```

Execute a specific named agent/graph (unary RPC).

### Function `StreamAgent`

```python
StreamAgent(request: ContextUnit, context: ServicerContext[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': 'StreamAgent', 'name': 'ContextUnit'}, {'cls': 'ExprName', 'member': 'StreamAgent', 'name': 'ContextUnit'}], 'implicit': True}]) -> AsyncIterator[ContextUnit]
```

Stream agent/graph execution with per-node progress events.

## `contextunity.router.service.mixins.execution.dispatcher`

Path: `services/router/src/contextunity/router/service/mixins/execution/dispatcher.py`

ExecuteDispatcher and StreamDispatcher mixin.

### Class `DispatcherExecutionMixin`

```python
class DispatcherExecutionMixin
```

Mixin providing ``ExecuteDispatcher`` and ``StreamDispatcher`` gRPC handlers.

## `contextunity.router.service.mixins.execution.dispatcher.DispatcherExecutionMixin`

Path: `services/router/src/contextunity/router/service/mixins/execution/dispatcher.py`

### Function `ExecuteDispatcher`

```python
ExecuteDispatcher(request: ContextUnit, context: ServicerContext[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': 'ExecuteDispatcher', 'name': 'ContextUnit'}, {'cls': 'ExprName', 'member': 'ExecuteDispatcher', 'name': 'ContextUnit'}], 'implicit': True}]) -> ContextUnit
```

Execute the dispatcher agent (unary RPC).

### Function `StreamDispatcher`

```python
StreamDispatcher(request: ContextUnit, context: ServicerContext[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': 'StreamDispatcher', 'name': 'ContextUnit'}, {'cls': 'ExprName', 'member': 'StreamDispatcher', 'name': 'ContextUnit'}], 'implicit': True}]) -> AsyncIterator[ContextUnit]
```

Stream dispatcher agent execution with per-event progress.

## `contextunity.router.service.mixins.execution.helpers`

Path: `services/router/src/contextunity/router/service/mixins/execution/helpers.py`

Shared state preparation and response formatting for execution mixin handlers.

### Function `build_execution_token`

```python
build_execution_token(token: ContextToken, agent_id: str | None = None, platform: str | None = None) -> ContextToken
```

Attenuate a project token for graph execution.

### Function `build_run_config`

```python
build_run_config(user_config: GraphRunConfigInput | None, callbacks: list[BaseCallbackHandler], default_recursion_limit: int | None = None) -> RunnableConfig
```

Build a ``RunnableConfig`` from validated execution payload config and callbacks.

### Function `extract_answer`

```python
extract_answer(result: GraphResult) -> str
```

Extract final answer content from graph result.

### Function `extract_last_user_msg`

```python
extract_last_user_msg(input_data: GraphInput) -> str
```

Extract the last user message from execution input.

### Function `extract_state_update_from_chain_output`

```python
extract_state_update_from_chain_output(output: object) -> dict[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': 'extract_state_update_from_chain_output', 'name': 'str'}, {'cls': 'ExprName', 'member': 'extract_state_update_from_chain_output', 'name': 'object'}], 'implicit': True}]
```

Normalize ``on_chain_end`` output into a LangGraph state update dict.

### Function `get_registered_project_config`

```python
get_registered_project_config(configs: ProjectConfigMap, tenant_id: str, project_id: str | None = None) -> RegisteredProjectConfig
```

Resolve runtime registration store entry for execution.

### Function `invoke_graph`

```python
invoke_graph(graph: RunnableGraph, execution_input: GraphInput, run_config: RunnableConfig) -> object
```

Call ``graph.ainvoke`` when the resolved registry object is a compiled graph.

### Function `iter_graph_events`

```python
iter_graph_events(graph: RunnableGraph, execution_input: GraphInput, run_config: RunnableConfig) -> AsyncIterator[dict[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': 'iter_graph_events', 'name': 'str'}, {'cls': 'ExprName', 'member': 'iter_graph_events', 'name': 'object'}], 'implicit': True}]]
```

Stream LangGraph events from a resolved registry graph.

### Function `log_execution_trace`

```python
log_execution_trace(auto_tracer: BrainAutoTracer, result: GraphResult, token: ContextToken | None, tenant_id: str, params: ExecuteAgentPayload, metadata: ExecutionMetadata, effective_user_id: str | None, graph_name: str, wall_ms: int, last_user_msg: str, guard_result: ShieldCheckResult | None, execution_input: GraphInput, stream: bool = False, error: str = '') -> None
```

Log execution trace to Brain via brain_trace_tools.

### Function `merge_token_usage`

```python
merge_token_usage(auto_tracer: BrainAutoTracer, state: GraphResult) -> TotalTokenUsage
```

Merge token usage from AutoTracer callbacks and graph state.

### Function `prepare_execution`

```python
prepare_execution(params: ExecuteAgentPayload, tenant_id: str, token: ContextToken, tenant_configs: ProjectConfigMap) -> ExecutionContext
```

Prepare execution input, metadata, and callbacks.

### Function `project_id_from_agent_id`

```python
project_id_from_agent_id(agent_id: str | None) -> str | None
```

Extract project id from ExecuteAgent's graph selector when present.

### Function `resolve_dispatcher_tenant_id`

```python
resolve_dispatcher_tenant_id(tenant_id: str, token: ContextToken) -> str
```

Resolve tenant for dispatcher entrypoints.

### Function `resolve_execution_project_id`

```python
resolve_execution_project_id(graph_selector: str, resolved_graph_name: str) -> str
```

Resolve the registration project id for execution and callback lookup.

### Function `resolve_graph`

```python
resolve_graph(graph_name: str, tenant_id: str, project_graphs: ProjectGraphMap) -> ResolvedGraph
```

Resolve graph name and build a compiled graph from the registry.

### Function `resolve_recursion_limit`

```python
resolve_recursion_limit(project_config: RegisteredProjectConfig | None, registry_graph_name: str, graph: RunnableGraph) -> int | None
```

Derive a runtime ``recursion_limit`` from the manifest's ``config.max_retries``.

### Function `serialize_messages`

```python
serialize_messages(result: GraphResult) -> GraphResult
```

Convert LangChain BaseMessage objects in ``result["messages"]`` to plain dicts.

## `contextunity.router.service.mixins.execution.metadata_helpers`

Path: `services/router/src/contextunity/router/service/mixins/execution/metadata_helpers.py`

Helpers for building typed dispatcher execution metadata from wire payloads.

### Function `copy_execution_metadata`

```python
copy_execution_metadata(metadata: ExecutionMetadata) -> ExecutionMetadata
```

Return a shallow copy of execution metadata for safe mutation.

### Function `execution_metadata_for_trace`

```python
execution_metadata_for_trace(metadata: ExecutionMetadata) -> dict[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': 'execution_metadata_for_trace', 'name': 'str'}, {'cls': 'ExprName', 'member': 'execution_metadata_for_trace', 'name': 'object'}], 'implicit': True}]
```

Widen typed execution metadata for Langfuse trace context.

### Function `execution_metadata_from_payload`

```python
execution_metadata_from_payload(meta: JsonDict, model_key: str | None = None, project_id: str | None = None, project_config: RegisteredProjectConfig | None = None, system_prompt: str | None = None) -> ExecutionMetadata
```

Narrow L2 ``JsonDict`` client metadata into ``ExecutionMetadata``.

### Function `merge_json_metadata`

```python
merge_json_metadata(parts: JsonDict = ()) -> JsonDict
```

Shallow-merge JSON metadata dicts with L2-valid values only.

## `contextunity.router.service.mixins.execution.node`

Path: `services/router/src/contextunity/router/service/mixins/execution/node.py`

ExecuteNode mixin -- handles single-node execution RPCs for graph debugging and testing.

### Class `NodeExecutionMixin`

```python
class NodeExecutionMixin
```

Mixin providing the ``ExecuteNode`` gRPC handler for single-node execution.

## `contextunity.router.service.mixins.execution.node.NodeExecutionMixin`

Path: `services/router/src/contextunity/router/service/mixins/execution/node.py`

### Function `ExecuteNode`

```python
ExecuteNode(request: ContextUnit, context: ServicerContext[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': 'ExecuteNode', 'name': 'ContextUnit'}, {'cls': 'ExprName', 'member': 'ExecuteNode', 'name': 'ContextUnit'}], 'implicit': True}]) -> ContextUnit
```

Execute a single node from a compiled graph (unary RPC).

## `contextunity.router.service.mixins.execution.types`

Path: `services/router/src/contextunity/router/service/mixins/execution/types.py`

Named type aliases for execution mixins.

### Class `ExecutionContext`

```python
class ExecutionContext
```

Prepared execution context returned by :func:`prepare_execution`.

### Class `GraphRunConfigInput`

```python
class GraphRunConfigInput
```

RunnableConfig keys accepted from gRPC execution payloads.

### Class `ResolvedGraph`

```python
class ResolvedGraph
```

Result of :func:`~contextunity.router.service.mixins.execution.helpers.resolve_graph`.

### Function `coerce_graph_run_config_input`

```python
coerce_graph_run_config_input(raw: dict[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': 'coerce_graph_run_config_input', 'name': 'str'}, {'cls': 'ExprName', 'member': 'coerce_graph_run_config_input', 'name': 'WireValue'}], 'implicit': True}] | GraphRunConfigInput | None) -> GraphRunConfigInput | None
```

Coerce L3 wire config to L4 ``GraphRunConfigInput`` (single choke point).

## `contextunity.router.service.mixins.introspection`

Path: `services/router/src/contextunity/router/service/mixins/introspection.py`

Introspection mixin — sanitized manifest query for observability.

### Class `IntrospectionMixin`

```python
class IntrospectionMixin
```

Mixin providing IntrospectRegistrations RPC.

## `contextunity.router.service.mixins.introspection.IntrospectionMixin`

Path: `services/router/src/contextunity/router/service/mixins/introspection.py`

### Function `IntrospectRegistrations`

```python
IntrospectRegistrations(request: ContextUnit, context: ServicerContext[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': 'IntrospectRegistrations', 'name': 'ContextUnit'}, {'cls': 'ExprName', 'member': 'IntrospectRegistrations', 'name': 'ContextUnit'}], 'implicit': True}]) -> ContextUnit
```

Return sanitized manifest data for registered projects.

## `contextunity.router.service.mixins.persistence`

Path: `services/router/src/contextunity/router/service/mixins/persistence.py`

Persistence mixin — Redis-backed registration recovery.

### Class `PersistenceMixin`

```python
class PersistenceMixin
```

Mixin providing Redis-backed registration persistence and recovery.

## `contextunity.router.service.mixins.persistence.PersistenceMixin`

Path: `services/router/src/contextunity/router/service/mixins/persistence.py`

### Function `restore_registrations`

```python
restore_registrations()
```

Restore all project registrations from Redis.

## `contextunity.router.service.mixins.registration`

Path: `services/router/src/contextunity/router/service/mixins/registration.py`

Registration mixin — RegisterTools, DeregisterTools, graph registration.

### Class `RegistrationMixin`

```python
class RegistrationMixin
```

Mixin providing RegisterManifest, and graph management.

## `contextunity.router.service.mixins.registration.RegistrationMixin`

Path: `services/router/src/contextunity/router/service/mixins/registration.py`

### Function `RegisterManifest`

```python
RegisterManifest(request: ContextUnit, context: ServicerContext[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': 'RegisterManifest', 'name': 'ContextUnit'}, {'cls': 'ExprName', 'member': 'RegisterManifest', 'name': 'ContextUnit'}], 'implicit': True}]) -> ContextUnit
```

Register project tools and graph via manifest or pre-compiled bundle.

### Function `get_cached_stream_secret`

```python
get_cached_stream_secret(project_id: str) -> str | None
```

Return in-memory stream auth secret for *project_id*, if cached.

### Function `put_cached_stream_secret`

```python
put_cached_stream_secret(project_id: str, secret: str) -> None
```

Cache stream auth secret for reconnecting project executors.

## `contextunity.router.service.mixins.stream`

Path: `services/router/src/contextunity/router/service/mixins/stream.py`

Stream mixin — ToolExecutorStream bidi stream handler.

### Class `StreamHost`

```python
class StreamHost
```

### Class `StreamMixin`

```python
class StreamMixin
```

Mixin providing ToolExecutorStream bidi RPC handler.

## `contextunity.router.service.mixins.stream.StreamHost`

Path: `services/router/src/contextunity/router/service/mixins/stream.py`

### Function `get_cached_stream_secret`

```python
get_cached_stream_secret(project_id: str) -> str | None
```

### Function `put_cached_stream_secret`

```python
put_cached_stream_secret(project_id: str, secret: str) -> None
```

### Function `stream_reader`

```python
stream_reader(request_iterator: AsyncIterator, manager: StreamExecutorManager, send_queue: [dict[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': 'stream_reader', 'name': 'str'}, {'cls': 'ExprName', 'member': 'stream_reader', 'name': 'object'}], 'implicit': True}] | None], context: ServicerContext[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'stream_reader', 'name': 'contextunit_pb2'}, {'cls': 'ExprName', 'member': None, 'name': 'ContextUnit'}]}, {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'stream_reader', 'name': 'contextunit_pb2'}, {'cls': 'ExprName', 'member': None, 'name': 'ContextUnit'}]}], 'implicit': True}], auth_ctx: VerifiedAuthContext) -> None
```

## `contextunity.router.service.mixins.stream.StreamMixin`

Path: `services/router/src/contextunity/router/service/mixins/stream.py`

### Function `ToolExecutorStream`

```python
ToolExecutorStream(request_iterator: AsyncIterator, context: ServicerContext[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'ToolExecutorStream', 'name': 'contextunit_pb2'}, {'cls': 'ExprName', 'member': None, 'name': 'ContextUnit'}]}, {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'ToolExecutorStream', 'name': 'contextunit_pb2'}, {'cls': 'ExprName', 'member': None, 'name': 'ContextUnit'}]}], 'implicit': True}]) -> AsyncIterator
```

Handle bidirectional stream for project-side tool execution.

### Function `get_cached_stream_secret`

```python
get_cached_stream_secret(project_id: str) -> str | None
```

Return in-memory stream auth secret for *project_id*, if cached.

### Function `put_cached_stream_secret`

```python
put_cached_stream_secret(project_id: str, secret: str) -> None
```

Cache stream auth secret for reconnecting project executors.

### Function `stream_reader`

```python
stream_reader(request_iterator: AsyncIterator, manager: StreamExecutorManager, send_queue: [dict[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': 'stream_reader', 'name': 'str'}, {'cls': 'ExprName', 'member': 'stream_reader', 'name': 'object'}], 'implicit': True}] | None], context: ServicerContext[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'stream_reader', 'name': 'contextunit_pb2'}, {'cls': 'ExprName', 'member': None, 'name': 'ContextUnit'}]}, {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'stream_reader', 'name': 'contextunit_pb2'}, {'cls': 'ExprName', 'member': None, 'name': 'ContextUnit'}]}], 'implicit': True}], auth_ctx: VerifiedAuthContext) -> None
```

Read incoming messages from project stream.

## `contextunity.router.service.payloads`

Path: `services/router/src/contextunity/router/service/payloads.py`

Payload models for Router gRPC service.

### Class `DispatcherResponsePayload`

```python
class DispatcherResponsePayload
```

Payload for dispatcher response.

### Class `ExecuteAgentPayload`

```python
class ExecuteAgentPayload
```

Payload for ExecuteAgent RPC.

### Class `ExecuteDispatcherPayload`

```python
class ExecuteDispatcherPayload
```

Payload for ExecuteDispatcher RPC.

### Class `ExecuteNodePayload`

```python
class ExecuteNodePayload
```

Payload for ExecuteNode RPC.

### Class `GraphEntry`

```python
class GraphEntry
```

Graph definition for manifest registration.

### Class `MessagePayload`

```python
class MessagePayload
```

Message in conversation.

### Class `RegisterManifestPayload`

```python
class RegisterManifestPayload
```

Payload for RegisterManifest RPC.

### Class `StreamDispatcherEventPayload`

```python
class StreamDispatcherEventPayload
```

Payload for streaming dispatcher events.

### Class `ToolConfig`

```python
class ToolConfig
```

Inline tool registration entry in a manifest bundle.

## `contextunity.router.service.payloads.GraphEntry`

Path: `services/router/src/contextunity/router/service/payloads.py`

### Function `validate_template_shape`

```python
validate_template_shape() -> 'GraphEntry'
```

Enforce mutual exclusion of graph sources (inline / template / builtin).

## `contextunity.router.service.registration_auth`

Path: `services/router/src/contextunity/router/service/registration_auth.py`

Registration token verification helpers.

### Function `build_registration_verifier`

```python
build_registration_verifier(token_str: str, project_id: str) -> VerifierBackend
```

Build a verifier backend for registration/auth bootstrap.

### Function `extract_registration_token_string`

```python
extract_registration_token_string(context: ServicerContext[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': 'extract_registration_token_string', 'name': 'ContextUnit'}, {'cls': 'ExprName', 'member': 'extract_registration_token_string', 'name': 'ContextUnit'}], 'implicit': True}]) -> str
```

Extract bearer token from gRPC metadata for registration RPCs.

### Function `get_verified_registration_auth_context`

```python
get_verified_registration_auth_context(context: ServicerContext[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': 'get_verified_registration_auth_context', 'name': 'ContextUnit'}, {'cls': 'ExprName', 'member': 'get_verified_registration_auth_context', 'name': 'ContextUnit'}], 'implicit': True}], project_id: str) -> VerifiedAuthContext
```

Verify registration token and return canonical auth context.

## `contextunity.router.service.registration_projection`

Path: `services/router/src/contextunity/router/service/registration_projection.py`

L4 projection from RouterRegistrationBundle wire dict to RegisteredProjectConfig.

### Function `coerce_compiler_node_spec`

```python
coerce_compiler_node_spec(raw: JsonDict) -> CompilerNodeSpec
```

Narrow a graph entry node dict into ``CompilerNodeSpec`` (bundle wire → L4 store).

### Function `nodes_from_graph_map`

```python
nodes_from_graph_map(graph_map: JsonDict) -> list[CompilerNodeSpec]
```

Merge denormalized ``nodes[]`` from all graph entries in the bundle.

### Function `registered_project_config_from_bundle`

```python
registered_project_config_from_bundle(bundle: ContextUnitPayload, graph_map: JsonDict) -> RegisteredProjectConfig
```

Project ``RegisterManifest`` bundle fields into the runtime store shape.

### Function `registered_project_config_from_persisted`

```python
registered_project_config_from_persisted(payload: dict[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': 'registered_project_config_from_persisted', 'name': 'str'}, {'cls': 'ExprName', 'member': 'registered_project_config_from_persisted', 'name': 'object'}], 'implicit': True}], graph_map: JsonDict) -> RegisteredProjectConfig
```

Rebuild ``RegisteredProjectConfig`` from a Redis-persisted bundle payload.

### Function `tools_from_bundle_tools`

```python
tools_from_bundle_tools(raw_tools: list[dict[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': 'tools_from_bundle_tools', 'name': 'str'}, {'cls': 'ExprName', 'member': 'tools_from_bundle_tools', 'name': 'object'}], 'implicit': True}]]) -> list[RegisteredToolEntry]
```

Narrow bundle ``tools`` list into ``RegisteredToolEntry`` records.

## `contextunity.router.service.registration_redis`

Path: `services/router/src/contextunity/router/service/registration_redis.py`

Typed Redis persistence for RegisterManifest recovery.

### Class `AsyncRegistrationRedisClient`

```python
class AsyncRegistrationRedisClient
```

Typed async Redis client for registration persistence.

### Class `RegistrationRedisOps`

```python
class RegistrationRedisOps
```

Async Redis operations required for registration persistence.

### Class `RegistrationRedisStore`

```python
class RegistrationRedisStore
```

Registration bundle CRUD against Redis with typed wire parsing.

### Function `open_registration_redis_store`

```python
open_registration_redis_store() -> RegistrationRedisStore | None
```

Open a registration store from Router shared config, or ``None`` if disabled.

## `contextunity.router.service.registration_redis.AsyncRegistrationRedisClient`

Path: `services/router/src/contextunity/router/service/registration_redis.py`

### Function `aclose`

```python
aclose() -> None
```

### Function `delete`

```python
delete(keys: str = ()) -> int
```

### Function `get`

```python
get(key: str) -> str | None
```

### Function `scan_iter`

```python
scan_iter(match: str) -> AsyncIterator[str]
```

### Function `set`

```python
set(key: str, value: str) -> None
```

## `contextunity.router.service.registration_redis.RegistrationRedisOps`

Path: `services/router/src/contextunity/router/service/registration_redis.py`

### Function `aclose`

```python
aclose() -> None
```

### Function `delete`

```python
delete(keys: str = ()) -> int
```

### Function `get`

```python
get(key: str) -> str | None
```

### Function `scan_iter`

```python
scan_iter(match: str) -> AsyncIterator[str]
```

### Function `set`

```python
set(key: str, value: str) -> None
```

## `contextunity.router.service.registration_redis.RegistrationRedisStore`

Path: `services/router/src/contextunity/router/service/registration_redis.py`

### Function `close`

```python
close() -> None
```

Close the underlying Redis connection.

### Function `list_registration_keys`

```python
list_registration_keys() -> list[str]
```

List all registration keys (hash filtering is caller-side).

### Function `load_payload`

```python
load_payload(key: str) -> JsonDict | None
```

Load and parse a registration payload from a full Redis key.

### Function `persist`

```python
persist(project_id: str, payload: dict[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': 'persist', 'name': 'str'}, {'cls': 'ExprName', 'member': 'persist', 'name': 'object'}], 'implicit': True}]) -> None
```

Serialize and store a registration payload.

### Function `project_key`

```python
project_key(project_id: str) -> str
```

### Function `read_hash`

```python
read_hash(project_id: str) -> str | None
```

Return stored manifest hash, if any.

### Function `read_stream_secret`

```python
read_stream_secret(project_id: str) -> str | None
```

Read persisted BiDi stream auth secret, if any.

### Function `remove`

```python
remove(project_id: str) -> int
```

Delete persisted payload, manifest hash, and stream secret keys.

### Function `write_hash`

```python
write_hash(project_id: str, manifest_hash: str) -> None
```

Persist manifest hash for idempotent RegisterManifest.

### Function `write_stream_secret`

```python
write_stream_secret(project_id: str, stream_secret: str) -> None
```

Persist BiDi stream auth secret under the registration Redis namespace.

## `contextunity.router.service.registration_tools`

Path: `services/router/src/contextunity/router/service/registration_tools.py`

Tool registration helpers shared by RegisterManifest and Redis restore.

### Function `create_tools_from_bundle`

```python
create_tools_from_bundle(bundle: ContextUnitPayload, project_id: str) -> list[BaseTool]
```

Build all tools declared by a registration bundle without mutating global registries.

## `contextunity.router.service.security`

Path: `services/router/src/contextunity/router/service/security.py`

Security validation for dispatcher gRPC service.

### Function `sanitize_for_struct`

```python
sanitize_for_struct(obj: object) -> object
```

Recursively coerce values into protobuf ``Struct``-safe types.

### Function `validate_dispatcher_access`

```python
validate_dispatcher_access(unit: ContextUnit, context: object, permission: str = {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': None, 'name': 'Permissions'}, {'cls': 'ExprName', 'member': None, 'name': 'ROUTER_EXECUTE'}]}, rpc_name: str = 'ExecuteDispatcher') -> 'ContextToken'
```

Validate access token, permissions, and unit-level capability.

### Function `validate_introspection_access`

```python
validate_introspection_access(unit: ContextUnit, context: object, project_id: str | None = None) -> ContextToken
```

Validate RPC auth and project-scoped introspection rights.

## `contextunity.router.service.server`

Path: `services/router/src/contextunity/router/service/server.py`

gRPC server -- async server lifecycle, reflection, and graceful shutdown for Router.

### Function `serve`

```python
serve()
```

Start the gRPC server for Router Service.

## `contextunity.router.service.shield_check`

Path: `services/router/src/contextunity/router/service/shield_check.py`

Inline Shield firewall check for Router execution mixins.

### Class `ShieldCheckResult`

```python
class ShieldCheckResult
```

Minimal result from inline Shield check.

### Function `check_user_input`

```python
check_user_input(user_input: str, request_id: str = '', tenant: str = '') -> ShieldCheckResult
```

Check user input through Shield Scan RPC (if configured).

## `contextunity.router.service.shield_client`

Path: `services/router/src/contextunity/router/service/shield_client.py`

Shield client — stateless secret operations via gRPC.

### Function `generate_stream_secret`

```python
generate_stream_secret() -> str
```

Generate a cryptographically secure stream authentication token.

### Function `get_shield_url`

```python
get_shield_url() -> str
```

Get Shield URL from Router config (resolved at startup).

### Function `shield_get_secret`

```python
shield_get_secret(path: str, shield_url: str | None = None, tenant_id: str | None = None) -> str | None
```

Fetch a secret value from Shield.  Returns value or None.

### Function `shield_metadata`

```python
shield_metadata(tenant_id: str | None = None) -> GrpcMetadata
```

Create gRPC metadata for Router → Shield calls (SPOT, fail-closed).

### Function `shield_put_secret`

```python
shield_put_secret(path: str, value: str, shield_url: str | None = None, tenant_id: str | None = None, tags: dict[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': 'shield_put_secret', 'name': 'str'}, {'cls': 'ExprName', 'member': 'shield_put_secret', 'name': 'str'}], 'implicit': True}] | None = None) -> ContextUnitPayload
```

Store a secret in Shield via gRPC ``PutSecret``. Raises ``PlatformServiceError`` on remote failure.

### Function `shield_verify_secret`

```python
shield_verify_secret(path: str, candidate: str, shield_url: str | None = None, tenant_id: str | None = None) -> bool
```

Verify a candidate secret against Shield — stateless, constant-time.

## `contextunity.router.service.stream_executors`

Path: `services/router/src/contextunity/router/service/stream_executors.py`

Stream Executor Manager — manages bidi streams for project-side tool execution.

### Class `PendingRequest`

```python
class PendingRequest
```

A pending tool execution request awaiting result from project.

### Class `StreamExecutor`

```python
class StreamExecutor
```

Represents an active bidi stream connection from a project.

### Class `StreamExecutorManager`

```python
class StreamExecutorManager
```

Manages bidi streams from projects for tool execution callback.

### Function `get_stream_executor_manager`

```python
get_stream_executor_manager() -> StreamExecutorManager
```

Get or create the global ``StreamExecutorManager`` singleton.

## `contextunity.router.service.stream_executors.StreamExecutorManager`

Path: `services/router/src/contextunity/router/service/stream_executors.py`

### Function `drain_all`

```python
drain_all() -> None
```

Signal all active streams to shut down gracefully.

### Function `execute`

```python
execute(project_id: str, tool_name: str, args: dict[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': 'execute', 'name': 'str'}, {'cls': 'ExprName', 'member': 'execute', 'name': 'object'}], 'implicit': True}], timeout: float = 30.0) -> JsonDict
```

Send execution request to project via bidi stream and await result.

### Function `get_executor`

```python
get_executor(project_id: str) -> StreamExecutor | None
```

Get the active executor for a project, if connected.

### Function `is_available`

```python
is_available(project_id: str, tool_name: str) -> bool
```

Check if a project has an active stream capable of executing a tool.

### Function `register`

```python
register(project_id: str, tool_names: list[str], send_queue: [dict[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': 'register', 'name': 'str'}, {'cls': 'ExprName', 'member': 'register', 'name': 'object'}], 'implicit': True}] | None]) -> StreamExecutor
```

Register an active bidi stream executor for a project.

### Function `resolve_result`

```python
resolve_result(project_id: str, request_id: str, result: dict[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': 'resolve_result', 'name': 'str'}, {'cls': 'ExprName', 'member': 'resolve_result', 'name': 'object'}], 'implicit': True}]) -> None
```

Resolve a pending execution request with the project's response.

### Function `track_stream`

```python
track_stream(send_queue: [dict[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': 'track_stream', 'name': 'str'}, {'cls': 'ExprName', 'member': 'track_stream', 'name': 'object'}], 'implicit': True}] | None])
```

Track a raw bidi stream for graceful shutdown draining.

### Function `unregister`

```python
unregister(project_id: str, send_queue: [dict[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': 'unregister', 'name': 'str'}, {'cls': 'ExprName', 'member': 'unregister', 'name': 'object'}], 'implicit': True}] | None] | None = None) -> bool
```

Remove stream executor when project disconnects.

### Function `untrack_stream`

```python
untrack_stream(send_queue: [dict[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': 'untrack_stream', 'name': 'str'}, {'cls': 'ExprName', 'member': 'untrack_stream', 'name': 'object'}], 'implicit': True}] | None], done) -> None
```

Mark a bidi stream as closed and signal its done event.

## `contextunity.router.service.stream_result`

Path: `services/router/src/contextunity/router/service/stream_result.py`

Validation helpers for federated stream executor payloads.

### Function `validate_stream_result`

```python
validate_stream_result(result: dict[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': 'validate_stream_result', 'name': 'str'}, {'cls': 'ExprName', 'member': 'validate_stream_result', 'name': 'object'}], 'implicit': True}]) -> JsonDict
```

Validate and copy a project stream result before resolving a pending request.

## `contextunity.router.service.tool_factory`

Path: `services/router/src/contextunity/router/service/tool_factory.py`

Factory for creating BaseTool instances from registration config.

### Function `create_tool_from_config`

```python
create_tool_from_config(name: str, tool_type: str, description: str, config: dict[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': 'create_tool_from_config', 'name': 'str'}, {'cls': 'ExprName', 'member': 'create_tool_from_config', 'name': 'WireValue'}], 'implicit': True}]) -> list[BaseTool]
```

Create BaseTool instance(s) from registration config.

## `contextunity.router.utils`

Path: `services/router/src/contextunity/router/utils/__init__.py`

Small internal utilities for contextunity.router.

## `contextunity.router.utils.retry`

Path: `services/router/src/contextunity/router/utils/retry.py`

Async retry utility for transient external API failures.

### Function `retry_with_backoff_async`

```python
retry_with_backoff_async(fn: Callable[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprList', 'elements': []}, {'cls': 'ExprSubscript', 'left': {'cls': 'ExprName', 'member': 'retry_with_backoff_async', 'name': 'Awaitable'}, 'slice': {'cls': 'ExprName', 'member': 'retry_with_backoff_async', 'name': 'T'}}], 'implicit': True}], attempts: int = 3, base_delay_s: float = 0.4, max_delay_s: float = 4.0, jitter_s: float = 0.2, retry_on: tuple[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprSubscript', 'left': {'cls': 'ExprName', 'member': 'retry_with_backoff_async', 'name': 'type'}, 'slice': {'cls': 'ExprName', 'member': 'retry_with_backoff_async', 'name': 'Exception'}}, '...'], 'implicit': True}] = {'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': None, 'name': 'Exception'}], 'implicit': False}) -> T
```

Run async fn() with exponential backoff (non-blocking sleep).
