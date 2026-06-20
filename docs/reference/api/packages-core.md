# ContextUnity Core

Generated from Python AST and docstrings with Griffe.

Component: `packages-core`
Package: `contextunity.core`
Code path: `packages/core`
Role: Kernel, SDK, ContextUnit, auth, config, discovery, manifest contracts.

Modules: `170`  
Public classes/functions/methods: `595`

## `contextunity.core`

Path: `packages/core/src/contextunity/core/__init__.py`

ContextUnity Core — shared kernel for the service mesh.

## `contextunity.core.authz`

Path: `packages/core/src/contextunity/core/authz/__init__.py`

Unified authorization for ContextUnity.

## `contextunity.core.authz.access_manager`

Path: `packages/core/src/contextunity/core/authz/access_manager.py`

Canonical AccessManager — unified authorization gate for providers/sinks.

### Class `AccessManager`

```python
class AccessManager
```

Canonical authorization gate for providers/sinks.

## `contextunity.core.authz.access_manager.AccessManager`

Path: `packages/core/src/contextunity/core/authz/access_manager.py`

### Function `verify_read`

```python
verify_read(token: ContextToken, permission: str | None = None) -> None
```

Verify read permission.

### Function `verify_unit_read`

```python
verify_unit_read(unit: ContextUnit, token: ContextToken) -> None
```

Verify that a token is authorized to read the given ContextUnit.

### Function `verify_unit_write`

```python
verify_unit_write(unit: ContextUnit, token: ContextToken) -> None
```

Verify that a token is authorized to write to the given ContextUnit.

### Function `verify_write`

```python
verify_write(token: ContextToken, permission: str | None = None) -> None
```

Verify write permission.

## `contextunity.core.authz.context`

Path: `packages/core/src/contextunity/core/authz/context.py`

Verified auth context — canonical runtime identity after interceptor verification.

### Class `VerifiedAuthContext`

```python
class VerifiedAuthContext
```

Verified caller identity after interceptor token verification.

### Function `get_auth_context`

```python
get_auth_context() -> VerifiedAuthContext | None
```

Get the verified auth context for the current async task.

### Function `require_auth_context`

```python
require_auth_context() -> VerifiedAuthContext
```

Get the verified auth context or raise.

### Function `reset_auth_context`

```python
reset_auth_context() -> None
```

Reset the auth context (for testing).

### Function `set_auth_context`

```python
set_auth_context(ctx: VerifiedAuthContext) -> None
```

Set the verified auth context for the current async task.

## `contextunity.core.authz.context.VerifiedAuthContext`

Path: `packages/core/src/contextunity/core/authz/context.py`

### Function `can_access_tenant`

```python
can_access_tenant(tenant_id: str) -> bool
```

Check if this context authorizes access to a tenant.

### Function `from_token`

```python
from_token(cls, token: ContextToken, token_string: str, project_id: str | None = None, caller_kind: Literal[{'cls': 'ExprTuple', 'elements': ["'project'", "'service'", "'user'", "'admin'"], 'implicit': True}] | None = None, active_tenant: str | None = None) -> VerifiedAuthContext
```

Create from a verified ContextToken.

### Function `has_permission`

```python
has_permission(permission: str) -> bool
```

Check if this context has a permission (expansion-aware).

## `contextunity.core.authz.engine`

Path: `packages/core/src/contextunity/core/authz/engine.py`

Unified authorization engine for ContextUnity.

### Class `AuthzDecision`

```python
class AuthzDecision
```

Result of an authorization check.

### Function `authorize`

```python
authorize(auth: VerifiedAuthContext | ContextToken, permission: str | None = None, tenant_id: str | None = None, tool_name: str | None = None, tool_scope: str | None = None, tool_policy: ToolPolicy | None = None, graph_name: str | None = None, registration_project_id: str | None = None, service: str = '', rpc_name: str = '') -> AuthzDecision
```

Unified authorization decision.

## `contextunity.core.authz.engine.AuthzDecision`

Path: `packages/core/src/contextunity/core/authz/engine.py`

### Function `require`

```python
require() -> None
```

Raise PermissionError if authorization was denied.

## `contextunity.core.cli`

Path: `packages/core/src/contextunity/core/cli/__init__.py`

CLI package -- ``cu`` command-line tool for token minting, validation, and manifest inspection.

## `contextunity.core.cli.main`

Path: `packages/core/src/contextunity/core/cli/main.py`

ContextUnity Core CLI.

### Function `main`

```python
main(argv: list[str] | None = None) -> None
```

Entry point for the contextunity-core CLI application.

### Function `mint_hmac`

```python
mint_hmac()
```

Generate a new CU_PROJECT_SECRET for project integration.

### Function `mint_redis`

```python
mint_redis()
```

Generate a new REDIS_SECRET_KEY to encrypt project tokens in Redis.

### Function `mint_rotate`

```python
mint_rotate(project_id: str, redis_url: Annotated[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprBinOp', 'left': {'cls': 'ExprName', 'member': 'mint_rotate', 'name': 'str'}, 'operator': '|', 'right': 'None'}, {'arguments': [{'cls': 'ExprKeyword', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'mint_rotate', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}, 'name': 'help', 'value': "'Redis connection URL'"}], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'mint_rotate', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}], 'implicit': True}] = None)
```

Rotate the active key for a project in Redis (admin operation).

### Function `mint_rotate_redis_key`

```python
mint_rotate_redis_key(redis_url: Annotated[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprBinOp', 'left': {'cls': 'ExprName', 'member': 'mint_rotate_redis_key', 'name': 'str'}, 'operator': '|', 'right': 'None'}, {'arguments': [{'cls': 'ExprKeyword', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'mint_rotate_redis_key', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}, 'name': 'help', 'value': "'Redis connection URL'"}], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'mint_rotate_redis_key', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}], 'implicit': True}] = None)
```

Re-encrypt the Redis DB with a new REDIS_SECRET_KEY.

### Function `mint_shield`

```python
mint_shield()
```

Generate a new SHIELD_MASTER_KEY for contextunity.shield Enterprise.

### Function `validate_manifest`

```python
validate_manifest(manifest_path: str)
```

Validate a contextunity.project.yaml File against the core Pydantic schemas.

## `contextunity.core.cli.mint`

Path: `packages/core/src/contextunity/core/cli/mint.py`

CLI operations for ContextUnity security generation.

### Function `generate_hmac_secret`

```python
generate_hmac_secret(urlsafe: bool = False) -> str
```

Generate a new 32-byte secure random secret for HMAC or Fernet.

### Function `mint_hmac`

```python
mint_hmac() -> None
```

Handle the 'hmac' subcommand.

### Function `mint_redis`

```python
mint_redis() -> None
```

Handle the 'redis' subcommand.

### Function `mint_rotate`

```python
mint_rotate(project_id: str, redis_url: str = '') -> None
```

Handle the 'rotate' subcommand.

### Function `mint_rotate_redis_key`

```python
mint_rotate_redis_key(redis_url: str = '') -> None
```

Handle regenerating all Redis items with a new REDIS_SECRET_KEY.

### Function `mint_shield`

```python
mint_shield() -> None
```

Handle the 'shield' subcommand.

## `contextunity.core.cli.validate`

Path: `packages/core/src/contextunity/core/cli/validate.py`

CLI script to validate ContextUnity Project manifests.

### Function `cmd_validate`

```python
cmd_validate(args) -> int
```

Execute the manifest validation routine.

### Function `main`

```python
main(argv: list[str] | None = None) -> int
```

Entry point for the manifest validation CLI script.

## `contextunity.core.config`

Path: `packages/core/src/contextunity/core/config/__init__.py`

Shared configuration contract for ContextUnity services.

## `contextunity.core.config.env`

Path: `packages/core/src/contextunity/core/config/env.py`

Environment variable helpers and systemd-creds secret reader.

### Function `get_bool_env`

```python
get_bool_env(name: str, default: bool | None = None) -> bool | None
```

Read a boolean environment variable (true/false/yes/no/1/0/on/off).

### Function `get_env`

```python
get_env(name: str, default: str | None = None) -> str | None
```

Read a stripped environment variable, returning default when empty or absent.

### Function `read_credential`

```python
read_credential(cred_name: str, fallback_value: str | None = None) -> str
```

Read a secret: systemd-creds first, then env var, then explicit fallback.

### Function `set_env_default`

```python
set_env_default(name: str, value: str) -> None
```

Set an environment variable default value if not already present.

## `contextunity.core.config.factory`

Path: `packages/core/src/contextunity/core/config/factory.py`

Config factory — builds SharedConfig and ServiceConfig from YAML + env/creds.

### Class `ServiceConfigRegistry`

```python
class ServiceConfigRegistry
```

Centralised singleton manager for ServiceConfig subclasses.

### Function `get_core_config`

```python
get_core_config() -> SharedConfig
```

Get or instantiate the global cached SharedConfig singleton.

### Function `load_service_config`

```python
load_service_config(cls: type[_T], service_name: str, extra_env: ConfigMapping | None = None, env_mappings: dict[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': 'load_service_config', 'name': 'str'}, {'cls': 'ExprName', 'member': 'load_service_config', 'name': 'str'}], 'implicit': True}] | None = None, config_path: str | Path | None = None, fallback_dirs: list[Path] | None = None) -> _T
```

Build a service config from YAML file + env/creds overrides.

### Function `reset_core_config`

```python
reset_core_config() -> None
```

Reset the cached singleton so the next ``get_core_config()`` re-reads env.

## `contextunity.core.config.factory.ServiceConfigRegistry`

Path: `packages/core/src/contextunity/core/config/factory.py`

### Function `get`

```python
get() -> _T
```

### Function `reset`

```python
reset() -> None
```

### Function `set`

```python
set(config: _T) -> None
```

## `contextunity.core.config.loader`

Path: `packages/core/src/contextunity/core/config/loader.py`

Config file discovery and loading — YAML and TOML.

### Function `load_config_file`

```python
load_config_file(path: Path) -> ConfigMapping
```

Load a YAML or TOML file and return its top-level dict.

### Function `read_service_file`

```python
read_service_file(service_name: str, fallback_dirs: list[Path] | None = None) -> ConfigMapping
```

Load config file for a service (YAML or TOML).

## `contextunity.core.config.models`

Path: `packages/core/src/contextunity/core/config/models.py`

Configuration models — Pydantic schemas for ContextUnity config.

### Class `LogLevel`

```python
class LogLevel
```

Standard log levels for all services.

### Class `RedisConfig`

```python
class RedisConfig
```

Redis connection and connectivity configuration.

### Class `ServiceConfig`

```python
class ServiceConfig
```

Base configuration for ContextUnity services.

### Class `SharedConfig`

```python
class SharedConfig
```

Shared configuration contract for all ContextUnity services.

### Class `SharedSecurityConfig`

```python
class SharedSecurityConfig
```

Security configuration for all ContextUnity services.

## `contextunity.core.config.models.RedisConfig`

Path: `packages/core/src/contextunity/core/config/models.py`

### Function `validate_url`

```python
validate_url(cls, v: str) -> str
```

Validate that the Redis connection URL uses an allowed scheme.

## `contextunity.core.config.models.SharedConfig`

Path: `packages/core/src/contextunity/core/config/models.py`

### Function `model_post_init`

```python
model_post_init(__context: object) -> None
```

Enforce configuration constraints after model initialization.

### Function `validate_log_level`

```python
validate_log_level(cls, v: object) -> LogLevel
```

Convert a string representation of a log level to the LogLevel enum.

## `contextunity.core.config.paths`

Path: `packages/core/src/contextunity/core/config/paths.py`

Operator state paths — shared config directory and credentials file resolution.

### Function `default_operator_fallback_dirs`

```python
default_operator_fallback_dirs() -> tuple[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': 'default_operator_fallback_dirs', 'name': 'Path'}, '...'], 'implicit': True}]
```

Config search dirs when ``CU_CONFIG_DIR`` is unset (cwd first).

### Function `resolve_config_dir`

```python
resolve_config_dir(fallback_dirs: Sequence[Path] | None = None) -> Path
```

Return the effective ContextUnity config/state directory.

### Function `resolve_credentials_path`

```python
resolve_credentials_path(fallback_dirs: Sequence[Path] | None = None) -> Path
```

Return the operator credentials file path.

### Function `resolve_operator_profile`

```python
resolve_operator_profile(default: str = 'local') -> str
```

Active credentials profile name (``local`` when unset).

## `contextunity.core.discovery`

Path: `packages/core/src/contextunity/core/discovery/__init__.py`

Service discovery for ContextUnity services.

## `contextunity.core.discovery.client`

Path: `packages/core/src/contextunity/core/discovery/client.py`

Typed Redis client adapter for discovery operations.

### Class `SyncRedisClient`

```python
class SyncRedisClient
```

Typed sync Redis client with ``decode_responses=True``.

## `contextunity.core.discovery.client.SyncRedisClient`

Path: `packages/core/src/contextunity/core/discovery/client.py`

### Function `close`

```python
close() -> None
```

Close the underlying Redis client connection pool.

### Function `delete`

```python
delete(key: str) -> None
```

Remove a key and its value from the Redis store.

### Function `get`

```python
get(key: str) -> str | None
```

Retrieve the string value associated with a key.

### Function `keys`

```python
keys(pattern: str) -> list[str]
```

Find all keys matching the given pattern.

### Function `scan`

```python
scan(cursor: int = 0, match: str | None = None, count: int | None = None) -> tuple[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': 'scan', 'name': 'int'}, {'cls': 'ExprSubscript', 'left': {'cls': 'ExprName', 'member': 'scan', 'name': 'list'}, 'slice': {'cls': 'ExprName', 'member': 'scan', 'name': 'str'}}], 'implicit': True}]
```

Iterate Redis keys via ``SCAN`` with typed cursor/key batch results.

### Function `set`

```python
set(key: str, value: str) -> None
```

Store a string value in Redis.

### Function `setex`

```python
setex(key: str, ttl: int, value: str) -> None
```

Store a string value in Redis with a specified time-to-live expiration.

## `contextunity.core.discovery.config`

Path: `packages/core/src/contextunity/core/discovery/config.py`

Shared configuration helpers for service discovery.

### Function `project_key`

```python
project_key(project_id: str) -> str
```

Public Redis key builder for project registry entries.

## `contextunity.core.discovery.contracts`

Path: `packages/core/src/contextunity/core/discovery/contracts.py`

Abstract storage contracts for the project discovery subsystem.

### Class `ProjectStore`

```python
class ProjectStore
```

Storage boundary for project ownership and key material.

## `contextunity.core.discovery.contracts.ProjectStore`

Path: `packages/core/src/contextunity/core/discovery/contracts.py`

### Function `get_key_material`

```python
get_key_material(project_id: str) -> ProjectKeyInfo | None
```

Retrieve the decrypted key material for a project.

### Function `get_stream_secret`

```python
get_stream_secret(project_id: str) -> str | None
```

Retrieve the cached stream secret for a project if present and valid.

### Function `list_projects`

```python
list_projects() -> list[JsonDict]
```

Retrieve a list of all registered projects for admin/introspection.

### Function `register`

```python
register(project_id: str, owner_project: str | None = None, tools: list[str] | None = None, project_secret: str | None = None, public_key_b64: str | None = None, public_key_kid: str | None = None, api_keys: dict[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': 'register', 'name': 'str'}, {'cls': 'ExprName', 'member': 'register', 'name': 'str'}], 'implicit': True}] | None = None) -> bool
```

Register or update a project record in the store.

### Function `update_public_key`

```python
update_public_key(project_id: str, public_key_b64: str, public_key_kid: str) -> bool
```

Update the cached public key material for a project.

### Function `update_stream_secret`

```python
update_stream_secret(project_id: str, stream_secret: str) -> bool
```

Update the cached stream secret material for a project.

### Function `verify_owner`

```python
verify_owner(project_id: str, claimed_owner: str) -> bool
```

Verify whether ``claimed_owner`` owns the specified project.

## `contextunity.core.discovery.crypto`

Path: `packages/core/src/contextunity/core/discovery/crypto.py`

Redis-at-rest encryption (stdlib-only, zero external deps).

### Function `decrypt`

```python
decrypt(ciphertext: str) -> str
```

Decrypt a ciphertext string retrieved from Redis storage.

### Function `encrypt`

```python
encrypt(plaintext: str) -> str
```

Encrypt a plaintext string for secure storage in Redis.

## `contextunity.core.discovery.project_keys`

Path: `packages/core/src/contextunity/core/discovery/project_keys.py`

Project key material API — public-key cache update and lookup.

### Function `get_or_create_project_stream_secret`

```python
get_or_create_project_stream_secret(project_id: str, redis_url: str | None = None) -> str
```

Return the existing stream secret, or generate and persist a new one.

### Function `get_project_key`

```python
get_project_key(project_id: str, redis_url: str | None = None) -> ProjectKeyInfo | None
```

Retrieve decrypted key material for a project.

### Function `get_project_stream_secret`

```python
get_project_stream_secret(project_id: str, redis_url: str | None = None) -> str | None
```

Retrieve the cached stream secret for a project-owned ToolExecutorStream.

### Function `update_project_public_key`

```python
update_project_public_key(project_id: str, public_key_b64: str, public_key_kid: str, redis_url: str | None = None) -> bool
```

Update (or create) the cached public key material for a project.

### Function `update_project_stream_secret`

```python
update_project_stream_secret(project_id: str, stream_secret: str, redis_url: str | None = None) -> bool
```

Update the cached stream secret for a project-owned ToolExecutorStream.

## `contextunity.core.discovery.projects`

Path: `packages/core/src/contextunity/core/discovery/projects.py`

Project registry API — register, lookup, and deregister consumer projects.

### Function `get_registered_projects`

```python
get_registered_projects(redis_url: str | None = None) -> list[JsonDict]
```

List all registered projects for admin or dashboard introspection.

### Function `register_project`

```python
register_project(project_id: str, tools: list[str] | None = None, redis_url: str | None = None, project_secret: str | None = None, public_key_b64: str | None = None, public_key_kid: str | None = None, api_keys: dict[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': 'register_project', 'name': 'str'}, {'cls': 'ExprName', 'member': 'register_project', 'name': 'str'}], 'implicit': True}] | None = None) -> bool
```

Register or update legacy project key material in the discovery store.

### Function `verify_project_owner`

```python
verify_project_owner(project_id: str, redis_url: str | None = None) -> bool
```

Verify that ``project_id`` owns itself in the legacy discovery store.

## `contextunity.core.discovery.redis_store`

Path: `packages/core/src/contextunity/core/discovery/redis_store.py`

Redis-backed ProjectStore implementation.

### Class `RedisProjectStore`

```python
class RedisProjectStore
```

Redis-backed project ownership and key material store.

## `contextunity.core.discovery.redis_store.RedisProjectStore`

Path: `packages/core/src/contextunity/core/discovery/redis_store.py`

### Function `get_key_material`

```python
get_key_material(project_id: str) -> ProjectKeyInfo | None
```

Retrieve the decrypted project key material from Redis.

### Function `get_stream_secret`

```python
get_stream_secret(project_id: str) -> str | None
```

Retrieve the cached stream secret from Redis if valid.

### Function `list_projects`

```python
list_projects() -> list[JsonDict]
```

List all registered projects from Redis.

### Function `register`

```python
register(project_id: str, owner_project: str | None = None, tools: list[str] | None = None, project_secret: str | None = None, public_key_b64: str | None = None, public_key_kid: str | None = None, api_keys: dict[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': 'register', 'name': 'str'}, {'cls': 'ExprName', 'member': 'register', 'name': 'str'}], 'implicit': True}] | None = None) -> bool
```

Register or update a project record in Redis.

### Function `update_public_key`

```python
update_public_key(project_id: str, public_key_b64: str, public_key_kid: str) -> bool
```

Update the cached public key material in Redis.

### Function `update_stream_secret`

```python
update_stream_secret(project_id: str, stream_secret: str) -> bool
```

Update the cached stream secret in Redis.

### Function `verify_owner`

```python
verify_owner(project_id: str, claimed_owner: str) -> bool
```

Verify whether ``claimed_owner`` owns the given project in Redis.

## `contextunity.core.discovery.resolve`

Path: `packages/core/src/contextunity/core/discovery/resolve.py`

Service endpoint resolution with 3-tier fallback strategy.

### Function `resolve_service_endpoint`

```python
resolve_service_endpoint(service_type: str, configured_host: str = '', default_host: str = '', tenant_id: str | None = None) -> str
```

Resolve a service endpoint using a 3-tier strategy.

## `contextunity.core.discovery.services`

Path: `packages/core/src/contextunity/core/discovery/services.py`

Service registration, heartbeat, and discovery via Redis.

### Class `ServiceInfo`

```python
class ServiceInfo
```

Information about a running service instance.

### Function `deregister_service`

```python
deregister_service(service: str, instance: str, redis_url: str | None = None) -> None
```

Explicitly deregister a service instance.

### Function `discover_endpoints`

```python
discover_endpoints(service_type: str, tenant_id: str | None = None, redis_url: str | None = None) -> dict[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': 'discover_endpoints', 'name': 'str'}, {'cls': 'ExprName', 'member': 'discover_endpoints', 'name': 'str'}], 'implicit': True}]
```

Discover endpoints for a service type, returning a mapping of instance names to endpoints.

### Function `discover_services`

```python
discover_services(service_type: str | None = None, tenant_id: str | None = None, redis_url: str | None = None) -> list[ServiceInfo]
```

Discover running service instances matching criteria from Redis.

### Function `register_service`

```python
register_service(service: str, instance: str, endpoint: str, redis_url: str | None = None, tenants: list[str] | None = None, metadata: JsonDict | None = None) -> [None] | None
```

Register a service instance in Redis and start the heartbeat loop.

## `contextunity.core.discovery.services.ServiceInfo`

Path: `packages/core/src/contextunity/core/discovery/services.py`

### Function `serves_tenant`

```python
serves_tenant(tenant_id: str) -> bool
```

Check if this service instance serves the given tenant.

## `contextunity.core.discovery.store`

Path: `packages/core/src/contextunity/core/discovery/store.py`

ProjectStore contract and local fallback implementation.

### Class `FallbackProjectStore`

```python
class FallbackProjectStore
```

Hybrid ProjectStore that delegates to Redis and falls back to memory.

### Class `InMemoryProjectStore`

```python
class InMemoryProjectStore
```

Process-local project store used when Redis is unavailable.

### Function `get_project_store`

```python
get_project_store(redis_url: str | None = None) -> ProjectStore
```

Get the active singleton project store instance.

### Function `reset_project_store`

```python
reset_project_store() -> None
```

Reset the global project store instance and clear in-memory project records.

### Function `set_project_store`

```python
set_project_store(store: ProjectStore) -> None
```

Explicitly override the global project store instance.

## `contextunity.core.discovery.store.FallbackProjectStore`

Path: `packages/core/src/contextunity/core/discovery/store.py`

### Function `get_key_material`

```python
get_key_material(project_id: str) -> ProjectKeyInfo | None
```

Retrieve project key material from primary store with fallback.

### Function `get_stream_secret`

```python
get_stream_secret(project_id: str) -> str | None
```

Retrieve stream secret from primary store with fallback.

### Function `list_projects`

```python
list_projects() -> list[JsonDict]
```

List registered projects using the primary store.

### Function `register`

```python
register(project_id: str, owner_project: str | None = None, tools: list[str] | None = None, project_secret: str | None = None, public_key_b64: str | None = None, public_key_kid: str | None = None, api_keys: dict[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': 'register', 'name': 'str'}, {'cls': 'ExprName', 'member': 'register', 'name': 'str'}], 'implicit': True}] | None = None) -> bool
```

Register or update a project record.

### Function `update_public_key`

```python
update_public_key(project_id: str, public_key_b64: str, public_key_kid: str) -> bool
```

Update the public key in the primary store with fallback.

### Function `update_stream_secret`

```python
update_stream_secret(project_id: str, stream_secret: str) -> bool
```

Update stream secret in the primary store with fallback.

### Function `verify_owner`

```python
verify_owner(project_id: str, claimed_owner: str) -> bool
```

Verify owner against primary store, falling back to memory if needed.

## `contextunity.core.discovery.store.InMemoryProjectStore`

Path: `packages/core/src/contextunity/core/discovery/store.py`

### Function `clear`

```python
clear(cls) -> None
```

Clear all in-memory project records (used for test isolation).

### Function `get_key_material`

```python
get_key_material(project_id: str) -> ProjectKeyInfo | None
```

Retrieve key material and API keys registered for a project.

### Function `get_stream_secret`

```python
get_stream_secret(project_id: str) -> str | None
```

Retrieve the cached stream secret if it has not expired.

### Function `list_projects`

```python
list_projects() -> list[JsonDict]
```

List registered projects.

### Function `register`

```python
register(project_id: str, owner_project: str | None = None, tools: list[str] | None = None, project_secret: str | None = None, public_key_b64: str | None = None, public_key_kid: str | None = None, api_keys: dict[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': 'register', 'name': 'str'}, {'cls': 'ExprName', 'member': 'register', 'name': 'str'}], 'implicit': True}] | None = None) -> bool
```

Register or update a project record in local memory.

### Function `update_public_key`

```python
update_public_key(project_id: str, public_key_b64: str, public_key_kid: str) -> bool
```

Update cached public key material for a project.

### Function `update_stream_secret`

```python
update_stream_secret(project_id: str, stream_secret: str) -> bool
```

Update and set an expiration time for the project stream secret.

### Function `verify_owner`

```python
verify_owner(project_id: str, claimed_owner: str) -> bool
```

Verify if the claimed project id is the registered owner.

## `contextunity.core.discovery.types`

Path: `packages/core/src/contextunity/core/discovery/types.py`

Typed project registry records for discovery stores.

### Class `ProjectKeyInfo`

```python
class ProjectKeyInfo
```

Decrypted key material returned by ``get_project_key``.

### Class `ProjectRecord`

```python
class ProjectRecord
```

Shape of a project registry entry.

### Function `parse_json_object`

```python
parse_json_object(raw: str) -> JsonDict
```

Parse JSON text into a ``JsonDict`` or return an empty mapping.

## `contextunity.core.ed25519`

Path: `packages/core/src/contextunity/core/ed25519.py`

Ed25519 asymmetric signing backend.

### Class `Ed25519Backend`

```python
class Ed25519Backend
```

Ed25519 asymmetric signing backend.

## `contextunity.core.ed25519.Ed25519Backend`

Path: `packages/core/src/contextunity/core/ed25519.py`

### Function `generate_keypair`

```python
generate_keypair(private_key_path: str, public_key_path: str) -> None
```

Generate a new Ed25519 keypair and save to PEM files.

### Function `sign`

```python
sign(payload: bytes) -> SignedPayload
```

Sign payload with Ed25519 private key.

### Function `verify`

```python
verify(token_str: str) -> bytes | None
```

Verify Ed25519 signature and return payload.

## `contextunity.core.exceptions`

Path: `packages/core/src/contextunity/core/exceptions.py`

Unified exception hierarchy for ContextUnity.

### Class `ConfigurationError`

```python
class ConfigurationError
```

Invalid or missing configuration.

### Class `ContextUnityError`

```python
class ContextUnityError
```

Base exception for all ContextUnity services.

### Class `DatabaseConnectionError`

```python
class DatabaseConnectionError
```

Failed to connect to the database.

### Class `ErrorDetails`

```python
class ErrorDetails
```

Well-known optional keys in ``ContextUnityError.details``.

### Class `ErrorRegistry`

```python
class ErrorRegistry
```

Registry for mapping internal error codes to concrete exception classes.

### Class `PlatformServiceError`

```python
class PlatformServiceError
```

Platform service (Brain/Shield/Zero/Worker) call failure.

### Class `ProviderError`

```python
class ProviderError
```

Storage/Provider layer failure.

### Class `RedisConnectionError`

```python
class RedisConnectionError
```

Redis connection failure (timeout, TLS mismatch, auth error).

### Class `RedisNotAvailable`

```python
class RedisNotAvailable
```

Redis package is not installed in this environment.

### Class `ResourceFetchError`

```python
class ResourceFetchError
```

Failed to fetch an external resource (transport, timeout, or non-2xx status).

### Class `SecurityError`

```python
class SecurityError
```

Authorization/security failure (token missing/invalid/expired).

### Class `ServiceStartupError`

```python
class ServiceStartupError
```

A service failed to start during local platform bootstrap.

### Class `ShieldDecryptionError`

```python
class ShieldDecryptionError
```

Shield database decryption failed due to invalid master key or mismatched secrets.

### Class `StorageError`

```python
class StorageError
```

Specific error for database or storage operations.

### Class `TamperDetectedError`

```python
class TamperDetectedError
```

Prompt integrity violation — signature does not match content.

### Class `register_error`

```python
class register_error
```

Class decorator that registers an exception subclass under a stable code.

## `contextunity.core.exceptions.ErrorRegistry`

Path: `packages/core/src/contextunity/core/exceptions.py`

### Function `all_codes`

```python
all_codes(cls) -> list[str]
```

Get all registered error codes.

### Function `from_code`

```python
from_code(cls, code: str, message: str = '', details: object = {}) -> ContextUnityError
```

Instantiate a ContextUnityError subclass using its registered error code.

### Function `get`

```python
get(cls, code: str) -> type[ContextUnityError] | None
```

Retrieve the exception class mapped to the given error code.

### Function `register`

```python
register(cls, code: str, error_class: type[ContextUnityError]) -> None
```

Register an error code mapping to an exception class.

## `contextunity.core.grpc_client_errors`

Path: `packages/core/src/contextunity/core/grpc_client_errors.py`

Client-side gRPC error humanization for SDK callers.

### Function `humanize_grpc_client_error`

```python
humanize_grpc_client_error(exc: Exception, service: str, rpc_name: str) -> str
```

Extract a clean, one-line error message from a gRPC client exception.

### Function `wrap_client_error`

```python
wrap_client_error(service: str, rpc_name: str) -> [None]
```

Context manager to intercept gRPC client errors and raise a humanized PlatformServiceError.

## `contextunity.core.grpc_errors`

Path: `packages/core/src/contextunity/core/grpc_errors.py`

gRPC error handling decorators for ContextUnity services.

### Function `get_grpc_status_code`

```python
get_grpc_status_code(error: ContextUnityError)
```

Map a ContextUnityError to its corresponding gRPC StatusCode.

### Function `grpc_error_handler`

```python
grpc_error_handler(method: Callable[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': 'grpc_error_handler', 'name': 'P'}, {'cls': 'ExprSubscript', 'left': {'cls': 'ExprName', 'member': 'grpc_error_handler', 'name': 'Coroutine'}, 'slice': {'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': 'grpc_error_handler', 'name': 'object'}, {'cls': 'ExprName', 'member': 'grpc_error_handler', 'name': 'object'}, {'cls': 'ExprName', 'member': 'grpc_error_handler', 'name': 'R'}], 'implicit': True}}], 'implicit': True}] | None = None, response_factory: GrpcUnaryErrorResponseFactory[R] | None = None) -> Callable[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprList', 'elements': [{'cls': 'ExprSubscript', 'left': {'cls': 'ExprName', 'member': 'grpc_error_handler', 'name': 'Callable'}, 'slice': {'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': 'grpc_error_handler', 'name': 'P'}, {'cls': 'ExprSubscript', 'left': {'cls': 'ExprName', 'member': 'grpc_error_handler', 'name': 'Coroutine'}, 'slice': {'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': 'grpc_error_handler', 'name': 'object'}, {'cls': 'ExprName', 'member': 'grpc_error_handler', 'name': 'object'}, {'cls': 'ExprName', 'member': 'grpc_error_handler', 'name': 'R'}], 'implicit': True}}], 'implicit': True}}]}, {'cls': 'ExprSubscript', 'left': {'cls': 'ExprName', 'member': 'grpc_error_handler', 'name': 'Callable'}, 'slice': {'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': 'grpc_error_handler', 'name': 'P'}, {'cls': 'ExprSubscript', 'left': {'cls': 'ExprName', 'member': 'grpc_error_handler', 'name': 'Coroutine'}, 'slice': {'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': 'grpc_error_handler', 'name': 'object'}, {'cls': 'ExprName', 'member': 'grpc_error_handler', 'name': 'object'}, {'cls': 'ExprName', 'member': 'grpc_error_handler', 'name': 'R'}], 'implicit': True}}], 'implicit': True}}], 'implicit': True}] | Callable[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': 'grpc_error_handler', 'name': 'P'}, {'cls': 'ExprSubscript', 'left': {'cls': 'ExprName', 'member': 'grpc_error_handler', 'name': 'Coroutine'}, 'slice': {'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': 'grpc_error_handler', 'name': 'object'}, {'cls': 'ExprName', 'member': 'grpc_error_handler', 'name': 'object'}, {'cls': 'ExprName', 'member': 'grpc_error_handler', 'name': 'R'}], 'implicit': True}}], 'implicit': True}]
```

Decorator for unary gRPC service methods to handle exceptions cleanly.

### Function `grpc_stream_error_handler`

```python
grpc_stream_error_handler(method: Callable[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': 'grpc_stream_error_handler', 'name': 'P'}, {'cls': 'ExprSubscript', 'left': {'cls': 'ExprName', 'member': 'grpc_stream_error_handler', 'name': 'AsyncIterator'}, 'slice': {'cls': 'ExprName', 'member': 'grpc_stream_error_handler', 'name': 'StreamItem'}}], 'implicit': True}] | None = None, response_factory: GrpcStreamErrorResponseFactory[StreamItem] | None = None) -> Callable[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprList', 'elements': [{'cls': 'ExprSubscript', 'left': {'cls': 'ExprName', 'member': 'grpc_stream_error_handler', 'name': 'Callable'}, 'slice': {'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': 'grpc_stream_error_handler', 'name': 'P'}, {'cls': 'ExprSubscript', 'left': {'cls': 'ExprName', 'member': 'grpc_stream_error_handler', 'name': 'AsyncIterator'}, 'slice': {'cls': 'ExprName', 'member': 'grpc_stream_error_handler', 'name': 'StreamItem'}}], 'implicit': True}}]}, {'cls': 'ExprSubscript', 'left': {'cls': 'ExprName', 'member': 'grpc_stream_error_handler', 'name': 'Callable'}, 'slice': {'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': 'grpc_stream_error_handler', 'name': 'P'}, {'cls': 'ExprSubscript', 'left': {'cls': 'ExprName', 'member': 'grpc_stream_error_handler', 'name': 'AsyncIterator'}, 'slice': {'cls': 'ExprName', 'member': 'grpc_stream_error_handler', 'name': 'StreamItem'}}], 'implicit': True}}], 'implicit': True}] | Callable[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': 'grpc_stream_error_handler', 'name': 'P'}, {'cls': 'ExprSubscript', 'left': {'cls': 'ExprName', 'member': 'grpc_stream_error_handler', 'name': 'AsyncIterator'}, 'slice': {'cls': 'ExprName', 'member': 'grpc_stream_error_handler', 'name': 'StreamItem'}}], 'implicit': True}]
```

Decorator for streaming gRPC service methods to handle exceptions cleanly.

### Function `grpc_sync_error_handler`

```python
grpc_sync_error_handler(method: Callable[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': 'grpc_sync_error_handler', 'name': 'P'}, {'cls': 'ExprName', 'member': 'grpc_sync_error_handler', 'name': 'R'}], 'implicit': True}] | None = None, response_factory: GrpcUnaryErrorResponseFactory[R] | None = None) -> Callable[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprList', 'elements': [{'cls': 'ExprSubscript', 'left': {'cls': 'ExprName', 'member': 'grpc_sync_error_handler', 'name': 'Callable'}, 'slice': {'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': 'grpc_sync_error_handler', 'name': 'P'}, {'cls': 'ExprName', 'member': 'grpc_sync_error_handler', 'name': 'R'}], 'implicit': True}}]}, {'cls': 'ExprSubscript', 'left': {'cls': 'ExprName', 'member': 'grpc_sync_error_handler', 'name': 'Callable'}, 'slice': {'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': 'grpc_sync_error_handler', 'name': 'P'}, {'cls': 'ExprBinOp', 'left': {'cls': 'ExprName', 'member': 'grpc_sync_error_handler', 'name': 'R'}, 'operator': '|', 'right': 'None'}], 'implicit': True}}], 'implicit': True}] | Callable[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': 'grpc_sync_error_handler', 'name': 'P'}, {'cls': 'ExprBinOp', 'left': {'cls': 'ExprName', 'member': 'grpc_sync_error_handler', 'name': 'R'}, 'operator': '|', 'right': 'None'}], 'implicit': True}]
```

Decorator for synchronous unary gRPC service methods to handle exceptions cleanly.

## `contextunity.core.grpc_metadata`

Path: `packages/core/src/contextunity/core/grpc_metadata.py`

gRPC invocation metadata normalization (L0 wire boundary).

### Class `GrpcInvocationContext`

```python
class GrpcInvocationContext
```

Minimal gRPC context surface for reading ``invocation_metadata``.

### Function `extract_bearer_token`

```python
extract_bearer_token(context: GrpcInvocationContext) -> str
```

Return the Bearer token string from ``authorization`` metadata, or ``""``.

### Function `invocation_metadata_as_dict`

```python
invocation_metadata_as_dict(raw_metadata: object) -> dict[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': 'invocation_metadata_as_dict', 'name': 'str'}, {'cls': 'ExprBinOp', 'left': {'cls': 'ExprName', 'member': 'invocation_metadata_as_dict', 'name': 'str'}, 'operator': '|', 'right': {'cls': 'ExprName', 'member': 'invocation_metadata_as_dict', 'name': 'bytes'}}], 'implicit': True}]
```

Normalize gRPC invocation metadata to a string-keyed mapping.

### Function `invocation_metadata_from_context`

```python
invocation_metadata_from_context(context: GrpcInvocationContext) -> dict[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': 'invocation_metadata_from_context', 'name': 'str'}, {'cls': 'ExprBinOp', 'left': {'cls': 'ExprName', 'member': 'invocation_metadata_from_context', 'name': 'str'}, 'operator': '|', 'right': {'cls': 'ExprName', 'member': 'invocation_metadata_from_context', 'name': 'bytes'}}], 'implicit': True}]
```

Read and normalize ``context.invocation_metadata()``.

## `contextunity.core.grpc_metadata.GrpcInvocationContext`

Path: `packages/core/src/contextunity/core/grpc_metadata.py`

### Function `invocation_metadata`

```python
invocation_metadata() -> object
```

## `contextunity.core.grpc_utils`

Path: `packages/core/src/contextunity/core/grpc_utils.py`

TLS-aware gRPC channel and server credential factories.

### Function `bind_server_port`

```python
bind_server_port(server, port: int | str, service_name: str = 'service', host: str = '0.0.0.0', instance_name: str = '', config: SharedConfig | None = None) -> None
```

Bind gRPC server to port with TLS if configured, log security status.

### Function `create_channel`

```python
create_channel(target: str, config: SharedConfig | None = None)
```

Create an async gRPC channel — TLS if configured, insecure otherwise.

### Function `create_channel_sync`

```python
create_channel_sync(target: str, config: SharedConfig | None = None)
```

Create a synchronous gRPC channel, applying TLS credentials if configured.

### Function `create_server_credentials`

```python
create_server_credentials(config: SharedConfig | None = None) -> | None
```

Create gRPC server TLS credentials based on current configuration.

### Function `graceful_shutdown`

```python
graceful_shutdown(server, service_name: str = 'service', heartbeat_task: [None] | None = None, before_stop: AsyncShutdownHook | None = None, grace: float = 2) -> None
```

Wait for SIGINT/SIGTERM, then gracefully stop the gRPC server.

### Function `start_grpc_server`

```python
start_grpc_server(server, service_type: str, port: int | str, host: str = '', instance_name: str = '', tenants: list[str] | None = None, redis_url: str | None = None, config: SharedConfig | None = None)
```

Bind port, start server, register in Redis for discovery.

### Function `tls_enabled`

```python
tls_enabled(config: SharedConfig | None = None) -> bool
```

Check if TLS transport is enabled in the provided/effective configuration.

## `contextunity.core.logging`

Path: `packages/core/src/contextunity/core/logging.py`

Centralized logging utilities for ContextUnity services.

### Class `ContextUnitFormatter`

```python
class ContextUnitFormatter
```

Custom formatter that includes trace_id and structured JSON output.

### Class `ContextUnitLoggerAdapter`

```python
class ContextUnitLoggerAdapter
```

Logger adapter that automatically adds trace_id and unit_id to log records.

### Function `get_contextunit_logger`

```python
get_contextunit_logger(name: str | None = None, trace_id: UUID | str | None = None, unit_id: UUID | str | None = None) -> ContextUnitLoggerAdapter
```

### Function `redact_secrets`

```python
redact_secrets(text: str, replacement: str = '[REDACTED]') -> str
```

Redact secret patterns from text.

### Function `safe_log_value`

```python
safe_log_value(value: object, limit: int = 240, redact: bool = True) -> str
```

Create a safe log value with preview and optional redaction.

### Function `safe_preview`

```python
safe_preview(value: object, limit: int = 240) -> str
```

Create a safe, length-bounded preview of a value for logging.

### Function `setup_logging`

```python
setup_logging(config: SharedConfig | None = None, json_format: bool | None = None, redact_secrets: bool = True, service_name: str | None = None) -> None
```

## `contextunity.core.logging.ContextUnitFormatter`

Path: `packages/core/src/contextunity/core/logging.py`

### Function `format`

```python
format(record) -> str
```

## `contextunity.core.logging.ContextUnitLoggerAdapter`

Path: `packages/core/src/contextunity/core/logging.py`

### Function `error_exc`

```python
error_exc(msg: str, args: object = (), exc: BaseException | None = None) -> None
```

### Function `process`

```python
process(msg: object, kwargs: MutableMapping[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': 'process', 'name': 'str'}, {'cls': 'ExprName', 'member': 'process', 'name': 'object'}], 'implicit': True}]) -> tuple[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': 'process', 'name': 'object'}, {'cls': 'ExprSubscript', 'left': {'cls': 'ExprName', 'member': 'process', 'name': 'MutableMapping'}, 'slice': {'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': 'process', 'name': 'str'}, {'cls': 'ExprName', 'member': 'process', 'name': 'object'}], 'implicit': True}}], 'implicit': True}]
```

## `contextunity.core.manifest`

Path: `packages/core/src/contextunity/core/manifest/__init__.py`

Project manifest parsing, validation, and artifact generation.

## `contextunity.core.manifest.bundle_hash`

Path: `packages/core/src/contextunity/core/manifest/bundle_hash.py`

Deterministic hash for router registration bundle idempotency.

### Function `compute_registration_bundle_hash`

```python
compute_registration_bundle_hash(bundle: dict[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': 'compute_registration_bundle_hash', 'name': 'str'}, {'cls': 'ExprName', 'member': 'compute_registration_bundle_hash', 'name': 'object'}], 'implicit': True}]) -> str
```

Compute a stable SHA-256 hash of a registration bundle.

## `contextunity.core.manifest.generators`

Path: `packages/core/src/contextunity/core/manifest/generators.py`

ContextUnity Manifest — ArtifactGenerator.

### Class `ArtifactGenerator`

```python
class ArtifactGenerator
```

Compiles a ContextUnityProject manifest into service-specific bundles.

## `contextunity.core.manifest.generators.ArtifactGenerator`

Path: `packages/core/src/contextunity/core/manifest/generators.py`

### Function `generate_router_registration_bundle`

```python
generate_router_registration_bundle(resolved_secrets: dict[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': 'generate_router_registration_bundle', 'name': 'str'}, {'cls': 'ExprName', 'member': 'generate_router_registration_bundle', 'name': 'str'}], 'implicit': True}] | None = None) -> RouterRegistrationBundle
```

Create the Router registration bundle.

### Function `generate_worker_bindings`

```python
generate_worker_bindings() -> WorkerBindingsBundle
```

Create Worker schedule/workflow bindings.

## `contextunity.core.manifest.helpers`

Path: `packages/core/src/contextunity/core/manifest/helpers.py`

Shared helpers for manifest parsing.

### Function `parse_tool_ref`

```python
parse_tool_ref(value: str) -> tuple[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': 'parse_tool_ref', 'name': 'str'}, {'cls': 'ExprName', 'member': 'parse_tool_ref', 'name': 'str'}], 'implicit': True}]
```

Parse a tool reference into (namespace, name).

### Function `validate_graph_source_shape`

```python
validate_graph_source_shape(has_inline: bool, has_template: bool, has_builtin: bool, template: str | None = None, overrides: Mapping[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': 'validate_graph_source_shape', 'name': 'str'}, {'cls': 'ExprName', 'member': 'validate_graph_source_shape', 'name': 'object'}], 'implicit': True}] | None = None, nodes: Sequence[object] | None = None, edges: Sequence[object] | None = None, label: str = 'graph') -> None
```

Validate that a graph definition has exactly one source.

## `contextunity.core.manifest.models`

Path: `packages/core/src/contextunity/core/manifest/models.py`

ContextUnity Project Manifest Models.

### Class `BrainEmbedding`

```python
class BrainEmbedding
```

Specifies the embedding model configuration for the Brain service.

### Class `BrainSection`

```python
class BrainSection
```

Configuration for the Brain vector storage and knowledge graph service.

### Class `BrainStoragePolicy`

```python
class BrainStoragePolicy
```

Defines the retention and storage rules for the Brain service.

### Class `CommerceConnector`

```python
class CommerceConnector
```

Defines an integration endpoint for a specific commerce supplier or system.

### Class `CommerceSection`

```python
class CommerceSection
```

Configuration for commerce-specific integrations, suppliers, and sync flows.

### Class `CommerceSyncFlow`

```python
class CommerceSyncFlow
```

Defines the directionality and policy of a data synchronization flow.

### Class `ContextUnityMigrationOverlay`

```python
class ContextUnityMigrationOverlay
```

Migration overlay declaring temporary integration debt.

### Class `ContextUnityProject`

```python
class ContextUnityProject
```

v1alpha Target Schema for stable Canonical ContextUnity project integration.

### Class `IntegrationDocs`

```python
class IntegrationDocs
```

Specifies documentation integration generation paths.

### Class `IntegrationEnv`

```python
class IntegrationEnv
```

Specifies environment variable integration output paths.

### Class `IntegrationRegistration`

```python
class IntegrationRegistration
```

Specifies how a project registers with the ContextUnity ecosystem.

### Class `IntegrationSection`

```python
class IntegrationSection
```

Configuration for CLI integration hooks and manifest generation.

### Class `IntegrationTasks`

```python
class IntegrationTasks
```

Specifies task runner integration configuration.

### Class `IntegrationTesting`

```python
class IntegrationTesting
```

Specifies testing and validation overrides for integration scripts.

### Class `ManifestModel`

```python
class ManifestModel
```

Base Pydantic model for manifest schema sections.

### Class `ObservabilitySection`

```python
class ObservabilitySection
```

Defines health and readiness checks for the project infrastructure.

### Class `OverlayAcceptance`

```python
class OverlayAcceptance
```

Criteria defining the successful completion of the entire migration overlay.

### Class `OverlayAsIs`

```python
class OverlayAsIs
```

Current state baseline configuration describing legacy integration patterns.

### Class `OverlayGap`

```python
class OverlayGap
```

Defines a specific technical gap or debt item preventing canonical integration.

### Class `OverlayMigrationPath`

```python
class OverlayMigrationPath
```

A sequence of phases defining the roadmap to reach target integration.

### Class `OverlayPhase`

```python
class OverlayPhase
```

A discrete phase within the migration path to address one or more gaps.

### Class `OverlayProject`

```python
class OverlayProject
```

Target project reference for a migration overlay.

### Class `ProjectOwnership`

```python
class ProjectOwnership
```

Defines the code repository and team ownership for the project.

### Class `ProjectSection`

```python
class ProjectSection
```

Core identity and ownership configuration for a ContextUnity project.

### Class `RouterRegistrationBundle`

```python
class RouterRegistrationBundle
```

Compiled router registration bundle from ``ArtifactGenerator.generate_router_registration_bundle``.

### Class `SecretGroup`

```python
class SecretGroup
```

Env keys listed for bootstrap resolution (read from ``os.environ``, optionally synced to Shield).

### Class `ServiceEnablement`

```python
class ServiceEnablement
```

Flags for whether a specific ContextUnity service is enabled.

### Class `ServicesSection`

```python
class ServicesSection
```

Configuration indicating which mesh platform services this project uses.

### Class `ShieldSection`

```python
class ShieldSection
```

Configuration for the Shield service, including compliance and security modes.

### Class `WorkerBindingsBundle`

```python
class WorkerBindingsBundle
```

Compiled worker runtime bundle from ``ArtifactGenerator.generate_worker_bindings``.

_Module has 4 more public symbols; see JSON index for the complete list._

## `contextunity.core.manifest.models.ContextUnityMigrationOverlay`

Path: `packages/core/src/contextunity/core/manifest/models.py`

### Function `enforce_gap_coverage_for_bridges`

```python
enforce_gap_coverage_for_bridges() -> Self
```

Enforce matrix coverage: Every legacy bridge set to True must have an

## `contextunity.core.manifest.models.ContextUnityProject`

Path: `packages/core/src/contextunity/core/manifest/models.py`

### Function `enforce_service_presences`

```python
enforce_service_presences() -> Self
```

Ensure that if a service is marked as enabled in the services section, its corresponding config section is present.

## `contextunity.core.manifest.models.WorkerSection`

Path: `packages/core/src/contextunity/core/manifest/models.py`

### Function `validate_worker_modes`

```python
validate_worker_modes() -> Self
```

Validate that the declared worker mode aligns with the provided workflows and execution policies.

## `contextunity.core.manifest.router`

Path: `packages/core/src/contextunity/core/manifest/router.py`

Router section models for ContextUnity project manifests.

### Class `ModelsEmbeddingsPolicy`

```python
class ModelsEmbeddingsPolicy
```

Embeddings model selection policy.

### Class `ModelsLLMPolicy`

```python
class ModelsLLMPolicy
```

LLM model selection policy.

### Class `ModelsPolicy`

```python
class ModelsPolicy
```

Per-type model selection policy.

### Class `RetryPolicy`

```python
class RetryPolicy
```

Retry policy for model generation.

### Class `RouterEdge`

```python
class RouterEdge
```

Configuration for a routing edge between nodes in a Router graph.

### Class `RouterGraph`

```python
class RouterGraph
```

Configuration for a complete Router execution graph.

### Class `RouterLangfusePolicy`

```python
class RouterLangfusePolicy
```

Langfuse observability toggle and secret refs.

### Class `RouterManifestModel`

```python
class RouterManifestModel
```

### Class `RouterNode`

```python
class RouterNode
```

Configuration for an individual node within a Router graph.

### Class `RouterNodeMeta`

```python
class RouterNodeMeta
```

Optional resolver metadata for tool-bound nodes.

### Class `RouterPolicy`

```python
class RouterPolicy
```

Global execution policies for the Router, including allowed tools and model selection.

### Class `RouterSection`

```python
class RouterSection
```

The root configuration section for the Router service.

### Class `RouterStrictModel`

```python
class RouterStrictModel
```

### Class `ToolkitOverride`

```python
class ToolkitOverride
```

Per-tool config override within a toolkit reference.

### Class `ToolkitRef`

```python
class ToolkitRef
```

Reference to a FederatedToolkit class with optional overrides.

## `contextunity.core.manifest.router.ModelsEmbeddingsPolicy`

Path: `packages/core/src/contextunity/core/manifest/router.py`

### Function `val_default`

```python
val_default(cls, value: str) -> str
```

Validate that the default embeddings model is provider-qualified.

## `contextunity.core.manifest.router.ModelsLLMPolicy`

Path: `packages/core/src/contextunity/core/manifest/router.py`

### Function `val_default`

```python
val_default(cls, value: str) -> str
```

Validate that the default model is provider-qualified.

### Function `val_fallback`

```python
val_fallback(cls, value: list[str] | None) -> list[str] | None
```

Validate that all fallback models are provider-qualified.

### Function `validate_fallback_refs_length`

```python
validate_fallback_refs_length() -> Self
```

Ensure fallback and fallback_secret_refs have the same length if both are provided.

## `contextunity.core.manifest.router.RetryPolicy`

Path: `packages/core/src/contextunity/core/manifest/router.py`

### Function `validate_delay_bounds`

```python
validate_delay_bounds() -> Self
```

Ensure max_delay_ms is greater than or equal to base_delay_ms.

## `contextunity.core.manifest.router.RouterEdge`

Path: `packages/core/src/contextunity/core/manifest/router.py`

### Function `validate_edge`

```python
validate_edge() -> Self
```

Validate that the edge has a valid destination or condition.

## `contextunity.core.manifest.router.RouterGraph`

Path: `packages/core/src/contextunity/core/manifest/router.py`

### Function `validate_graph`

```python
validate_graph() -> Self
```

Validate the structural shape and source configuration of the graph.

## `contextunity.core.manifest.router.RouterNode`

Path: `packages/core/src/contextunity/core/manifest/router.py`

### Function `infer_node_type`

```python
infer_node_type() -> Self
```

Infer node type when omitted in manifest for better DX.

### Function `validate_tool_binding`

```python
validate_tool_binding(cls, v: str | list[str] | None) -> str | list[str] | None
```

Validate tool_binding format.

### Function `validate_tool_refs`

```python
validate_tool_refs(cls, v: list[str] | None) -> list[str] | None
```

Validate tool ref format: required namespace prefix + identifier.

## `contextunity.core.manifest.router.RouterPolicy`

Path: `packages/core/src/contextunity/core/manifest/router.py`

### Function `check_models_policy_mutually_exclusive`

```python
check_models_policy_mutually_exclusive() -> Self
```

Ensure only one of models_ref or models is specified.

## `contextunity.core.manifest.router.RouterSection`

Path: `packages/core/src/contextunity/core/manifest/router.py`

### Function `auto_populate_graph_ids`

```python
auto_populate_graph_ids() -> Self
```

Auto-set RouterGraph.id from its map key if omitted.

## `contextunity.core.manifest.tenants`

Path: `packages/core/src/contextunity/core/manifest/tenants.py`

Project tenant scope resolution for registration and execution.

### Function `apply_allowed_tenants_to_bundle`

```python
apply_allowed_tenants_to_bundle(bundle: RouterRegistrationBundle, project: ProjectSection) -> None
```

Populate ``allowed_tenants`` on a compiled bundle and drop legacy ``tenant_id``.

### Function `parse_allowed_tenants_field`

```python
parse_allowed_tenants_field(raw: object) -> list[str] | None
```

Parse a manifest ``allowed_tenants`` list, ignoring empty entries.

### Function `require_token_covers_allowed_tenants`

```python
require_token_covers_allowed_tenants(caller: object, allowed_tenants: list[str], project_id: str) -> None
```

Require registration caller token scope to cover the full project tenant set.

### Function `resolve_bundle_allowed_tenants`

```python
resolve_bundle_allowed_tenants(bundle: dict[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': 'resolve_bundle_allowed_tenants', 'name': 'str'}, {'cls': 'ExprName', 'member': 'resolve_bundle_allowed_tenants', 'name': 'object'}], 'implicit': True}]) -> list[str]
```

Resolve allowed tenants from a registration bundle payload.

### Function `resolve_effective_allowed_tenants`

```python
resolve_effective_allowed_tenants(project_tenants: list[str], graph_tenants: list[str] | None = None, node_tenants: list[str] | None = None, token_tenants: tuple[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': 'resolve_effective_allowed_tenants', 'name': 'str'}, '...'], 'implicit': True}] | None = None, token_is_admin: bool = False) -> tuple[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': 'resolve_effective_allowed_tenants', 'name': 'str'}, '...'], 'implicit': True}]
```

Resolve execution tenant scope: project → graph → node → token intersection.

### Function `resolve_project_allowed_tenants`

```python
resolve_project_allowed_tenants(project: ProjectSection) -> list[str]
```

Return explicit allowed tenants for a project manifest section.

### Function `validate_tenant_subset`

```python
validate_tenant_subset(narrower: list[str], project_scope: list[str], context: str) -> None
```

Validate that *narrower* tenants are declared within *project_scope*.

## `contextunity.core.narrowing`

Path: `packages/core/src/contextunity/core/narrowing.py`

Value-level narrowing helpers (L1 → L2) for arbitrary ``object`` values.

### Function `as_float`

```python
as_float(value: object, default: float = 0.0) -> float
```

### Function `as_int`

```python
as_int(value: object, default: int = 0) -> int
```

### Function `as_json_dict`

```python
as_json_dict(value: object) -> JsonDict
```

### Function `as_json_dict_list`

```python
as_json_dict_list(value: object) -> list[JsonDict]
```

### Function `as_json_dict_map`

```python
as_json_dict_map(value: object) -> dict[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': 'as_json_dict_map', 'name': 'str'}, {'cls': 'ExprName', 'member': 'as_json_dict_map', 'name': 'JsonDict'}], 'implicit': True}]
```

### Function `as_str`

```python
as_str(value: object, default: str = '') -> str
```

### Function `as_str_list`

```python
as_str_list(value: object) -> list[str]
```

### Function `await_object`

```python
await_object(value: object) -> object
```

Await when *value* is awaitable; otherwise return it unchanged.

### Function `is_heterogeneous_tuple`

```python
is_heterogeneous_tuple(value: object) -> TypeGuard[tuple[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': 'is_heterogeneous_tuple', 'name': 'object'}, '...'], 'implicit': True}]]
```

### Function `json_dict_list_as_json`

```python
json_dict_list_as_json(values: list[JsonDict]) -> list[JsonValue]
```

### Function `object_attr`

```python
object_attr(obj: object, name: str) -> object
```

Read an attribute without propagating ``getattr``'s ``Any``.

### Function `optional_str_field`

```python
optional_str_field(value: object, key: str) -> str | None
```

Return ``value[key]`` as ``str`` when ``value`` is a JSON dict.

### Function `related_name`

```python
related_name(parent: object, field: str) -> str
```

Read ``parent.field.name`` for optional Django FK/M2O relations.

### Function `str_list_as_json`

```python
str_list_as_json(values: list[str]) -> list[JsonValue]
```

### Function `tuple_item_at`

```python
tuple_item_at(value: object, index: int, default: object = '') -> object
```

Read a tuple index without propagating ``Unknown`` from heterogeneous tuples.

### Function `tuple_len`

```python
tuple_len(value: object) -> int
```

Return tuple length for heterogeneous tuple objects at service boundaries.

## `contextunity.core.operator_auth`

Path: `packages/core/src/contextunity/core/operator_auth.py`

Local operator token mint — single HMAC path for CLI, Forge, and MCP.

### Function `mint_local_operator_token`

```python
mint_local_operator_token(project_id: str, project_secret: str, allowed_tenants: tuple[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': 'mint_local_operator_token', 'name': 'str'}, '...'], 'implicit': True}] | None = None, ttl_s: float | None = None, agent_id: str = 'local:operator', user_id: str = 'local-operator') -> tuple[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': 'mint_local_operator_token', 'name': 'str'}, {'cls': 'ExprName', 'member': 'mint_local_operator_token', 'name': 'ContextToken'}, {'cls': 'ExprName', 'member': 'mint_local_operator_token', 'name': 'float'}], 'implicit': True}]
```

Mint a local HMAC operator token.

## `contextunity.core.operator_credentials`

Path: `packages/core/src/contextunity/core/operator_credentials.py`

Operator credential store — shared by CLI and Forge (local platform).

### Class `CredentialProfile`

```python
class CredentialProfile
```

### Class `CredentialsFile`

```python
class CredentialsFile
```

### Function `brain_url_is_local`

```python
brain_url_is_local(brain_url: str) -> bool
```

### Function `clear_profile`

```python
clear_profile(profile: str | None = None, fallback_dirs: Sequence[Path] | None = None) -> bool
```

### Function `credential_is_expired`

```python
credential_is_expired(profile: CredentialProfile, now: float | None = None) -> bool
```

### Function `credential_target`

```python
credential_target(profile: CredentialProfile) -> str
```

### Function `has_active_local_operator_credentials`

```python
has_active_local_operator_credentials(profile: str | None = None, fallback_dirs: Sequence[Path] | None = None) -> bool
```

### Function `is_local_credential_kind`

```python
is_local_credential_kind(kind: str) -> bool
```

### Function `is_loopback_host`

```python
is_loopback_host(host: str) -> bool
```

### Function `is_remote_credential_kind`

```python
is_remote_credential_kind(kind: str) -> bool
```

### Function `list_profiles`

```python
list_profiles(fallback_dirs: Sequence[Path] | None = None) -> tuple[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': 'list_profiles', 'name': 'str'}, '...'], 'implicit': True}]
```

### Function `load_credentials`

```python
load_credentials(fallback_dirs: Sequence[Path] | None = None) -> CredentialsFile | None
```

### Function `load_profile`

```python
load_profile(profile: str | None = None, fallback_dirs: Sequence[Path] | None = None) -> CredentialProfile | None
```

### Function `load_profile_token`

```python
load_profile_token(profile: str | None = None, fallback_dirs: Sequence[Path] | None = None) -> str | None
```

### Function `normalize_service_url`

```python
normalize_service_url(url: str) -> str
```

Normalize host:port for credential audience matching.

### Function `save_profile`

```python
save_profile(profile_name: str, profile: CredentialProfile, fallback_dirs: Sequence[Path] | None = None) -> None
```

## `contextunity.core.parsing`

Path: `packages/core/src/contextunity/core/parsing.py`

JSON/YAML external boundary for ContextUnity core.

### Function `json_dumps`

```python
json_dumps(value: object, sort_keys: bool = False, ensure_ascii: bool = True, indent: int | None = None, default: Callable[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprList', 'elements': [{'cls': 'ExprName', 'member': 'json_dumps', 'name': 'object'}]}, {'cls': 'ExprName', 'member': 'json_dumps', 'name': 'object'}], 'implicit': True}] | None = None) -> str
```

Serialize a Python object to a JSON string.

### Function `json_loads`

```python
json_loads(raw: bytes | str) -> WireValue
```

Parse JSON text into an untyped wire value tree.

### Function `yaml_load`

```python
yaml_load(stream: TextIO) -> WireValue
```

Parse YAML stream into an untyped wire value tree.

## `contextunity.core.permissions`

Path: `packages/core/src/contextunity/core/permissions/__init__.py`

Canonical permission registry and access tier profiles for ContextUnity.

## `contextunity.core.permissions.access`

Path: `packages/core/src/contextunity/core/permissions/access.py`

Access-check helpers for tools, graphs, and registration.

### Function `check_tool_scope`

```python
check_tool_scope(permissions: tuple[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': 'check_tool_scope', 'name': 'str'}, '...'], 'implicit': True}] | list[str], tool_name: str, scope: str, policy: ToolPolicy | None = None) -> str
```

Combined authorization + policy check for a tool operation.

### Function `extract_tool_names`

```python
extract_tool_names(permissions: tuple[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': 'extract_tool_names', 'name': 'str'}, '...'], 'implicit': True}] | list[str]) -> frozenset[str]
```

Extract concrete tool names from a permission set.

### Function `has_graph_access`

```python
has_graph_access(permissions: tuple[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': 'has_graph_access', 'name': 'str'}, '...'], 'implicit': True}] | list[str], graph_name: str) -> bool
```

Check if a permission set grants access to a specific graph.

### Function `has_introspection_access`

```python
has_introspection_access(permissions: tuple[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': 'has_introspection_access', 'name': 'str'}, '...'], 'implicit': True}] | list[str], project_id: str) -> bool
```

Check if a permission set grants manifest introspection for *project_id*.

### Function `has_registration_access`

```python
has_registration_access(permissions: tuple[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': 'has_registration_access', 'name': 'str'}, '...'], 'implicit': True}] | list[str], project_id: str) -> bool
```

Check if a permission set grants tool registration for project_id.

### Function `has_tool_access`

```python
has_tool_access(permissions: tuple[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': 'has_tool_access', 'name': 'str'}, '...'], 'implicit': True}] | list[str], tool_name: str) -> bool
```

Check if a permission set grants access to a specific tool.

### Function `has_tool_scope_access`

```python
has_tool_scope_access(permissions: tuple[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': 'has_tool_scope_access', 'name': 'str'}, '...'], 'implicit': True}] | list[str], tool_name: str, scope: str) -> bool
```

Check if a permission set grants access to a tool at a specific scope.

## `contextunity.core.permissions.constants`

Path: `packages/core/src/contextunity/core/permissions/constants.py`

Permission constants and namespace tiers for ContextUnity.

### Class `Permissions`

```python
class Permissions
```

Canonical permission constants for ContextUnity.

### Class `UserNamespace`

```python
class UserNamespace
```

Access tier within a tenant.

## `contextunity.core.permissions.constants.Permissions`

Path: `packages/core/src/contextunity/core/permissions/constants.py`

### Function `graph`

```python
graph(name: str) -> str
```

Build a permission string for a specific graph by name.

### Function `introspect`

```python
introspect(project_id: str) -> str
```

Build a project-specific manifest introspection permission.

### Function `register`

```python
register(project_id: str) -> str
```

Build a project-specific registration permission.

### Function `service`

```python
service(domain: str, action: str) -> str
```

Build a permission string from domain and action.

### Function `tool`

```python
tool(name: str, scope: str | None = None) -> str
```

Build a permission string for a specific tool, optionally scoped.

## `contextunity.core.permissions.inheritance`

Path: `packages/core/src/contextunity/core/permissions/inheritance.py`

Permission inheritance, expansion, and access-tier profiles.

### Function `expand_permissions`

```python
expand_permissions(permissions: tuple[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': 'expand_permissions', 'name': 'str'}, '...'], 'implicit': True}] | list[str]) -> tuple[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': 'expand_permissions', 'name': 'str'}, '...'], 'implicit': True}]
```

Expand permissions by resolving inheritance.

## `contextunity.core.permissions.policy`

Path: `packages/core/src/contextunity/core/permissions/policy.py`

Tool scope and policy system for fine-grained tool access control.

### Class `ToolPolicy`

```python
class ToolPolicy
```

Defines risk classification per scope for a tool.

### Class `ToolRisk`

```python
class ToolRisk
```

Risk classification for a tool operation.

### Class `ToolScope`

```python
class ToolScope
```

Operation scope within a tool.

## `contextunity.core.permissions.policy.ToolPolicy`

Path: `packages/core/src/contextunity/core/permissions/policy.py`

### Function `risk_for_scope`

```python
risk_for_scope(scope: str) -> str
```

Get risk level for a given scope.

## `contextunity.core.permissions.validation`

Path: `packages/core/src/contextunity/core/permissions/validation.py`

Shared validation logic for capability-based permissions.

### Function `validate_attenuation_permissions`

```python
validate_attenuation_permissions(parent_permissions: Iterable[str], requested_permissions: Sequence[str] | None) -> tuple[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': 'validate_attenuation_permissions', 'name': 'str'}, '...'], 'implicit': True}]
```

Validates that requested_permissions do not exceed parent_permissions.

### Function `validate_attenuation_tenants`

```python
validate_attenuation_tenants(parent_tenants: Iterable[str], requested_tenants: Sequence[str] | None, parent_is_admin: bool = False) -> tuple[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': 'validate_attenuation_tenants', 'name': 'str'}, '...'], 'implicit': True}]
```

Validate tenant narrowing for delegated/attenuated tokens.

## `contextunity.core.sdk`

Path: `packages/core/src/contextunity/core/sdk/__init__.py`

ContextUnit SDK - Core data structures and clients for ContextUnity protocol.

## `contextunity.core.sdk.bootstrap`

Path: `packages/core/src/contextunity/core/sdk/bootstrap/__init__.py`

ContextUnity SDK — Project Bootstrap.

## `contextunity.core.sdk.bootstrap.api`

Path: `packages/core/src/contextunity/core/sdk/bootstrap/api.py`

SDK bootstrap entry point — ``register_and_start()``.

### Function `register_and_start`

```python
register_and_start(config: ProjectBootstrapConfig | None = None, prompt_map: PromptMap | None = None, tool_handler: ToolHandler | None = None, background: bool = True, graceful_fallback: bool = True, manifest_path: str = '', router_url: str = '', project_id: str = '') -> | None
```

Register project manifest with Router and start BiDi stream executor.

## `contextunity.core.sdk.bootstrap.client`

Path: `packages/core/src/contextunity/core/sdk/bootstrap/client.py`

gRPC transport for SDK bootstrap.

### Function `do_register`

```python
do_register(router_url: str, project_id: str, payload: ToolPayload, backend: AuthBackend | None) -> tuple[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': 'do_register', 'name': 'str'}, {'cls': 'ExprName', 'member': 'do_register', 'name': 'str'}], 'implicit': True}]
```

Send RegisterManifest gRPC request to Router.

### Function `put_secrets_to_shield`

```python
put_secrets_to_shield(project_id: str, secrets: dict[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': 'put_secrets_to_shield', 'name': 'str'}, {'cls': 'ExprName', 'member': 'put_secrets_to_shield', 'name': 'str'}], 'implicit': True}], shield_url: str, backend: AuthBackend | None) -> list[str]
```

Send API keys to Shield via PutSecret gRPC requests.

### Function `register_schedules`

```python
register_schedules(project_id: str, schedules: list[dict[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': 'register_schedules', 'name': 'str'}, {'cls': 'ExprName', 'member': 'register_schedules', 'name': 'WireValue'}], 'implicit': True}]], backend: AuthBackend | None) -> int
```

Sync project schedules to the contextunity.worker service.

## `contextunity.core.sdk.bootstrap.helpers`

Path: `packages/core/src/contextunity/core/sdk/bootstrap/helpers.py`

ContextUnity SDK — Bootstrap Convenience Wrappers.

### Function `bootstrap_django`

```python
bootstrap_django(prompts: PromptMap | None = None, manifest_path: str = '') -> None
```

Bootstrap ContextUnity from a Django ``AppConfig.ready()`` call.

### Function `bootstrap_standalone`

```python
bootstrap_standalone(prompts: PromptMap | None = None, manifest_path: str = '', background: bool = True) -> None
```

Bootstrap ContextUnity for a standalone (non-Django) service.

## `contextunity.core.sdk.bootstrap.loop`

Path: `packages/core/src/contextunity/core/sdk/bootstrap/loop.py`

Retry-resilient bootstrap orchestration loop.

### Function `bootstrap_loop`

```python
bootstrap_loop(router_url: str, project_id: str, payload: ToolPayload, tool_names: list[str], tool_handler: ToolHandler | None, resolved_secrets: dict[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': 'bootstrap_loop', 'name': 'str'}, {'cls': 'ExprName', 'member': 'bootstrap_loop', 'name': 'str'}], 'implicit': True}] | None = None, shield_enabled: bool = False, shield_url: str = '', backend: AuthBackend | None = None) -> None
```

Main bootstrap loop: [Shield token] → [Shield sync] → register → stream loop.

## `contextunity.core.sdk.bootstrap.manifest`

Path: `packages/core/src/contextunity/core/sdk/bootstrap/manifest.py`

Manifest loading, prompt resolution, and integrity signing.

### Function `auto_resolve_prompt_refs`

```python
auto_resolve_prompt_refs(manifest_dict: JsonDict, manifest_path: str) -> dict[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': 'auto_resolve_prompt_refs', 'name': 'str'}, {'cls': 'ExprBinOp', 'left': {'cls': 'ExprName', 'member': 'auto_resolve_prompt_refs', 'name': 'str'}, 'operator': '|', 'right': {'cls': 'ExprName', 'member': 'auto_resolve_prompt_refs', 'name': 'JsonDict'}}], 'implicit': True}]
```

Auto-resolve prompt_ref values from Python modules or YAML files.

### Function `load_manifest`

```python
load_manifest(manifest_path: str) -> JsonDict | None
```

Load and return manifest dict from YAML file.

### Function `resolve_prompt_refs`

```python
resolve_prompt_refs(manifest_dict: JsonDict, prompt_map: PromptMap) -> None
```

Resolve prompt_ref and config refs in-place inside the manifest dict.

### Function `sign_prompt_integrity`

```python
sign_prompt_integrity(manifest_dict: JsonDict, project_id: str) -> None
```

Sign resolved prompts and compute content-addressable versions.

## `contextunity.core.sdk.clients`

Path: `packages/core/src/contextunity/core/sdk/clients/__init__.py`

Type-safe gRPC client SDKs for all platform services.

## `contextunity.core.sdk.clients._base`

Path: `packages/core/src/contextunity/core/sdk/clients/_base.py`

Base service client — shared infrastructure for all ContextUnity gRPC clients.

### Class `BaseServiceClient`

```python
class BaseServiceClient
```

Shared base for all ContextUnity gRPC service clients.

## `contextunity.core.sdk.clients._base.BaseServiceClient`

Path: `packages/core/src/contextunity/core/sdk/clients/_base.py`

### Function `close`

```python
close() -> None
```

Close the underlying gRPC channel.

## `contextunity.core.sdk.clients.brain`

Path: `packages/core/src/contextunity/core/sdk/clients/brain/__init__.py`

BrainClient - SDK client for contextunity.brain service.

### Class `BrainClient`

```python
class BrainClient
```

Client for interacting with contextunity.brain using ContextUnit protocol.

## `contextunity.core.sdk.clients.brain.admin`

Path: `packages/core/src/contextunity/core/sdk/clients/brain/admin.py`

Brain Admin RPC methods — cross-tenant observability via admin:read token.

### Class `BrainAdminMixin`

```python
class BrainAdminMixin
```

Mixin with Brain Admin observability RPCs (admin:read gated at Brain).

## `contextunity.core.sdk.clients.brain.admin.BrainAdminMixin`

Path: `packages/core/src/contextunity/core/sdk/clients/brain/admin.py`

### Function `admin_get_memory_layer_stats`

```python
admin_get_memory_layer_stats(tenant_id: str | None = None, layer: str | None = None) -> JsonDict
```

Cross-tenant memory layer stats.

### Function `admin_get_system_analytics`

```python
admin_get_system_analytics(tenant_id: str | None = None, hours: int | None = None) -> JsonDict
```

Cross-tenant system analytics aggregates.

### Function `admin_get_trace_details`

```python
admin_get_trace_details(trace_id: str) -> JsonDict | None
```

Get full trace details by ID.

### Function `admin_search_traces`

```python
admin_search_traces(tenant_id: str | None = None, service: str | None = None, agent_id: str | None = None, status: str | None = None, hours: int | None = None, limit: int = 100, offset: int = 0) -> ContextUnitPayload
```

Cross-tenant trace search.

### Function `get_analytics_summary`

```python
get_analytics_summary(tenant_id: str | None = None, hours: int | None = None) -> JsonDict
```

Rich analytics summary with per-hour breakdown and token costs.

### Function `get_filter_options`

```python
get_filter_options(tenant_id: str | None = None) -> JsonDict
```

Distinct filter values from agent_traces.

### Function `get_knowledge_nodes`

```python
get_knowledge_nodes(tenant_id: str | None = None, kind: str | None = None, limit: int = 50) -> list[JsonDict]
```

List knowledge_nodes with optional tenant/kind filter.

### Function `get_related_episodes`

```python
get_related_episodes(trace_id: str) -> list[JsonDict]
```

Fetch episodic_events related to a trace.

### Function `get_session_traces`

```python
get_session_traces(session_id: str, tenant_id: str | None = None) -> list[JsonDict]
```

Fetch all traces for a session_id.

### Function `list_tenants`

```python
list_tenants() -> list[JsonDict]
```

List tenants the caller may administer.

### Function `search_episodes`

```python
search_episodes(tenant_id: str | None = None, user_id: str | None = None, session_id: str | None = None, hours: int | None = None, limit: int = 100, offset: int = 0) -> ContextUnitPayload
```

Cross-tenant episodic event search.

## `contextunity.core.sdk.clients.brain.base`

Path: `packages/core/src/contextunity/core/sdk/clients/brain/base.py`

BrainClient base - initialization and proto imports.

### Class `BrainClientBase`

```python
class BrainClientBase
```

Base class for BrainClient with gRPC connection management.

## `contextunity.core.sdk.clients.brain.commerce`

Path: `packages/core/src/contextunity/core/sdk/clients/brain/commerce.py`

Compatibility BrainClient methods for legacy Commerce RPCs.

### Class `CommerceCompatMixin`

```python
class CommerceCompatMixin
```

Deprecated Commerce-specific Brain RPC compatibility methods.

### Class `DuckDBMatchResult`

```python
class DuckDBMatchResult
```

Response from Brain ``MatchDuckDB`` for the legacy SDK method.

## `contextunity.core.sdk.clients.brain.commerce.CommerceCompatMixin`

Path: `packages/core/src/contextunity/core/sdk/clients/brain/commerce.py`

### Function `match_duckdb`

```python
match_duckdb(tenant_id: str, unmatched_url: str, canonical_url: str, leftovers_put_url: str, trace_id: str | None = None, parent_provenance: list[str] | None = None) -> DuckDBMatchResult
```

Run legacy DuckDB matching through Brain.

## `contextunity.core.sdk.clients.brain.knowledge`

Path: `packages/core/src/contextunity/core/sdk/clients/brain/knowledge.py`

Knowledge methods - search, upsert, KG relations.

### Class `KnowledgeMixin`

```python
class KnowledgeMixin
```

Mixin with core knowledge operations via gRPC.

## `contextunity.core.sdk.clients.brain.knowledge.KnowledgeMixin`

Path: `packages/core/src/contextunity/core/sdk/clients/brain/knowledge.py`

### Function `create_kg_relation`

```python
create_kg_relation(tenant_id: str, source_type: str, source_id: str, relation: str, target_type: str, target_id: str, trace_id: str | None = None, parent_provenance: list[str] | None = None) -> bool
```

Create a Knowledge Graph relation.

### Function `graph_search`

```python
graph_search(tenant_id: str, entrypoint_ids: list[str], max_hops: int = 2, allowed_relations: list[str] | None = None, max_results: int = 200, trace_id: str | None = None, parent_provenance: list[str] | None = None) -> ContextUnitPayload
```

Structural graph traversal.

### Function `search`

```python
search(tenant_id: str, query_text: str, limit: int = 5, source_types: list[str] | None = None) -> list[SearchResult]
```

Search for similar content in Brain.

### Function `upsert`

```python
upsert(tenant_id: str, content: str, source_type: str, metadata: JsonDict | None = None, doc_id: str | None = None) -> str
```

Upsert content to Brain.

## `contextunity.core.sdk.clients.brain.memory`

Path: `packages/core/src/contextunity/core/sdk/clients/brain/memory.py`

Memory methods - episodic events, user facts.

### Class `MemoryMixin`

```python
class MemoryMixin
```

Mixin with episodic and entity memory operations via gRPC.

## `contextunity.core.sdk.clients.brain.memory.MemoryMixin`

Path: `packages/core/src/contextunity/core/sdk/clients/brain/memory.py`

### Function `add_episode`

```python
add_episode(tenant_id: str, user_id: str | None = None, content: str, session_id: str | None = None, metadata: JsonDict | None = None) -> str
```

Add a conversation episode to Brain's episodic memory.

### Function `get_episode_stats`

```python
get_episode_stats(tenant_id: str = 'default') -> ContextUnitPayload
```

Get episode count and date range for a tenant.

### Function `get_old_episodes`

```python
get_old_episodes(tenant_id: str = 'default', older_than_days: int = 30, limit: int = 100) -> list[EpisodeRecord]
```

Get episodes older than N days (for distillation).

### Function `get_recent_episodes`

```python
get_recent_episodes(tenant_id: str, user_id: str, limit: int = 5) -> list[EpisodeRecord]
```

Get recent episodes for a user from Brain's episodic memory.

### Function `get_user_facts`

```python
get_user_facts(tenant_id: str, user_id: str) -> dict[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': 'get_user_facts', 'name': 'str'}, {'cls': 'ExprName', 'member': 'get_user_facts', 'name': 'JsonValue'}], 'implicit': True}]
```

Get all known facts about a user.

### Function `retention_cleanup`

```python
retention_cleanup(tenant_id: str = 'default', older_than_days: int = 30, episode_ids: list[str] | None = None) -> int
```

Delete old episodic events (retention policy).

### Function `upsert_fact`

```python
upsert_fact(tenant_id: str, user_id: str, key: str, value: object, confidence: float = 1.0, source_id: str | None = None) -> None
```

Upsert a persistent fact about a user.

## `contextunity.core.sdk.clients.brain.traces`

Path: `packages/core/src/contextunity/core/sdk/clients/brain/traces.py`

Trace methods - agent execution trace persistence.

### Class `TraceMixin`

```python
class TraceMixin
```

Mixin with agent trace operations via gRPC.

## `contextunity.core.sdk.clients.brain.traces.TraceMixin`

Path: `packages/core/src/contextunity/core/sdk/clients/brain/traces.py`

### Function `get_traces`

```python
get_traces(tenant_id: str, agent_id: str | None = None, session_id: str | None = None, limit: int = 20, since: str | None = None) -> list[TraceRecord]
```

Get agent execution traces.

### Function `log_trace`

```python
log_trace(tenant_id: str, agent_id: str, session_id: str | None = None, user_id: str | None = None, graph_name: str | None = None, tool_calls: list[ContextUnitPayload] | None = None, token_usage: JsonDict | None = None, timing_ms: int | None = None, security_flags: JsonDict | None = None, metadata: JsonDict | None = None, provenance: list[str] | None = None) -> str
```

Log an agent execution trace.

## `contextunity.core.sdk.clients.router`

Path: `packages/core/src/contextunity/core/sdk/clients/router/__init__.py`

RouterClient SDK — async gRPC client for contextunity.router.

## `contextunity.core.sdk.clients.router.async_client`

Path: `packages/core/src/contextunity/core/sdk/clients/router/async_client.py`

RouterClient — async gRPC client for contextunity.router.

### Class `RouterClient`

```python
class RouterClient
```

Async client for interacting with contextunity.router using ContextUnit protocol.

## `contextunity.core.sdk.clients.router.async_client.RouterClient`

Path: `packages/core/src/contextunity/core/sdk/clients/router/async_client.py`

### Function `execute_agent`

```python
execute_agent(graph_name: str, payload: ContextUnitPayload | None = None, metadata: JsonDict | None = None) -> ContextUnitPayload
```

Execute a LangGraph agent via Router.

### Function `execute_node`

```python
execute_node(graph_name: str, node_name: str, state: ContextUnitPayload, metadata: JsonDict | None = None) -> ContextUnitPayload
```

Execute a specific graph node via Router.

### Function `stream_agent`

```python
stream_agent(graph_name: str, payload: ContextUnitPayload | None = None, metadata: JsonDict | None = None) -> AsyncIterator[tuple[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': 'stream_agent', 'name': 'str'}, {'cls': 'ExprName', 'member': 'stream_agent', 'name': 'StreamPayload'}, {'cls': 'ExprBinOp', 'left': {'cls': 'ExprName', 'member': 'stream_agent', 'name': 'UnitMetrics'}, 'operator': '|', 'right': 'None'}], 'implicit': True}]]
```

Stream a LangGraph agent via the Router.

## `contextunity.core.sdk.clients.router.base`

Path: `packages/core/src/contextunity/core/sdk/clients/router/base.py`

Shared utilities for the Router client.

### Function `build_default_metadata`

```python
build_default_metadata() -> dict[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': 'build_default_metadata', 'name': 'str'}, {'cls': 'ExprName', 'member': 'build_default_metadata', 'name': 'str'}], 'implicit': True}]
```

Build optional graph metadata hints for Router execution.

## `contextunity.core.sdk.clients.shield`

Path: `packages/core/src/contextunity/core/sdk/clients/shield.py`

ShieldClient - SDK client for contextunity.shield service.

### Class `ShieldClient`

```python
class ShieldClient
```

Client for interacting with contextunity.shield using ContextUnit protocol.

## `contextunity.core.sdk.clients.shield.ShieldClient`

Path: `packages/core/src/contextunity/core/sdk/clients/shield.py`

### Function `decrypt`

```python
decrypt(ciphertext_b64: str) -> ContextUnitPayload
```

Decrypt ciphertext using Shield's KMS.

### Function `encrypt`

```python
encrypt(data: str, algorithm: str = 'aes-256-gcm', key_ref: str = 'default') -> ContextUnitPayload
```

Encrypt plaintext data using Shield's KMS.

### Function `get_project_public_key`

```python
get_project_public_key(project_id: str) -> ContextUnitPayload
```

Get the public key used by Shield for a given project.

### Function `get_secret`

```python
get_secret(path: str, version: int | None = None, tenant_id: str | None = None) -> ContextUnitPayload
```

Retrieve a secret from the Shield vault.

### Function `get_stats`

```python
get_stats() -> ContextUnitPayload
```

Retrieve runtime metrics and statistics from the Shield service.

### Function `issue_session_token`

```python
issue_session_token(project_id: str, required_services: dict[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': 'issue_session_token', 'name': 'str'}, {'cls': 'ExprName', 'member': 'issue_session_token', 'name': 'bool'}], 'implicit': True}] | None = None) -> ContextUnitPayload
```

Request a signed session token for cross-service authentication.

### Function `list_secrets`

```python
list_secrets(prefix: str = '', tenant_id: str | None = None) -> ContextUnitPayload
```

List secrets in the Shield vault by prefix.

### Function `put_secret`

```python
put_secret(path: str, value: str, tags: dict[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': 'put_secret', 'name': 'str'}, {'cls': 'ExprName', 'member': 'put_secret', 'name': 'str'}], 'implicit': True}] | None = None, ttl_seconds: int | None = None, tenant_id: str | None = None) -> ContextUnitPayload
```

Store a secret in the Shield vault.

### Function `rotate_project_key`

```python
rotate_project_key(project_id: str) -> ContextUnitPayload
```

Rotate the cryptographic key pair for a given project.

### Function `rotate_secret`

```python
rotate_secret(path: str, new_value: str, invalidate_previous: bool = False, tenant_id: str | None = None) -> ContextUnitPayload
```

Rotate an existing secret in the Shield vault.

### Function `scan`

```python
scan(content: str, categories: list[str] | None = None) -> ContextUnitPayload
```

Scan content for compliance violations against Shield policies.

## `contextunity.core.sdk.clients.worker`

Path: `packages/core/src/contextunity/core/sdk/clients/worker.py`

WorkerClient - SDK client for contextunity.worker service.

### Class `WorkerClient`

```python
class WorkerClient
```

Client for interacting with contextunity.worker.

## `contextunity.core.sdk.clients.worker.WorkerClient`

Path: `packages/core/src/contextunity/core/sdk/clients/worker.py`

### Function `execute_code`

```python
execute_code(code: str, language: str = 'python', timeout_seconds: int = 30, sandbox: bool = True) -> ContextUnitPayload
```

Execute source code securely via contextunity.worker.

### Function `get_task_status`

```python
get_task_status(workflow_id: str) -> ContextUnitPayload
```

Get status of a running workflow.

### Function `register_schedules`

```python
register_schedules(project_id: str, schedules: list[ContextUnitPayload], provenance: list[str] | None = None) -> ContextUnitPayload
```

Register recurring workflow schedules.

### Function `start_workflow`

```python
start_workflow(workflow_type: str, args: JsonValue | None = None, task_queue: str | None = None, timeout_seconds: int | None = None, wire: ContextUnitPayload | None = None, provenance: list[str] | None = None, trace_id: UUID | None = None, parent_unit_id: UUID | None = None) -> ContextUnitPayload
```

Start a durable workflow via Temporal/Huey.

## `contextunity.core.sdk.config`

Path: `packages/core/src/contextunity/core/sdk/config.py`

ContextUnity SDK — Project Bootstrap Configuration.

### Class `ProjectBootstrapConfig`

```python
class ProjectBootstrapConfig
```

Validated configuration for SDK bootstrap.

## `contextunity.core.sdk.config.ProjectBootstrapConfig`

Path: `packages/core/src/contextunity/core/sdk/config.py`

### Function `from_env`

```python
from_env(cls, overrides: str = {}) -> ProjectBootstrapConfig
```

Load config from os.environ with optional overrides.

### Function `get_auth_backend`

```python
get_auth_backend(shield_enabled: bool = False) -> AuthBackend
```

Get the authentication backend based on config.

### Function `resolve_secrets`

```python
resolve_secrets(manifest: ContextUnityProject) -> dict[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': 'resolve_secrets', 'name': 'str'}, {'cls': 'ExprName', 'member': 'resolve_secrets', 'name': 'str'}], 'implicit': True}]
```

Resolve API key secrets from manifest into Shield path suffixes.

### Function `validate_service_urls`

```python
validate_service_urls(manifest: ContextUnityProject) -> None
```

Validate that URLs are set for all services enabled in manifest.

## `contextunity.core.sdk.contextunit`

Path: `packages/core/src/contextunity/core/sdk/contextunit.py`

ContextUnit - The universal data contract for ContextUnity protocol.

### Class `ContextUnit`

```python
class ContextUnit
```

Core data structure for ContextUnity protocol - universal data contract.

### Class `ContextUnitProtoModule`

```python
class ContextUnitProtoModule
```

Structural contract for the generated ``contextunit_pb2`` module.

### Class `StructLike`

```python
class StructLike
```

Structural contract for protobuf Struct values.

### Class `TimestampLike`

```python
class TimestampLike
```

Structural contract for protobuf Timestamp values.

## `contextunity.core.sdk.contextunit.ContextUnit`

Path: `packages/core/src/contextunity/core/sdk/contextunit.py`

### Function `from_protobuf`

```python
from_protobuf(cls, unit_pb) -> ContextUnit
```

Convert a generated protobuf ContextUnit message back to a Pydantic ContextUnit model.

### Function `from_protobuf_bytes`

```python
from_protobuf_bytes(cls, data: bytes, pb_module: ContextUnitProtoModule) -> ContextUnit
```

Deserialize raw protobuf bytes directly to a Pydantic ContextUnit model.

### Function `to_protobuf`

```python
to_protobuf(pb_module: ContextUnitProtoModule)
```

Convert the Pydantic ContextUnit model to its generated protobuf message counterpart.

## `contextunity.core.sdk.contextunit.StructLike`

Path: `packages/core/src/contextunity/core/sdk/contextunit.py`

### Function `update`

```python
update(mapping: dict[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': 'update', 'name': 'str'}, {'cls': 'ExprName', 'member': 'update', 'name': 'StructSafe'}], 'implicit': True}]) -> None
```

## `contextunity.core.sdk.contextunit.TimestampLike`

Path: `packages/core/src/contextunity/core/sdk/contextunit.py`

### Function `FromDatetime`

```python
FromDatetime(dt: datetime) -> None
```

### Function `ToDatetime`

```python
ToDatetime() -> datetime
```

## `contextunity.core.sdk.identity`

Path: `packages/core/src/contextunity/core/sdk/identity.py`

ContextUnity SDK — Project Identity (Runtime Singleton).

### Function `get_allowed_tenants`

```python
get_allowed_tenants() -> tuple[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': 'get_allowed_tenants', 'name': 'str'}, '...'], 'implicit': True}]
```

Get cached security-scope tenants for this project.

### Function `get_project_id`

```python
get_project_id() -> str
```

Get cached project ID (from manifest ``project.id``).

### Function `get_required_services`

```python
get_required_services() -> dict[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': 'get_required_services', 'name': 'str'}, {'cls': 'ExprName', 'member': 'get_required_services', 'name': 'bool'}], 'implicit': True}]
```

Get cached required services derived from manifest.

### Function `get_tenant_id`

```python
get_tenant_id() -> str
```

Legacy helper — returns the first allowed tenant.

### Function `get_worker_bindings`

```python
get_worker_bindings() -> WorkerBindingsBundle
```

Get cached worker bindings compiled from the manifest.

### Function `reset_project_identity`

```python
reset_project_identity() -> None
```

Reset identity — for testing only.

### Function `set_project_identity`

```python
set_project_identity(project_id: str, allowed_tenants: tuple[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': 'set_project_identity', 'name': 'str'}, '...'], 'implicit': True}]) -> None
```

Cache project identity from manifest.

### Function `set_required_services`

```python
set_required_services(services: dict[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': 'set_required_services', 'name': 'str'}, {'cls': 'ExprName', 'member': 'set_required_services', 'name': 'bool'}], 'implicit': True}] | None) -> None
```

Cache enabled service flags from manifest for Shield auto-provisioning.

### Function `set_worker_bindings`

```python
set_worker_bindings(bindings: WorkerBindingsBundle | None) -> None
```

Cache compiled worker bindings from manifest bootstrap.

## `contextunity.core.sdk.interfaces`

Path: `packages/core/src/contextunity/core/sdk/interfaces.py`

Core pipeline interfaces — shared ABCs for connectors and transformers.

### Class `BaseConnector`

```python
class BaseConnector
```

Sources: produce raw data wrapped in ContextUnit envelope.

### Class `BaseTransformer`

```python
class BaseTransformer
```

Logic pipes: pure-ish transformation over ContextUnit envelope.

### Class `JsonConfigurableTransformer`

```python
class JsonConfigurableTransformer
```

Transformer whose ``configure()`` params must be a JSON object (L2).

## `contextunity.core.sdk.interfaces.BaseConnector`

Path: `packages/core/src/contextunity/core/sdk/interfaces.py`

### Function `connect`

```python
connect() -> AsyncIterator[ContextUnit]
```

Yield ContextUnits from the external data source.

## `contextunity.core.sdk.interfaces.BaseTransformer`

Path: `packages/core/src/contextunity/core/sdk/interfaces.py`

### Function `configure`

```python
configure(params: dict[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': 'configure', 'name': 'str'}, {'cls': 'ExprName', 'member': 'configure', 'name': 'object'}], 'implicit': True}] | None) -> None
```

Apply configuration parameters before transformation.

### Function `transform`

```python
transform(unit: ContextUnit) -> ContextUnit
```

Apply domain-specific transformation to a ContextUnit.

## `contextunity.core.sdk.interfaces.JsonConfigurableTransformer`

Path: `packages/core/src/contextunity/core/sdk/interfaces.py`

### Function `configure`

```python
configure(params: dict[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': 'configure', 'name': 'str'}, {'cls': 'ExprName', 'member': 'configure', 'name': 'object'}], 'implicit': True}] | None) -> None
```

## `contextunity.core.sdk.models`

Path: `packages/core/src/contextunity/core/sdk/models.py`

Core data models for ContextUnit SDK.

### Class `CotStep`

```python
class CotStep
```

Chain of Thought step for agent reasoning.

### Class `SearchResult`

```python
class SearchResult
```

Result from Brain semantic search.

### Class `SecurityScopes`

```python
class SecurityScopes
```

Capability-based access control scopes.

### Class `UnitMetrics`

```python
class UnitMetrics
```

Metrics for tracking unit processing costs and performance.

## `contextunity.core.sdk.payload`

Path: `packages/core/src/contextunity/core/sdk/payload.py`

Typed accessors for ``ContextUnit.payload`` values.

### Class `FederatedExecuteRequest`

```python
class FederatedExecuteRequest
```

Router → project federated tool execute wire (BiDi stream).

### Function `copy_wire_payload`

```python
copy_wire_payload(payload: Mapping[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': 'copy_wire_payload', 'name': 'str'}, {'cls': 'ExprName', 'member': 'copy_wire_payload', 'name': 'object'}], 'implicit': True}]) -> ContextUnitPayload
```

Return a shallow copy of a unary RPC wire payload.

### Function `get_bool`

```python
get_bool(payload: Mapping[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': 'get_bool', 'name': 'str'}, {'cls': 'ExprName', 'member': 'get_bool', 'name': 'object'}], 'implicit': True}], key: str, default: bool = False) -> bool
```

Return ``payload[key]`` as ``bool``, or ``default`` if missing/wrong type.

### Function `get_dict`

```python
get_dict(payload: ContextUnitPayload, key: str) -> ContextUnitPayload
```

Return ``payload[key]`` as nested ``ContextUnitPayload`` with string keys.

### Function `get_dict_list`

```python
get_dict_list(payload: ContextUnitPayload, key: str) -> list[ContextUnitPayload]
```

Return ``payload[key]`` as ``list[ContextUnitPayload]`` (mapping elements only).

### Function `get_float`

```python
get_float(payload: Mapping[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': 'get_float', 'name': 'str'}, {'cls': 'ExprName', 'member': 'get_float', 'name': 'object'}], 'implicit': True}], key: str, default: float = 0.0) -> float
```

Return ``payload[key]`` as ``float``, or ``default`` if missing/wrong type.

### Function `get_int`

```python
get_int(payload: Mapping[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': 'get_int', 'name': 'str'}, {'cls': 'ExprName', 'member': 'get_int', 'name': 'object'}], 'implicit': True}], key: str, default: int = 0) -> int
```

Return ``payload[key]`` as ``int``, or ``default`` if missing/wrong type.

### Function `get_json_dict`

```python
get_json_dict(payload: Mapping[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': 'get_json_dict', 'name': 'str'}, {'cls': 'ExprName', 'member': 'get_json_dict', 'name': 'object'}], 'implicit': True}], key: str) -> JsonDict
```

Return ``payload[key]`` as ``JsonDict`` when it passes L2 validation.

### Function `get_json_dict_list`

```python
get_json_dict_list(payload: Mapping[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': 'get_json_dict_list', 'name': 'str'}, {'cls': 'ExprName', 'member': 'get_json_dict_list', 'name': 'object'}], 'implicit': True}], key: str) -> list[JsonDict]
```

Return ``payload[key]`` as ``list[JsonDict]`` (L2-valid mapping elements only).

### Function `get_json_value`

```python
get_json_value(payload: Mapping[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': 'get_json_value', 'name': 'str'}, {'cls': 'ExprName', 'member': 'get_json_value', 'name': 'object'}], 'implicit': True}], key: str, default: JsonValue = '') -> JsonValue
```

Return ``payload[key]`` when it passes L2 validation, else ``default``.

### Function `get_object_list`

```python
get_object_list(payload: Mapping[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': 'get_object_list', 'name': 'str'}, {'cls': 'ExprName', 'member': 'get_object_list', 'name': 'object'}], 'implicit': True}], key: str) -> list[object]
```

Return ``payload[key]`` as ``list[object]`` when the value is a list.

### Function `get_optional_str`

```python
get_optional_str(payload: Mapping[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': 'get_optional_str', 'name': 'str'}, {'cls': 'ExprName', 'member': 'get_optional_str', 'name': 'object'}], 'implicit': True}], key: str) -> str | None
```

Return ``payload[key]`` as ``str`` when present and typed, else ``None``.

### Function `get_required_str`

```python
get_required_str(payload: Mapping[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': 'get_required_str', 'name': 'str'}, {'cls': 'ExprName', 'member': 'get_required_str', 'name': 'object'}], 'implicit': True}], key: str, label: str | None = None) -> str
```

Return a required non-empty string from the payload or raise ``ValueError``.

### Function `get_str`

```python
get_str(payload: Mapping[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': 'get_str', 'name': 'str'}, {'cls': 'ExprName', 'member': 'get_str', 'name': 'object'}], 'implicit': True}], key: str, default: str = '') -> str
```

Return ``payload[key]`` as ``str``, or ``default`` if missing/wrong type.

### Function `get_str_list`

```python
get_str_list(payload: Mapping[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': 'get_str_list', 'name': 'str'}, {'cls': 'ExprName', 'member': 'get_str_list', 'name': 'object'}], 'implicit': True}], key: str) -> list[str]
```

Return ``payload[key]`` as ``list[str]`` (string elements only).

### Function `normalize_tool_result`

```python
normalize_tool_result(result: object) -> ToolResult
```

Normalize a tool or activity return value to ``ToolResult`` (L3 payload).

### Function `parse_federated_execute`

```python
parse_federated_execute(payload: ContextUnitPayload) -> FederatedExecuteRequest
```

Parse a federated ``execute`` payload from the Router BiDi stream.

### Function `wire_payload_from_field`

```python
wire_payload_from_field(payload_field: object) -> ContextUnitPayload
```

Convert an already-decoded wire dict or protobuf Struct to ``ContextUnitPayload``.

### Function `wire_payload_from_message`

```python
wire_payload_from_message(message: Message) -> ContextUnitPayload
```

Convert a protobuf ``Struct`` (or other message) to ``ContextUnitPayload``.

### Function `wire_payload_from_proto_unit`

```python
wire_payload_from_proto_unit(unit) -> ContextUnitPayload
```

Extract ``ContextUnit.payload`` as ``ContextUnitPayload`` without Pydantic.

## `contextunity.core.sdk.prompt_integrity`

Path: `packages/core/src/contextunity/core/sdk/prompt_integrity.py`

Prompt integrity — signing and content-addressable versioning.

### Function `compute_prompt_version`

```python
compute_prompt_version(prompt_text: str) -> str
```

Content-addressable version: first 8 hex chars of SHA-256.

### Function `sign_prompt`

```python
sign_prompt(prompt_text: str, backend: HmacBackend) -> str
```

Sign a SHA-256 digest of the prompt text with the project's HMAC backend.

### Function `verify_prompt`

```python
verify_prompt(prompt_text: str, signature_str: str, backend: HmacBackend) -> bool
```

Verify prompt integrity against a stored signature.

## `contextunity.core.sdk.responses`

Path: `packages/core/src/contextunity/core/sdk/responses.py`

Typed response contracts for SDK client methods.

### Class `DecryptWireFields`

```python
class DecryptWireFields
```

Common ``ShieldClient.decrypt()`` wire keys.

### Class `EncryptWireFields`

```python
class EncryptWireFields
```

Common ``ShieldClient.encrypt()`` wire keys.

### Class `EpisodeRecord`

```python
class EpisodeRecord
```

Single episodic memory record from Brain.

### Class `EpisodeStatsWireFields`

```python
class EpisodeStatsWireFields
```

Common ``BrainClient.get_episode_stats()`` wire keys.

### Class `ExecuteAgentWireFields`

```python
class ExecuteAgentWireFields
```

Common ``RouterClient.execute_agent()`` wire keys.

### Class `ExecuteCodeWireFields`

```python
class ExecuteCodeWireFields
```

Common ``WorkerClient.execute_code()`` wire keys.

### Class `ExecuteNodeWireFields`

```python
class ExecuteNodeWireFields
```

Common ``RouterClient.execute_node()`` wire keys.

### Class `GetTaskStatusWireFields`

```python
class GetTaskStatusWireFields
```

Common ``WorkerClient.get_task_status()`` wire keys.

### Class `GraphSearchWireFields`

```python
class GraphSearchWireFields
```

Common ``BrainClient.graph_search()`` wire keys.

### Class `ListSecretsWireFields`

```python
class ListSecretsWireFields
```

Common ``ShieldClient.list_secrets()`` wire keys.

### Class `PublicKeyWireFields`

```python
class PublicKeyWireFields
```

Common ``ShieldClient.get_project_public_key()`` wire keys.

### Class `PutSecretWireFields`

```python
class PutSecretWireFields
```

Common ``ShieldClient.put_secret()`` wire keys.

### Class `RegisterSchedulesWireFields`

```python
class RegisterSchedulesWireFields
```

Common ``WorkerClient.register_schedules()`` wire keys.

### Class `RotateKeyWireFields`

```python
class RotateKeyWireFields
```

Common ``ShieldClient.rotate_project_key()`` wire keys.

### Class `RotateSecretWireFields`

```python
class RotateSecretWireFields
```

Common ``ShieldClient.rotate_secret()`` wire keys.

### Class `ScanWireFields`

```python
class ScanWireFields
```

Common ``ShieldClient.scan()`` wire keys (see live Shield firewall handler).

### Class `SecretWireFields`

```python
class SecretWireFields
```

Common ``ShieldClient.get_secret()`` wire keys.

### Class `SessionTokenWireFields`

```python
class SessionTokenWireFields
```

Common ``ShieldClient.issue_session_token()`` wire keys.

### Class `ShieldStatsWireFields`

```python
class ShieldStatsWireFields
```

Common ``ShieldClient.get_stats()`` wire keys.

### Class `StartWorkflowWireFields`

```python
class StartWorkflowWireFields
```

Common ``WorkerClient.start_workflow()`` wire keys.

### Class `TraceRecord`

```python
class TraceRecord
```

Single agent execution trace from Brain.

### Function `is_brain_event`

```python
is_brain_event(d: Mapping[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': 'is_brain_event', 'name': 'str'}, {'cls': 'ExprName', 'member': 'is_brain_event', 'name': 'object'}], 'implicit': True}]) -> TypeGuard[StreamPayload]
```

Return True when ``d`` is a Router stream brain side-channel payload.

### Function `is_progress_event`

```python
is_progress_event(d: Mapping[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': 'is_progress_event', 'name': 'str'}, {'cls': 'ExprName', 'member': 'is_progress_event', 'name': 'object'}], 'implicit': True}]) -> TypeGuard[StreamPayload]
```

Return True when ``d`` is a Router stream progress payload.

### Function `is_result_event`

```python
is_result_event(d: Mapping[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': 'is_result_event', 'name': 'str'}, {'cls': 'ExprName', 'member': 'is_result_event', 'name': 'object'}], 'implicit': True}]) -> TypeGuard[StreamPayload]
```

Return True when ``d`` is a Router stream result payload (final graph state).

### Function `is_terminal_event`

```python
is_terminal_event(d: Mapping[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': 'is_terminal_event', 'name': 'str'}, {'cls': 'ExprName', 'member': 'is_terminal_event', 'name': 'object'}], 'implicit': True}]) -> TypeGuard[StreamPayload]
```

Return True when ``d`` is a terminal ``done`` / ``error`` stream payload.

## `contextunity.core.sdk.service_helpers`

Path: `packages/core/src/contextunity/core/sdk/service_helpers.py`

Shared gRPC service helpers — parse_unit / make_response.

### Function `contextunit_error_response_factory`

```python
contextunit_error_response_factory(request: GrpcRequest, context: GrpcServicerContext, exc: Exception)
```

Build a standardized ContextUnit error response for unary gRPC handlers.

### Function `make_response`

```python
make_response(payload: Mapping[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': 'make_response', 'name': 'str'}, {'cls': 'ExprName', 'member': 'make_response', 'name': 'object'}], 'implicit': True}], trace_id: str | UUID | None = None, security: SecurityScopes | None = None, parent_unit: ContextUnit | None = None)
```

Create a ContextUnit response protobuf message.

### Function `parse_unit`

```python
parse_unit(request) -> ContextUnit
```

Parse a protobuf request into a ContextUnit.

## `contextunity.core.sdk.streaming`

Path: `packages/core/src/contextunity/core/sdk/streaming/__init__.py`

Bidirectional gRPC streaming for federated tool execution.

## `contextunity.core.sdk.streaming.bidi`

Path: `packages/core/src/contextunity/core/sdk/streaming/bidi.py`

ContextUnity SDK — BiDi Stream Transport.

### Class `FederatedToolCallContext`

```python
class FederatedToolCallContext
```

Verified caller context forwarded from Router to project-owned tools.

### Function `format_grpc_error`

```python
format_grpc_error(e: Exception) -> str
```

Format gRPC error into a concise one-liner.

### Function `run_stream_loop`

```python
run_stream_loop(router_url: str, project_id: str, tool_names: list[str], tool_handler: ToolHandler, register_fn: ManifestRegistrationCallback | None = None, stream_secret: str = '', backend: AuthBackend | None = None) -> None
```

Reconnect loop — keeps stream alive with exponential backoff.

## `contextunity.core.sdk.streaming.sync_bridge`

Path: `packages/core/src/contextunity/core/sdk/streaming/sync_bridge.py`

Sync bridge for RouterClient streaming in sync environments.

### Function `sync_router_stream`

```python
sync_router_stream(graph_name: str, payload: ContextUnitPayload | None = None, metadata: JsonDict | None = None, host: str | None = None, heartbeat_timeout: float | None = None) -> Generator[tuple[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': 'sync_router_stream', 'name': 'str'}, {'cls': 'ExprName', 'member': 'sync_router_stream', 'name': 'StreamPayload'}, {'cls': 'ExprBinOp', 'left': {'cls': 'ExprName', 'member': 'sync_router_stream', 'name': 'UnitMetrics'}, 'operator': '|', 'right': 'None'}], 'implicit': True}] | None]
```

Stream a Router graph synchronously.

## `contextunity.core.sdk.toolkit`

Path: `packages/core/src/contextunity/core/sdk/toolkit.py`

Federated toolkit framework — ``@tool`` decorator and ``FederatedToolkit`` base.

### Class `FederatedToolkit`

```python
class FederatedToolkit
```

Base class for federated tool groups.

### Class `ToolConfig`

```python
class ToolConfig
```

Per-tool runtime configuration.

### Class `ToolDefinition`

```python
class ToolDefinition
```

Internal definition of a registered federated tool.

### Class `ToolkitResolutionError`

```python
class ToolkitResolutionError
```

Raised when toolkit resolution fails (unknown name, duplicate, etc.).

### Function `tool`

```python
tool(name: str | None = None, timeout: int = 30, retries: int = 2, retry_policy: Literal[{'cls': 'ExprTuple', 'elements': ["'exponential'", "'linear'", "'none'"], 'implicit': True}] = 'exponential') -> Callable[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprList', 'elements': [{'cls': 'ExprName', 'member': 'tool', 'name': '_F'}]}, {'cls': 'ExprName', 'member': 'tool', 'name': '_F'}], 'implicit': True}]
```

Mark a method as a federated tool.

## `contextunity.core.sdk.toolkit.FederatedToolkit`

Path: `packages/core/src/contextunity/core/sdk/toolkit.py`

### Function `discover_tools`

```python
discover_tools(cls, args: object = (), kwargs: object = {}) -> dict[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': 'discover_tools', 'name': 'str'}, {'cls': 'ExprName', 'member': 'discover_tools', 'name': 'ToolDefinition'}], 'implicit': True}]
```

### Function `resolve`

```python
resolve(cls, name: str) -> type[FederatedToolkit]
```

## `contextunity.core.sdk.tools`

Path: `packages/core/src/contextunity/core/sdk/tools.py`

ContextUnity SDK — Federated Tool Registration and Dispatch.

### Class `BaseTool`

```python
class BaseTool
```

Abstract base class for all federated tools.

### Class `FunctionTool`

```python
class FunctionTool
```

A tool created by wrapping a plain function via ``@federated_tool``.

### Class `ToolRegistry`

```python
class ToolRegistry
```

Singleton registry of ``BaseTool`` objects.

### Function `federated_tool`

```python
federated_tool(name: str) -> Callable[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprList', 'elements': [{'cls': 'ExprName', 'member': 'federated_tool', 'name': '_F'}]}, {'cls': 'ExprName', 'member': 'federated_tool', 'name': '_F'}], 'implicit': True}]
```

Decorator to register a project-side federated tool.

## `contextunity.core.sdk.tools.BaseTool`

Path: `packages/core/src/contextunity/core/sdk/tools.py`

### Function `execute`

```python
execute(args: ContextUnitPayload, auth_ctx: FederatedToolCallContext) -> ToolResult
```

Async execution — used when a running event loop is available.

### Function `execute_sync`

```python
execute_sync(args: ContextUnitPayload, auth_ctx: FederatedToolCallContext) -> ToolResult
```

Sync execution — used by ``build_handler()`` from a plain thread.

## `contextunity.core.sdk.tools.FunctionTool`

Path: `packages/core/src/contextunity/core/sdk/tools.py`

### Function `execute`

```python
execute(args: ContextUnitPayload, auth_ctx: FederatedToolCallContext) -> ToolResult
```

Execute the wrapped function asynchronously.

### Function `execute_sync`

```python
execute_sync(args: ContextUnitPayload, auth_ctx: FederatedToolCallContext) -> ToolResult
```

Sync path — sync tools run directly, async tools via ``asyncio.run()``.

## `contextunity.core.sdk.tools.ToolRegistry`

Path: `packages/core/src/contextunity/core/sdk/tools.py`

### Function `build_handler`

```python
build_handler(cls) -> ToolHandler | None
```

Build a unified tool_handler callback from all registered tools.

### Function `clear`

```python
clear(cls) -> None
```

Clear all registrations. Used in tests.

### Function `execute`

```python
execute(cls, tool_name: str, args: ContextUnitPayload, auth_ctx: FederatedToolCallContext) -> ToolResult
```

Execute a registered tool inside an existing event loop.

### Function `has_tools`

```python
has_tools(cls) -> bool
```

Return True if any tools are registered.

### Function `register`

```python
register(cls, tool: BaseTool) -> None
```

Register a tool instance. Called by the ``@federated_tool`` decorator.

### Function `tool_names`

```python
tool_names(cls) -> list[str]
```

Return a list of registered tool names.

## `contextunity.core.sdk.types`

Path: `packages/core/src/contextunity/core/sdk/types.py`

Shared SDK typing aliases.

### Class `AsyncFederatedToolCallable`

```python
class AsyncFederatedToolCallable
```

Async toolkit bridge wrapper around a federated ``@tool`` method.

### Class `FederatedToolCallable`

```python
class FederatedToolCallable
```

Project tool function registered via ``@federated_tool`` or ``@tool``.

### Class `GrpcUnaryUnaryClientContinuation`

```python
class GrpcUnaryUnaryClientContinuation
```

Next handler in the async client interceptor chain.

### Class `ManifestRegistrationCallback`

```python
class ManifestRegistrationCallback
```

Bootstrap reconnect hook returning ``(stream_secret, shield_url)``.

### Class `ReplaceableClientCallDetails`

```python
class ReplaceableClientCallDetails
```

gRPC client call details supporting metadata replacement.

### Class `StrictPayloadModel`

```python
class StrictPayloadModel
```

Base model for gRPC payload contracts.

### Class `SyncIteratorFactory`

```python
class SyncIteratorFactory
```

Factory returning a blocking iterator (used by sync stream bridges).

### Class `TokenProviderFactory`

```python
class TokenProviderFactory
```

Lazy factory that mints a fresh ``ContextToken`` per gRPC call.

### Class `TokenStringProvider`

```python
class TokenStringProvider
```

Lazy factory returning a bearer token string or structured ``ContextToken``.

### Class `ToolHandler`

```python
class ToolHandler
```

Protocol for unified federated tool execution handlers.

### Function `coerce_struct_data`

```python
coerce_struct_data(value: object) -> JsonValue
```

Best-effort conversion into JSON-serializable StructDataValue.

## `contextunity.core.security`

Path: `packages/core/src/contextunity/core/security/__init__.py`

Unified security integration for ContextUnity services.

## `contextunity.core.security.backend_resolver`

Path: `packages/core/src/contextunity/core/security/backend_resolver.py`

Verifier backend resolution for ContextToken authentication.

### Function `build_verifier_backend`

```python
build_verifier_backend(token_str: str, shield_url: str | None = None, service_name: str = 'Service', config: SharedConfig | None = None) -> VerifierBackend | None
```

Parse the kid and build the appropriate verifier backend.

### Function `is_token_revoked`

```python
is_token_revoked(token: ContextToken, service_name: str = 'Service', config: SharedConfig | None = None) -> bool
```

Check token revocation against the shared Redis revocation store.

## `contextunity.core.security.fetch`

Path: `packages/core/src/contextunity/core/security/fetch.py`

SSRF-safe HTTP fetch helper.

### Function `fetch_safe_url`

```python
fetch_safe_url(url: object, allow_local: bool = False, timeout_s: float = {'cls': 'ExprName', 'member': None, 'name': 'DEFAULT_FETCH_TIMEOUT_S'}, max_bytes: int = {'cls': 'ExprName', 'member': None, 'name': 'DEFAULT_MAX_FETCH_BYTES'}, headers: Mapping[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': 'fetch_safe_url', 'name': 'str'}, {'cls': 'ExprName', 'member': 'fetch_safe_url', 'name': 'str'}], 'implicit': True}] | None = None) -> bytes
```

Validate *url* against the SSRF policy, then fetch it with bounds.

### Function `fetch_safe_url_sync`

```python
fetch_safe_url_sync(url: object, allow_local: bool = False, timeout_s: float = {'cls': 'ExprName', 'member': None, 'name': 'DEFAULT_FETCH_TIMEOUT_S'}, max_bytes: int = {'cls': 'ExprName', 'member': None, 'name': 'DEFAULT_MAX_FETCH_BYTES'}, headers: Mapping[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': 'fetch_safe_url_sync', 'name': 'str'}, {'cls': 'ExprName', 'member': 'fetch_safe_url_sync', 'name': 'str'}], 'implicit': True}] | None = None) -> bytes
```

Synchronous variant of :func:`fetch_safe_url` for sync ingestion paths.

## `contextunity.core.security.interceptors`

Path: `packages/core/src/contextunity/core/security/interceptors.py`

gRPC interceptors for ContextUnity service-level authentication.

### Class `ServicePermissionInterceptor`

```python
class ServicePermissionInterceptor
```

Unified gRPC server interceptor for domain-specific permission enforcement.

### Function `check_permission`

```python
check_permission(token: ContextToken, required: str, tenant_id: str | None = None) -> str | None
```

Check if token has the required permission and tenant access.

## `contextunity.core.security.interceptors.ServicePermissionInterceptor`

Path: `packages/core/src/contextunity/core/security/interceptors.py`

### Function `intercept_service`

```python
intercept_service(continuation: Callable[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprList', 'elements': [{'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'intercept_service', 'name': 'grpc'}, {'cls': 'ExprName', 'member': None, 'name': 'HandlerCallDetails'}]}]}, {'cls': 'ExprSubscript', 'left': {'cls': 'ExprName', 'member': 'intercept_service', 'name': 'Awaitable'}, 'slice': {'cls': 'ExprBinOp', 'left': {'cls': 'ExprSubscript', 'left': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'intercept_service', 'name': 'grpc'}, {'cls': 'ExprName', 'member': None, 'name': 'RpcMethodHandler'}]}, 'slice': {'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': 'intercept_service', 'name': '_RequestT'}, {'cls': 'ExprName', 'member': 'intercept_service', 'name': '_ResponseT'}], 'implicit': True}}, 'operator': '|', 'right': 'None'}}], 'implicit': True}], handler_call_details) -> [{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': 'intercept_service', 'name': '_RequestT'}, {'cls': 'ExprName', 'member': 'intercept_service', 'name': '_ResponseT'}], 'implicit': True}] | None
```

Intercept incoming gRPC calls for permission validation.

## `contextunity.core.security.utils`

Path: `packages/core/src/contextunity/core/security/utils.py`

Security utilities for ContextUnity.

### Function `validate_safe_url`

```python
validate_safe_url(url: object, allow_local: bool = False) -> str
```

Validate a URL to prevent Server-Side Request Forgery (SSRF).

## `contextunity.core.signing`

Path: `packages/core/src/contextunity/core/signing/__init__.py`

Signing backend interface for ContextUnity.

## `contextunity.core.signing.hmac`

Path: `packages/core/src/contextunity/core/signing/hmac.py`

Symmetric HMAC-SHA256 signing backend.

### Class `HmacBackend`

```python
class HmacBackend
```

Symmetric HMAC-SHA256 signing backend for ContextUnity Basic (OpenSource).

## `contextunity.core.signing.hmac.HmacBackend`

Path: `packages/core/src/contextunity/core/signing/hmac.py`

### Function `create_grpc_metadata`

```python
create_grpc_metadata(token: ContextToken | str) -> GrpcMetadata
```

### Function `get_auth_metadata`

```python
get_auth_metadata() -> GrpcMetadata
```

### Function `sign`

```python
sign(payload: bytes) -> SignedPayload
```

### Function `verify`

```python
verify(token_str: str) -> bytes | None
```

## `contextunity.core.signing.protocols`

Path: `packages/core/src/contextunity/core/signing/protocols.py`

Signing protocols and wire-format types.

### Class `AuthBackend`

```python
class AuthBackend
```

Protocol for all authentication/signing backends.

### Class `SignedPayload`

```python
class SignedPayload
```

Result of a signing operation.

### Class `VerifierBackend`

```python
class VerifierBackend
```

Protocol for backends that can verify tokens.

## `contextunity.core.signing.protocols.AuthBackend`

Path: `packages/core/src/contextunity/core/signing/protocols.py`

### Function `create_grpc_metadata`

```python
create_grpc_metadata(token: ContextToken | str) -> GrpcMetadata
```

Serialize a specific token or raw token string into gRPC metadata.

### Function `get_auth_metadata`

```python
get_auth_metadata() -> GrpcMetadata
```

Generate gRPC authentication metadata containing a serialized authorization token.

### Function `verify`

```python
verify(token_str: str) -> bytes | None
```

Verify token and return raw payload bytes.

## `contextunity.core.signing.protocols.SignedPayload`

Path: `packages/core/src/contextunity/core/signing/protocols.py`

### Function `serialize`

```python
serialize() -> str
```

Serialize the signed payload to the standard 3-part wire format.

## `contextunity.core.signing.protocols.VerifierBackend`

Path: `packages/core/src/contextunity/core/signing/protocols.py`

### Function `verify`

```python
verify(token_str: str) -> bytes | None
```

Verify a serialized token string and extract its raw payload.

## `contextunity.core.signing.registry`

Path: `packages/core/src/contextunity/core/signing/registry.py`

Global signing backend registry.

### Function `get_signing_backend`

```python
get_signing_backend(project_id: str | None = None, project_secret: str | None = None, shield_url: str | None = None, shield_enabled: bool = False) -> AuthBackend
```

Get the signing backend for token operations.

### Function `reset_signing_backend`

```python
reset_signing_backend() -> None
```

Reset the global backend (for testing only).

### Function `set_signing_backend`

```python
set_signing_backend(backend: AuthBackend) -> None
```

Set the global active signing backend.

## `contextunity.core.signing.session`

Path: `packages/core/src/contextunity/core/signing/session.py`

Enterprise Shield session token backend.

### Class `SessionTokenBackend`

```python
class SessionTokenBackend
```

Enterprise mode backend using Shield-issued session tokens.

## `contextunity.core.signing.session.SessionTokenBackend`

Path: `packages/core/src/contextunity/core/signing/session.py`

### Function `create_grpc_metadata`

```python
create_grpc_metadata(token: ContextToken | str) -> GrpcMetadata
```

### Function `get_auth_metadata`

```python
get_auth_metadata() -> GrpcMetadata
```

### Function `update_token`

```python
update_token(new_token: str, new_kid: str, expires_at: float) -> None
```

### Function `verify`

```python
verify(token_str: str) -> bytes | None
```

## `contextunity.core.signing.shield_client`

Path: `packages/core/src/contextunity/core/signing/shield_client.py`

Shield IssueSessionToken client helpers.

### Function `parse_issue_session_token_response`

```python
parse_issue_session_token_response(resp_dict: ContextUnitPayload) -> tuple[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': 'parse_issue_session_token_response', 'name': 'str'}, {'cls': 'ExprName', 'member': 'parse_issue_session_token_response', 'name': 'str'}, {'cls': 'ExprName', 'member': 'parse_issue_session_token_response', 'name': 'float'}], 'implicit': True}]
```

Extract session token fields from a Shield IssueSessionToken payload.

### Function `protobuf_payload_dict`

```python
protobuf_payload_dict(payload: Message) -> ContextUnitPayload
```

Convert a protobuf Struct payload to ``ContextUnitPayload``.

### Function `request_session_token`

```python
request_session_token(project_id: str, shield_url: str, hmac_backend: HmacBackend, required_services: dict[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': 'request_session_token', 'name': 'str'}, {'cls': 'ExprName', 'member': 'request_session_token', 'name': 'bool'}], 'implicit': True}] | None = None, requested_token: ContextToken | None = None) -> tuple[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': 'request_session_token', 'name': 'str'}, {'cls': 'ExprName', 'member': 'request_session_token', 'name': 'str'}, {'cls': 'ExprName', 'member': 'request_session_token', 'name': 'float'}], 'implicit': True}]
```

Request a signed session token from Shield via gRPC.

## `contextunity.core.token_utils`

Path: `packages/core/src/contextunity/core/token_utils/__init__.py`

Centralized token handling utilities for ContextUnity services.

## `contextunity.core.token_utils.contracts`

Path: `packages/core/src/contextunity/core/token_utils/contracts.py`

HTTP and token-payload contracts for REST/webhook boundaries.

### Class `HttpLikeRequest`

```python
class HttpLikeRequest
```

Minimal HTTP request surface (Django WSGI/ASGI, Flask, Starlette).

### Class `TokenPayloadDict`

```python
class TokenPayloadDict
```

JSON payload embedded in a signed ContextToken.

### Class `TokenSessionDict`

```python
class TokenSessionDict
```

Session-stored token payload (Django/Flask).

### Function `header_value`

```python
header_value(headers: Mapping[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': 'header_value', 'name': 'str'}, {'cls': 'ExprName', 'member': 'header_value', 'name': 'object'}], 'implicit': True}], key: str) -> str
```

Read a header value as string.

### Function `is_token_payload_dict`

```python
is_token_payload_dict(value: object) -> TypeGuard[TokenPayloadDict]
```

Narrow decoded JSON to a token payload mapping.

### Function `is_token_session_dict`

```python
is_token_session_dict(value: object) -> TypeGuard[TokenSessionDict]
```

Narrow session token data to a structured mapping.

### Function `request_headers`

```python
request_headers(request: object) -> Mapping[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': 'request_headers', 'name': 'str'}, {'cls': 'ExprName', 'member': 'request_headers', 'name': 'object'}], 'implicit': True}] | None
```

Return request headers mapping when present.

### Function `request_meta`

```python
request_meta(request: object) -> Mapping[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': 'request_meta', 'name': 'str'}, {'cls': 'ExprName', 'member': 'request_meta', 'name': 'object'}], 'implicit': True}] | None
```

Return request META mapping when present.

### Function `request_session`

```python
request_session(request: object) -> Mapping[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': 'request_session', 'name': 'str'}, {'cls': 'ExprName', 'member': 'request_session', 'name': 'object'}], 'implicit': True}] | None
```

Return request session mapping when present.

## `contextunity.core.token_utils.grpc`

Path: `packages/core/src/contextunity/core/token_utils/grpc.py`

gRPC token utilities — extract, verify, and inject ContextTokens in gRPC metadata.

### Function `create_grpc_metadata_with_token`

```python
create_grpc_metadata_with_token(token: ContextToken | str | None = None, additional_metadata: list[tuple[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': 'create_grpc_metadata_with_token', 'name': 'str'}, {'cls': 'ExprName', 'member': 'create_grpc_metadata_with_token', 'name': 'str'}], 'implicit': True}]] | None = None, backend: AuthBackend | None = None) -> GrpcMetadata
```

Create gRPC metadata list with token.

### Function `extract_and_verify_token_from_grpc_metadata`

```python
extract_and_verify_token_from_grpc_metadata(context, verifier_backend: AuthBackend) -> ContextToken | None
```

Extract and securely verify ContextToken from gRPC metadata.

### Function `extract_token_from_grpc_metadata`

```python
extract_token_from_grpc_metadata(context) -> ContextToken | None
```

UNSAFE: Extract ContextToken from gRPC without verification.

### Function `resolve_client_metadata`

```python
resolve_client_metadata(token_provider: TokenProvider) -> GrpcMetadata
```

Resolve a token provider into a gRPC metadata list.

## `contextunity.core.token_utils.http`

Path: `packages/core/src/contextunity/core/token_utils/http.py`

HTTP token utilities — serialize, parse, and verify ContextTokens for REST/webhook flows.

### Function `build_verifier_backend_from_token_string`

```python
build_verifier_backend_from_token_string(token_str: str, shield_url: str = '', service_name: str = 'service', config: SharedConfig | None = None) -> TokenVerifier | None
```

Build a verifier backend from a serialized token string.

### Function `create_http_headers_with_token`

```python
create_http_headers_with_token(token: ContextToken | None = None, additional_headers: dict[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': 'create_http_headers_with_token', 'name': 'str'}, {'cls': 'ExprName', 'member': 'create_http_headers_with_token', 'name': 'str'}], 'implicit': True}] | None = None, backend: AuthBackend | None = None) -> dict[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': 'create_http_headers_with_token', 'name': 'str'}, {'cls': 'ExprName', 'member': 'create_http_headers_with_token', 'name': 'str'}], 'implicit': True}]
```

Create HTTP headers dict with token metadata.

### Function `extract_and_verify_token_from_http_request`

```python
extract_and_verify_token_from_http_request(request: object, verifier_backend: AuthBackend | None = None, shield_url: str = '', service_name: str = 'service', config: SharedConfig | None = None) -> ContextToken | None
```

Extract and securely verify ContextToken from HTTP request.

### Function `extract_token_from_http_request`

```python
extract_token_from_http_request(request: object) -> ContextToken | None
```

UNSAFE: Extract ContextToken from HTTP request without verification.

### Function `extract_token_string_from_http_request`

```python
extract_token_string_from_http_request(request: object) -> str
```

Extract serialized token string from HTTP request headers/session.

## `contextunity.core.token_utils.public_key`

Path: `packages/core/src/contextunity/core/token_utils/public_key.py`

Shield public-key fetching — synchronous retrieval of project Ed25519 keys.

### Function `fetch_project_public_key_async`

```python
fetch_project_public_key_async(project_id: str, kid: str, shield_url: str, provenance: str, config: SharedConfig | None = None) -> tuple[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': 'fetch_project_public_key_async', 'name': 'str'}, {'cls': 'ExprName', 'member': 'fetch_project_public_key_async', 'name': 'str'}], 'implicit': True}]
```

Asynchronously fetch a project's public key from Shield.

### Function `fetch_project_public_key_sync`

```python
fetch_project_public_key_sync(project_id: str, kid: str, shield_url: str, provenance: str, config: SharedConfig | None = None) -> tuple[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': 'fetch_project_public_key_sync', 'name': 'str'}, {'cls': 'ExprName', 'member': 'fetch_project_public_key_sync', 'name': 'str'}], 'implicit': True}]
```

Synchronously fetch a project's public key from Shield.

## `contextunity.core.token_utils.sdk`

Path: `packages/core/src/contextunity/core/token_utils/sdk.py`

SDK Client Utilities.

### Class `TokenMetadataInterceptor`

```python
class TokenMetadataInterceptor
```

Client-side gRPC interceptor that automatically attaches identity credentials.

## `contextunity.core.token_utils.sdk.TokenMetadataInterceptor`

Path: `packages/core/src/contextunity/core/token_utils/sdk.py`

### Function `intercept_unary_unary`

```python
intercept_unary_unary(continuation: GrpcUnaryUnaryClientContinuation[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': 'intercept_unary_unary', 'name': '_RequestT'}, {'cls': 'ExprName', 'member': 'intercept_unary_unary', 'name': '_ResponseT'}], 'implicit': True}], client_call_details, request: _RequestT) -> [{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': 'intercept_unary_unary', 'name': '_RequestT'}, {'cls': 'ExprName', 'member': 'intercept_unary_unary', 'name': '_ResponseT'}], 'implicit': True}]
```

Intercept outgoing unary-unary calls to inject the security token.

## `contextunity.core.token_utils.serialization`

Path: `packages/core/src/contextunity/core/token_utils/serialization.py`

Token parsing and verification utilities.

### Class `LocalSigningBackend`

```python
class LocalSigningBackend
```

Protocol for components capable of locally signing cryptographic payloads.

### Class `TokenVerifier`

```python
class TokenVerifier
```

Protocol for components capable of verifying cryptographic token signatures.

### Function `parse_token_string`

```python
parse_token_string(token_str: str) -> ContextToken | None
```

UNSAFE: Parse serialized token string back to ContextToken WITHOUT VERIFICATION.

### Function `serialize_token`

```python
serialize_token(token: ContextToken, backend: LocalSigningBackend) -> str
```

Serialize ContextToken to string for network transmission.

### Function `token_from_payload_dict`

```python
token_from_payload_dict(data: TokenPayloadDict) -> ContextToken
```

Build a ContextToken from a decoded payload mapping.

### Function `token_from_session_dict`

```python
token_from_session_dict(data: TokenSessionDict) -> ContextToken
```

Build a ContextToken from session-stored token data.

### Function `verify_token_string`

```python
verify_token_string(token_str: str, verifier_backend: TokenVerifier) -> ContextToken | None
```

Securely verify token string and parse it.

## `contextunity.core.token_utils.serialization.LocalSigningBackend`

Path: `packages/core/src/contextunity/core/token_utils/serialization.py`

### Function `sign`

```python
sign(payload: bytes) -> _SerializedToken
```

## `contextunity.core.token_utils.serialization.TokenVerifier`

Path: `packages/core/src/contextunity/core/token_utils/serialization.py`

### Function `verify`

```python
verify(token_str: str) -> bytes | None
```

## `contextunity.core.tokens`

Path: `packages/core/src/contextunity/core/tokens.py`

Access control + token primitives (ContextUnit protocol).

### Class `ContextToken`

```python
class ContextToken
```

Authorization token for ContextUnit operations.

### Class `TokenBuilder`

```python
class TokenBuilder
```

Token Minting, Attenuation, and Security Verification Registry.

### Function `get_brain_service_token`

```python
get_brain_service_token(caller: str, allowed_tenants: Iterable[str] = {'cls': 'ExprTuple', 'elements': [], 'implicit': False}) -> ContextToken
```

Return a cached service→Brain ContextToken with caller-appropriate permissions.

### Function `mint_service_token`

```python
mint_service_token(token_id: str, permissions: Iterable[str], ttl_s: float = {'cls': 'ExprName', 'member': None, 'name': '_DEFAULT_SERVICE_TTL'}, allowed_tenants: Iterable[str] = {'cls': 'ExprTuple', 'elements': [], 'implicit': False}) -> ContextToken
```

Mint or return a cached service-to-service ContextToken.

## `contextunity.core.tokens.ContextToken`

Path: `packages/core/src/contextunity/core/tokens.py`

### Function `can_access_tenant`

```python
can_access_tenant(tenant_id: str) -> bool
```

Check if the token is authorized to access the given tenant.

### Function `can_read`

```python
can_read(scopes: SecurityScopes) -> bool
```

Verify if the token has the necessary permissions to read from the specified scopes.

### Function `can_write`

```python
can_write(scopes: SecurityScopes) -> bool
```

Verify if the token has the necessary permissions to write to the specified scopes.

### Function `has_permission`

```python
has_permission(permission: str) -> bool
```

Check if the token carries a specific permission scope.

### Function `is_expired`

```python
is_expired(now: float | None = None) -> bool
```

Determine if the token has expired relative to a given timestamp.

## `contextunity.core.tokens.TokenBuilder`

Path: `packages/core/src/contextunity/core/tokens.py`

### Function `attenuate`

```python
attenuate(token: ContextToken, permissions: Iterable[str] | None = None, allowed_tenants: Iterable[str] | None = None, ttl_s: float | None = None, agent_id: str | None = None) -> ContextToken
```

Derive a new, attenuated token with reduced capabilities and updated delegation lineage.

### Function `mint_root`

```python
mint_root(user_ctx: dict[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': 'mint_root', 'name': 'str'}, {'cls': 'ExprName', 'member': 'mint_root', 'name': 'JsonValue'}], 'implicit': True}], permissions: Iterable[str], ttl_s: float, allowed_tenants: Iterable[str] | None = None, user_id: str | None = None, agent_id: str | None = None, user_namespace: str = 'default') -> ContextToken
```

Create a new root capability token with specified permissions and identity attributes.

### Function `verify`

```python
verify(token: object, required_permission: str) -> None
```

Verify that the given token has not expired and possesses the required capability.

### Function `verify_unit_access`

```python
verify_unit_access(token: object, unit: ContextUnit, operation: str = 'read') -> None
```

Verify that the token is authorized to access a specific ContextUnit resource.

## `contextunity.core.types`

Path: `packages/core/src/contextunity/core/types.py`

Platform-wide type aliases for JSON payloads, gRPC contracts, and log context.

### Class `AsyncShutdownHook`

```python
class AsyncShutdownHook
```

Hook invoked before gRPC server shutdown.

### Class `ConfigFactory`

```python
class ConfigFactory
```

Lazy factory for service configuration singletons.

### Class `ErrorClassDecorator`

```python
class ErrorClassDecorator
```

Decorator that registers an exception subclass under a stable code.

### Class `GrpcServiceInterceptorContinuation`

```python
class GrpcServiceInterceptorContinuation
```

Next handler in the gRPC server interceptor chain.

### Class `GrpcServicerContext`

```python
class GrpcServicerContext
```

Protocol for gRPC servicer context - defines the interface we actually use.

### Class `GrpcStreamErrorResponseFactory`

```python
class GrpcStreamErrorResponseFactory
```

Build one fallback stream item when a streaming error decorator catches an exception.

### Class `GrpcUnaryErrorResponseFactory`

```python
class GrpcUnaryErrorResponseFactory
```

Build a fallback unary RPC response when an error decorator catches an exception.

### Function `is_json_dict`

```python
is_json_dict(value: object) -> TypeGuard[JsonDict]
```

Narrow wire data to a JSON object mapping (recursive L2 validation).

### Function `is_json_value`

```python
is_json_value(value: object) -> TypeGuard[JsonValue]
```

Recursively narrow wire data to a JSON-serializable value tree.

### Function `is_object_dict`

```python
is_object_dict(value: object) -> TypeGuard[dict[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': 'is_object_dict', 'name': 'str'}, {'cls': 'ExprName', 'member': 'is_object_dict', 'name': 'object'}], 'implicit': True}]]
```

Narrow an arbitrary value to a string-keyed object dict.

### Function `is_object_iterable`

```python
is_object_iterable(value: object) -> TypeGuard[Iterable[object]]
```

Narrow an arbitrary value to a non-string iterable of objects.

### Function `is_object_list`

```python
is_object_list(value: object) -> TypeGuard[list[object]]
```

Narrow an arbitrary value to a list of objects.

### Function `is_object_mapping`

```python
is_object_mapping(value: object) -> TypeGuard[Mapping[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': 'is_object_mapping', 'name': 'object'}, {'cls': 'ExprName', 'member': 'is_object_mapping', 'name': 'object'}], 'implicit': True}]]
```

Narrow an arbitrary value to a mapping.

### Function `is_object_pair`

```python
is_object_pair(value: object) -> TypeGuard[tuple[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': 'is_object_pair', 'name': 'object'}, {'cls': 'ExprName', 'member': 'is_object_pair', 'name': 'object'}], 'implicit': True}]]
```

Narrow an arbitrary value to a two-element object tuple.

### Function `is_object_sequence`

```python
is_object_sequence(value: object) -> TypeGuard[tuple[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': 'is_object_sequence', 'name': 'object'}, '...'], 'implicit': True}] | list[object]]
```

Narrow an arbitrary value to a list or tuple.

### Function `is_object_set`

```python
is_object_set(value: object) -> TypeGuard[set[object] | frozenset[object]]
```

Narrow an arbitrary value to a set or frozenset.

### Function `is_object_tuple`

```python
is_object_tuple(value: object) -> TypeGuard[tuple[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': 'is_object_tuple', 'name': 'object'}, '...'], 'implicit': True}]]
```

Narrow an arbitrary value to a tuple of objects.

## `contextunity.core.types.GrpcServicerContext`

Path: `packages/core/src/contextunity/core/types.py`

### Function `abort`

```python
abort(code: object, details: str) -> None
```

### Function `invocation_metadata`

```python
invocation_metadata() -> Iterable[tuple[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': 'invocation_metadata', 'name': 'str'}, {'cls': 'ExprBinOp', 'left': {'cls': 'ExprName', 'member': 'invocation_metadata', 'name': 'str'}, 'operator': '|', 'right': {'cls': 'ExprName', 'member': 'invocation_metadata', 'name': 'bytes'}}], 'implicit': True}]]
```

### Function `set_code`

```python
set_code(code: object) -> None
```

### Function `set_details`

```python
set_details(details: str) -> None
```

### Function `set_trailing_metadata`

```python
set_trailing_metadata(metadata: tuple[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprSubscript', 'left': {'cls': 'ExprName', 'member': 'set_trailing_metadata', 'name': 'tuple'}, 'slice': {'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': 'set_trailing_metadata', 'name': 'str'}, {'cls': 'ExprName', 'member': 'set_trailing_metadata', 'name': 'str'}], 'implicit': True}}, '...'], 'implicit': True}]) -> None
```
