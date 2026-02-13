# Plugin Architecture

## Overview
Unified plugin architecture for ContextRouter that packages graphs, agents, tools, connectors, and providers as a single extensible unit. Each plugin is self-contained with a YAML description that serves as the core plugin architecture definition.

## Core Components

### A. Plugin YAML Schema & Validation
**Location**: `packages/contextrouter-plugin-import/`

**Purpose**: Standardized YAML schema for plugin definitions that serves as the core plugin architecture. Used by both ContextRouter (for loading/validation) and API layer (for event mapping).

**Schema Features**:
- Plugin metadata (name, version, description)
- Event definitions with payload schemas
- Tool requirements and capabilities
- Graph definitions (nodes, edges, routing)
- Dependencies and compatibility

**Implementation Status**: ❌ Not implemented
**Priority**: High (enables plugin ecosystem)

### B. Plugin Event Mapping System
**Location**: `packages/contextrouter-plugin-import/src/contextrouter_plugin_import/mapper.py`

**Purpose**: Event-to-plugin mapping system that determines which plugin should handle incoming events. Used by the API layer to route events to appropriate ContextRouter plugins.

**Features**:
- Dynamic plugin discovery
- Event validation against schemas
- Plugin capability matching
- Fallback and error handling
- Performance optimization

**Implementation Status**: ❌ Not implemented
**Priority**: High (core routing logic)

### C. Plugin Registry & Loading
**Location**: `packages/contextrouter/src/contextrouter/core/plugin_registry.py`

**Purpose**: Registry system for loading, validating, and managing plugins within ContextRouter.

**Features**:
- Plugin discovery and loading
- Dependency resolution
- Version compatibility checking
- Plugin lifecycle management
- Hot reload capabilities (future)

**Implementation Status**: ❌ Not implemented
**Priority**: Medium (follows YAML schema)

## Weakness Analysis Addressed

### Plugin Registration Concerns
- **Clear registration mechanism**: YAML-based discovery with explicit paths
- **Validation at load time**: Schema validation prevents invalid plugins
- **Dependency management**: Explicit dependency declarations
- **Version compatibility**: Semantic versioning for compatibility

### Dynamic Selection Issues
- **Explicit event mapping**: Clear plugin-to-event relationships
- **Capability-based routing**: Match events to plugin capabilities
- **Fallback strategies**: Default behaviors when no plugin matches
- **Performance considerations**: Efficient lookup and caching

### State Management Problems
- **Plugin isolation**: Each plugin has its own state storage
- **State persistence**: Database-backed state with user isolation
- **State migration**: Version-aware state handling
- **Cleanup policies**: Automatic cleanup of old/stale state

### Security & Sandboxing
- **Input validation**: Strict schema validation for all inputs
- **Capability restrictions**: Limited plugin permissions
- **Resource limits**: CPU, memory, and execution time limits
- **Audit logging**: Track plugin execution and errors

## Security-by-Design Invariants (MANDATORY)

- **Signed plugins only (production)**: plugins must be verified (signature + checksum). Unsigned plugins are rejected by default.
- **Allowlist sources**: plugins can be loaded only from an explicit allowlist (paths / registries).
- **No ambient capabilities**: plugins start with **zero** permissions; capabilities must be granted explicitly (network, filesystem, secrets, DB).
- **Secret isolation**: plugins never receive raw secrets; access is mediated via the host (token exchange / scoped secret handles).
- **Sandbox execution**: run plugins in a constrained environment (subprocess/container/wasm or restricted python) with CPU/memory/time limits.
- **Deterministic validation**: YAML/schema validation happens before import/execution; reject unknown fields and incompatible versions.
- **Auditability**: every plugin action is attributable (plugin id/version, user id, trace id) and logged with redaction.

## Architecture Flow

```
Plugin YAML Schema → Validation → Plugin Registry → Event Mapping → Execution
     ↓                                                            ↓
API Layer EventBus → Plugin Selection → ContextRouter → Agent Execution
     ↓                                                            ↓
State Storage ←→ Database ←→ User Sessions ←→ Results
```

## Implementation Strategy

### Phase 1: Foundation (Week 1-2)
- [ ] Define complete YAML schema with JSON Schema validation
- [ ] Create plugin-import library structure
- [ ] Implement basic plugin loading and validation
- [ ] Setup plugin directory structure and discovery

### Phase 2: Core Mapping (Week 3-4)
- [ ] Build event-to-plugin mapping system
- [ ] Implement dynamic plugin selection logic
- [ ] Add state storage utilities
- [ ] Create plugin registry in ContextRouter

### Phase 3: Integration (Week 5-6)
- [ ] Integrate with API EventBus
- [ ] Add comprehensive error handling
- [ ] Implement testing and validation
- [ ] Create documentation and examples

### Phase 4: Advanced Features (Week 7-8)
- [ ] Hot reload capabilities
- [ ] Performance optimization
- [ ] Monitoring and metrics
- [ ] Enterprise features (signature validation, sandboxing)

## Repository Structure

```
contextrouter-plugin-import/          # Standalone library
├── src/contextrouter_plugin_import/
│   ├── schemas/plugin_schema.json    # JSON Schema validation
│   ├── models.py                     # Pydantic models
│   ├── loader.py                     # YAML loading & validation
│   ├── mapper.py                     # Event mapping logic
│   └── state_storage.py              # State management utilities

contextrouter-plugins-library/        # Plugin collection
├── plugins/
│   ├── email_processor/
│   │   ├── plugin.yaml               # Plugin definition
│   │   └── plugin.py                 # Implementation
│   └── web_scraper/
│       ├── plugin.yaml
│       └── plugin.py

packages/contextrouter/               # Core integration
├── src/contextrouter/core/
│   └── plugin_registry.py            # Registry integration
```

## Plugin Development Workflow

### For Plugin Authors
1. **Create plugin.yaml** with event definitions and capabilities
2. **Implement plugin.py** with graph and agent logic
3. **Test locally** with plugin-import library
4. **Submit to plugins-library** repository
5. **Automatic validation** on CI/CD

### For ContextRouter Users
1. **Install plugins** from plugins-library
2. **Configure event routing** (automatic via YAML)
3. **Monitor plugin performance** via metrics
4. **Update plugins** via version management

## Risk Assessment

### Technical Complexity
- **YAML schema design**: Getting the schema right is crucial
- **Event mapping logic**: Complex routing decisions
- **State management**: Plugin state isolation and persistence
- **Performance impact**: Plugin loading and validation overhead

### Maintenance Burden
- **Plugin ecosystem**: Supporting third-party plugins
- **Version compatibility**: Managing breaking changes
- **Security surface**: Each plugin increases attack surface
- **Testing complexity**: Testing plugin interactions

### Adoption Challenges
- **Learning curve**: Plugin development requires understanding
- **Documentation**: Complex system needs extensive docs
- **Community building**: Attracting plugin developers
- **Quality control**: Ensuring plugin quality and security

## Success Criteria

- [ ] Clean YAML schema that covers all use cases
- [ ] Reliable plugin loading and validation
- [ ] Efficient event-to-plugin mapping
- [ ] Secure plugin execution environment
- [ ] Good developer experience for plugin authors
- [ ] Comprehensive testing and documentation

## Recommendation

**Proceed with plugin architecture** but **start small**:

1. **Begin with YAML schema** and basic loading
2. **Implement core plugins internally** first
3. **Validate approach** before opening to community
4. **Focus on security** from day one
5. **Keep it optional** - ContextRouter works without plugins

The plugin system adds tremendous value for extensibility, but should be implemented carefully to avoid over-engineering.
