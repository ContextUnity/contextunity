# ContextShield

Generated from Python AST and docstrings with Griffe.

Component: `services-shield`
Package: `contextunity.shield`
Code path: `services/shield`
Role: Policy, firewall, secrets, signing, delegation, PKI/security boundaries.

Modules: `73`  
Public classes/functions/methods: `185`

## `contextunity.shield`

Path: `services/shield/src/contextunity/shield/__init__.py`

contextunity.shield — AI Firewall and security layer for ContextUnity (Pro).

## `contextunity.shield.__main__`

Path: `services/shield/src/contextunity/shield/__main__.py`

contextshield — CLI entry point.

### Function `main`

```python
main()
```

CLI entry point.

## `contextunity.shield.admin`

Path: `services/shield/src/contextunity/shield/admin.py`

contextunity.shield.admin — Administrative DB operations.

### Class `AdminClient`

```python
class AdminClient
```

Client for remote administration of Shield policy using gRPC.

### Function `rotate_master_key_db`

```python
rotate_master_key_db() -> None
```

Re-encrypt the Shield DB with a new SHIELD_MASTER_KEY.

## `contextunity.shield.admin.AdminClient`

Path: `services/shield/src/contextunity/shield/admin.py`

### Function `manage_policy`

```python
manage_policy(project_id: str, action: str, permissions: list[str] | None = None) -> dict[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': 'manage_policy', 'name': 'str'}, {'cls': 'ExprName', 'member': 'manage_policy', 'name': 'object'}], 'implicit': True}]
```

Manage policy via SyncProjectPolicy RPC.

## `contextunity.shield.audit`

Path: `services/shield/src/contextunity/shield/audit.py`

Audit trail — structured security event logging.

### Class `AuditEvent`

```python
class AuditEvent
```

A single audit trail event.

### Class `AuditEventType`

```python
class AuditEventType
```

Types of auditable security events.

### Class `AuditTrail`

```python
class AuditTrail
```

### Function `get_audit_trail`

```python
get_audit_trail(log_path: str | Path | None = None, logger_name: str = 'contextunity.shield.audit', enabled: bool = True) -> AuditTrail
```

Get or create the global audit trail instance.

## `contextunity.shield.audit.AuditEvent`

Path: `services/shield/src/contextunity/shield/audit.py`

### Function `to_dict`

```python
to_dict() -> AuditEventDict
```

Serialize to dict for JSON export.

### Function `to_json`

```python
to_json() -> str
```

Serialize to JSON string.

## `contextunity.shield.audit.AuditTrail`

Path: `services/shield/src/contextunity/shield/audit.py`

### Function `log_policy_decision`

```python
log_policy_decision(effect: str, policy_name: str = '', permissions: list[str] | None = None, request_id: str = '', actor: str = '', tenant: str = '') -> None
```

Log a policy engine decision.

### Function `log_shield_check`

```python
log_shield_check(allowed: bool, flags: list[str] | None = None, latency_ms: float = 0.0, request_id: str = '', actor: str = '', tenant: str = '', input_preview: str = '') -> None
```

Log a Shield firewall check.

### Function `log_token_operation`

```python
log_token_operation(operation: str, token_id: str = '', actor: str = '', tenant: str = '', request_id: str = '', details: dict[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': 'log_token_operation', 'name': 'str'}, {'cls': 'ExprName', 'member': 'log_token_operation', 'name': 'object'}], 'implicit': True}] | None = None) -> None
```

Log token operations (mint, verify, revoke).

### Function `record`

```python
record(event: AuditEvent) -> None
```

Record an audit event.

## `contextunity.shield.cli`

Path: `services/shield/src/contextunity/shield/cli.py`

contextshield — CLI for contextunity.shield security management.

### Function `admin_create`

```python
admin_create(project_id: str)
```

Generate a new admin token for an existing project (replaces old one).

### Function `admin_delete`

```python
admin_delete(project_id: str)
```

Revoke the admin token for a project.

### Function `create_forge`

```python
create_forge(hmac_secret: Annotated[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprBinOp', 'left': {'cls': 'ExprName', 'member': 'create_forge', 'name': 'str'}, 'operator': '|', 'right': 'None'}, {'arguments': [{'cls': 'ExprKeyword', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'create_forge', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}, 'name': 'help', 'value': "'Exact HMAC secret to use'"}], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'create_forge', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}], 'implicit': True}] = None)
```

Create the 'contextforge' project in Shield with Forge + Lab permissions.

### Function `create_view`

```python
create_view(hmac_secret: Annotated[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprBinOp', 'left': {'cls': 'ExprName', 'member': 'create_view', 'name': 'str'}, 'operator': '|', 'right': 'None'}, {'arguments': [{'cls': 'ExprKeyword', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'create_view', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}, 'name': 'help', 'value': "'Exact HMAC secret to use'"}], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'create_view', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}], 'implicit': True}] = None)
```

Deprecated: use create-forge (registers contextforge, not contextview).

### Function `main`

```python
main(argv: list[str] | None = None) -> None
```

contextshield main entry point.

### Function `project_create`

```python
project_create(project_id: str, services: Annotated[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprBinOp', 'left': {'cls': 'ExprName', 'member': 'project_create', 'name': 'str'}, 'operator': '|', 'right': 'None'}, {'arguments': [{'cls': 'ExprKeyword', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'project_create', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}, 'name': 'help', 'value': "'Comma-separated list of services (brain,router,worker,shield...)'"}], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'project_create', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}], 'implicit': True}] = None, hmac_secret: Annotated[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprBinOp', 'left': {'cls': 'ExprName', 'member': 'project_create', 'name': 'str'}, 'operator': '|', 'right': 'None'}, {'arguments': [{'cls': 'ExprKeyword', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'project_create', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}, 'name': 'help', 'value': "'Exact HMAC secret to use'"}], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'project_create', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}], 'implicit': True}] = None)
```

Create project and generate PKI keys

### Function `project_delete`

```python
project_delete(project_id: str)
```

Delete a project from Shield

### Function `project_list`

```python
project_list()
```

List all registered projects and their keys.

### Function `project_policy`

```python
project_policy(project_id: str, ttl: Annotated[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprBinOp', 'left': {'cls': 'ExprName', 'member': 'project_policy', 'name': 'int'}, 'operator': '|', 'right': 'None'}, {'arguments': [{'cls': 'ExprKeyword', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'project_policy', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}, 'name': 'help', 'value': "'Set max TTL in seconds'"}], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'project_policy', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}], 'implicit': True}] = None, set_permissions: Annotated[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprBinOp', 'left': {'cls': 'ExprName', 'member': 'project_policy', 'name': 'str'}, 'operator': '|', 'right': 'None'}, {'arguments': ["'--set'", {'cls': 'ExprKeyword', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'project_policy', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}, 'name': 'help', 'value': "'Comma-separated list of allowed permissions'"}], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'project_policy', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}], 'implicit': True}] = None, allow: Annotated[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprBinOp', 'left': {'cls': 'ExprName', 'member': 'project_policy', 'name': 'str'}, 'operator': '|', 'right': 'None'}, {'arguments': [{'cls': 'ExprKeyword', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'project_policy', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}, 'name': 'help', 'value': "'Permissions to add'"}], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'project_policy', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}], 'implicit': True}] = None, deny: Annotated[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprBinOp', 'left': {'cls': 'ExprName', 'member': 'project_policy', 'name': 'str'}, 'operator': '|', 'right': 'None'}, {'arguments': [{'cls': 'ExprKeyword', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'project_policy', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}, 'name': 'help', 'value': "'Permissions to remove'"}], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'project_policy', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}], 'implicit': True}] = None, admin_token: Annotated[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprBinOp', 'left': {'cls': 'ExprName', 'member': 'project_policy', 'name': 'str'}, 'operator': '|', 'right': 'None'}, {'arguments': [{'cls': 'ExprKeyword', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'project_policy', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}, 'name': 'help', 'value': "'Use remote RPC authenticated with admin token'"}], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'project_policy', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}], 'implicit': True}] = None)
```

Manage project's token policy.

### Function `project_reset_hmac`

```python
project_reset_hmac(project_id: str, hmac_secret: Annotated[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprBinOp', 'left': {'cls': 'ExprName', 'member': 'project_reset_hmac', 'name': 'str'}, 'operator': '|', 'right': 'None'}, {'arguments': [{'cls': 'ExprKeyword', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'project_reset_hmac', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}, 'name': 'help', 'value': "'Optional specific HMAC secret to set'"}], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'project_reset_hmac', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}], 'implicit': True}] = None)
```

Reset (regenerate) the HMAC secret for a project

### Function `project_rotate`

```python
project_rotate(project_id: str)
```

Rotate project's PKI keys

### Function `rotate_master_key`

```python
rotate_master_key()
```

Re-encrypt the Shield DB with a new SHIELD_MASTER_KEY.

### Function `serve`

```python
serve(port: Annotated[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprBinOp', 'left': {'cls': 'ExprName', 'member': 'serve', 'name': 'int'}, 'operator': '|', 'right': 'None'}, {'arguments': [{'cls': 'ExprKeyword', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'serve', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}, 'name': 'help', 'value': "'Port to bind the gRPC service (default: from config or 50054)'"}], 'cls': 'ExprCall', 'function': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'serve', 'name': 'typer'}, {'cls': 'ExprName', 'member': None, 'name': 'Option'}]}}], 'implicit': True}] = None)
```

Start the contextunity.shield gRPC service

## `contextunity.shield.compliance`

Path: `services/shield/src/contextunity/shield/compliance.py`

Enterprise compliance — security posture validation.

### Class `ComplianceChecker`

```python
class ComplianceChecker
```

Automated compliance posture checker.

### Class `ComplianceFinding`

```python
class ComplianceFinding
```

A single compliance check finding.

### Class `ComplianceReport`

```python
class ComplianceReport
```

Full compliance check report.

### Class `ComplianceStandard`

```python
class ComplianceStandard
```

Compliance standard identifiers.

### Class `FindingSeverity`

```python
class FindingSeverity
```

Compliance finding severity.

## `contextunity.shield.compliance.ComplianceChecker`

Path: `services/shield/src/contextunity/shield/compliance.py`

### Function `check`

```python
check() -> ComplianceReport
```

Run all compliance checks.

## `contextunity.shield.compliance.ComplianceReport`

Path: `services/shield/src/contextunity/shield/compliance.py`

### Function `summary`

```python
summary() -> str
```

Generate a human-readable summary.

## `contextunity.shield.config`

Path: `services/shield/src/contextunity/shield/config.py`

contextunity.shield service configuration.

### Class `EncryptionBackendType`

```python
class EncryptionBackendType
```

Represent and manage Encryption Backend Type logic within the system.

### Class `SecretBackendType`

```python
class SecretBackendType
```

Represent and manage Secret Backend Type logic within the system.

### Class `ShieldConfig`

```python
class ShieldConfig
```

contextunity.shield service configuration.

### Function `load_config`

```python
load_config(config_path: str | None = None) -> ShieldConfig
```

Load shield config through the unified config loader.

## `contextunity.shield.config.ShieldConfig`

Path: `services/shield/src/contextunity/shield/config.py`

### Function `validate_master_key`

```python
validate_master_key(cls, v: str, _info: ValidationInfo) -> str
```

Validate the given master key.

### Function `validate_shield_master_key`

```python
validate_shield_master_key(cls, v: str, _info: ValidationInfo) -> str
```

Reject malformed Fernet keys at config load instead of at first key use.

## `contextunity.shield.db`

Path: `services/shield/src/contextunity/shield/db/__init__.py`

Module providing Module docstring is missing capabilities.

### Class `ShieldDB`

```python
class ShieldDB
```

SQLite-backed PKI database for Shield.

## `contextunity.shield.db.core`

Path: `services/shield/src/contextunity/shield/db/core.py`

Module providing Module docstring is missing capabilities.

### Class `ShieldDBCore`

```python
class ShieldDBCore
```

Core sqlite and cryptography operations for Shield PKI.

## `contextunity.shield.db.core.ShieldDBCore`

Path: `services/shield/src/contextunity/shield/db/core.py`

### Function `decrypt_hmac_secret_text`

```python
decrypt_hmac_secret_text(encrypted: str | None) -> str | None
```

Decrypt an HMAC secret column value.

### Function `decrypt_private_blob`

```python
decrypt_private_blob(encrypted: bytes) -> bytes
```

Decrypt a private-key blob using the configured Fernet key.

### Function `fetch_project_key_blobs`

```python
fetch_project_key_blobs(project_id: str) -> tuple[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': 'fetch_project_key_blobs', 'name': 'bytes'}, {'cls': 'ExprBinOp', 'left': {'cls': 'ExprName', 'member': 'fetch_project_key_blobs', 'name': 'str'}, 'operator': '|', 'right': 'None'}], 'implicit': True}] | None
```

Load encrypted private key and HMAC secret blobs for a project.

### Function `open_connection`

```python
open_connection()
```

Open a new sqlite connection for the Shield PKI database.

## `contextunity.shield.db.models`

Path: `services/shield/src/contextunity/shield/db/models.py`

Module providing Module docstring is missing capabilities.

### Class `ProjectKeyRecord`

```python
class ProjectKeyRecord
```

Per-project key record.

### Class `ProjectPolicy`

```python
class ProjectPolicy
```

Per-project policy record.

## `contextunity.shield.db.pki`

Path: `services/shield/src/contextunity/shield/db/pki.py`

Module providing Module docstring is missing capabilities.

### Class `ShieldDBPKIMixin`

```python
class ShieldDBPKIMixin
```

PKI and project lifecycle operations.

## `contextunity.shield.db.pki.ShieldDBPKIMixin`

Path: `services/shield/src/contextunity/shield/db/pki.py`

### Function `create_project`

```python
create_project(project_id: str, hmac_secret: str | None = None, permissions: list[str] | None = None) -> ProjectKeyRecord
```

Generate Ed25519 keypair for a project and store it.

### Function `delete_admin_token`

```python
delete_admin_token(project_id: str) -> bool
```

Revoke the admin token for a project.

### Function `delete_project`

```python
delete_project(project_id: str) -> bool
```

Delete a project and all associated keys, policies, and revocations.

### Function `get_private_key`

```python
get_private_key(project_id: str) -> Ed25519PrivateKey | None
```

Get decrypted private key for signing (Shield-side only).

### Function `get_public_key`

```python
get_public_key(project_id: str) -> tuple[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': 'get_public_key', 'name': 'str'}, {'cls': 'ExprName', 'member': 'get_public_key', 'name': 'str'}, {'cls': 'ExprName', 'member': 'get_public_key', 'name': 'str'}], 'implicit': True}] | None
```

Get public key for a project. Returns (public_key_b64, algorithm, kid).

### Function `list_projects`

```python
list_projects() -> list[ProjectKeyRecord]
```

List all registered projects.

### Function `reset_hmac`

```python
reset_hmac(project_id: str, hmac_secret: str | None = None) -> str
```

Reset HMAC secret for a project.

### Function `rotate_key`

```python
rotate_key(project_id: str) -> ProjectKeyRecord
```

Rotate Ed25519 keypair for a project.

### Function `set_admin_token`

```python
set_admin_token(project_id: str) -> str
```

Generate, assign, and return a new admin token for a project.

## `contextunity.shield.db.policy`

Path: `services/shield/src/contextunity/shield/db/policy.py`

Shield policy engine and evaluation rules.

### Class `ShieldDBPolicyMixin`

```python
class ShieldDBPolicyMixin
```

Policy management operations.

## `contextunity.shield.db.policy.ShieldDBPolicyMixin`

Path: `services/shield/src/contextunity/shield/db/policy.py`

### Function `get_policy`

```python
get_policy(project_id: str) -> ProjectPolicy | None
```

Get policy for a project.

### Function `update_policy`

```python
update_policy(project_id: str, max_ttl_seconds: int | None = None, only_permissions: list[str] | None = None, add_allow: list[str] | None = None, remove_allow: list[str] | None = None) -> ProjectPolicy
```

Update policy for a project.

## `contextunity.shield.db.revocation`

Path: `services/shield/src/contextunity/shield/db/revocation.py`

Module providing Module docstring is missing capabilities.

### Class `ShieldDBRevocationMixin`

```python
class ShieldDBRevocationMixin
```

Token revocation management operations.

## `contextunity.shield.db.revocation.ShieldDBRevocationMixin`

Path: `services/shield/src/contextunity/shield/db/revocation.py`

### Function `cleanup_old_keys`

```python
cleanup_old_keys(max_age_days: int = 90) -> int
```

Cleanup archived rotated keys older than max_age_days.

### Function `is_revoked`

```python
is_revoked(revocation_id: str) -> bool
```

Check if a token's revocation_id is in the revoked list.

### Function `revoke_project_tokens`

```python
revoke_project_tokens(project_id: str, reason: str = '') -> int
```

Revoke all tokens for a project. Returns count of revocation entries created.

## `contextunity.shield.db.sqlite_access`

Path: `services/shield/src/contextunity/shield/db/sqlite_access.py`

Typed helpers for sqlite3 row access in Shield DB code.

### Class `SqlCursorProtocol`

```python
class SqlCursorProtocol
```

Minimal cursor surface for typed row reads.

### Class `SqlExecuteCallable`

```python
class SqlExecuteCallable
```

Callable surface for ``sqlite3.Connection.execute``.

### Function `fetch_all`

```python
fetch_all(conn, sql: str, params: tuple[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': 'fetch_all', 'name': 'object'}, '...'], 'implicit': True}] = {'cls': 'ExprTuple', 'elements': [], 'implicit': False}) -> list[SqlRow]
```

Run a query and return all rows as tuples.

### Function `fetch_one`

```python
fetch_one(conn, sql: str, params: tuple[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': 'fetch_one', 'name': 'object'}, '...'], 'implicit': True}] = {'cls': 'ExprTuple', 'elements': [], 'implicit': False}) -> SqlRow | None
```

Run a query and return the first row as a tuple, or ``None``.

### Function `sql_bytes`

```python
sql_bytes(row: SqlRow, index: int = 0) -> bytes
```

Return a bytes column from a sqlite row.

### Function `sql_float`

```python
sql_float(row: SqlRow, index: int = 0) -> float
```

Return a float column from a sqlite row.

### Function `sql_int`

```python
sql_int(row: SqlRow, index: int = 0) -> int
```

Return an integer column from a sqlite row.

### Function `sql_optional_text`

```python
sql_optional_text(row: SqlRow, index: int = 0) -> str | None
```

Return an optional string column from a sqlite row.

### Function `sql_text`

```python
sql_text(row: SqlRow, index: int = 0) -> str
```

Return a string column from a sqlite row.

## `contextunity.shield.db.sqlite_access.SqlCursorProtocol`

Path: `services/shield/src/contextunity/shield/db/sqlite_access.py`

### Function `fetchall`

```python
fetchall() -> list[object]
```

### Function `fetchone`

```python
fetchone() -> object | None
```

## `contextunity.shield.delegation`

Path: `services/shield/src/contextunity/shield/delegation.py`

Delegation chain — cryptographic attenuation trail.

### Class `AttenuationBlock`

```python
class AttenuationBlock
```

A single block in the delegation chain.

### Class `ChainToken`

```python
class ChainToken
```

A token backed by a delegation chain.

### Class `DelegationChain`

```python
class DelegationChain
```

## `contextunity.shield.delegation.AttenuationBlock`

Path: `services/shield/src/contextunity/shield/delegation.py`

### Function `from_dict`

```python
from_dict(cls, d: dict[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': 'from_dict', 'name': 'str'}, {'cls': 'ExprName', 'member': 'from_dict', 'name': 'object'}], 'implicit': True}]) -> AttenuationBlock
```

From dict.

### Function `to_dict`

```python
to_dict() -> dict[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': 'to_dict', 'name': 'str'}, {'cls': 'ExprName', 'member': 'to_dict', 'name': 'object'}], 'implicit': True}]
```

To dict.

## `contextunity.shield.delegation.ChainToken`

Path: `services/shield/src/contextunity/shield/delegation.py`

### Function `deserialize`

```python
deserialize(cls, raw: str) -> ChainToken
```

Deserialize chain from wire format.

### Function `is_expired`

```python
is_expired(now: float | None = None) -> bool
```

Check if the expired condition is satisfied.

### Function `serialize`

```python
serialize() -> str
```

Serialize chain to wire format.

## `contextunity.shield.delegation.DelegationChain`

Path: `services/shield/src/contextunity/shield/delegation.py`

### Function `attenuate`

```python
attenuate(chain_token: ChainToken, permissions: list[str] | None = None, allowed_tenants: list[str] | None = None, ttl: float | None = None) -> ChainToken
```

Add an attenuation block to the chain.

### Function `mint_root`

```python
mint_root(token_id: str | None = None, permissions: list[str], allowed_tenants: list[str] | None = None, ttl: float = 3600, revocation_id: str | None = None) -> ChainToken
```

Create a root chain token (AUTHORITY block).

### Function `verify`

```python
verify(chain_token: ChainToken, verifier: VerifierBackend) -> bool
```

Verify all blocks in the delegation chain.

## `contextunity.shield.exceptions`

Path: `services/shield/src/contextunity/shield/exceptions.py`

Shield service exception hierarchy.

### Class `ContextshieldError`

```python
class ContextshieldError
```

Base exception for all Shield service errors.

### Class `ShieldNotFoundError`

```python
class ShieldNotFoundError
```

Resource not found (project, policy, key).

### Class `ShieldPKIError`

```python
class ShieldPKIError
```

PKI operations: key generation, rotation, lookup failures.

### Class `ShieldPolicyError`

```python
class ShieldPolicyError
```

Policy operations: read, update, merge failures.

### Class `ShieldSecretBackendError`

```python
class ShieldSecretBackendError
```

Secret backend resolution failures.

### Class `ShieldTLSError`

```python
class ShieldTLSError
```

TLS configuration errors.

### Class `ShieldValidationError`

```python
class ShieldValidationError
```

Input validation failures (project_id format, key type, etc.).

## `contextunity.shield.firewall`

Path: `services/shield/src/contextunity/shield/firewall/__init__.py`

contextunity.shield Firewall — prompt injection, jailbreak, and PII detection.

## `contextunity.shield.firewall.pii`

Path: `services/shield/src/contextunity/shield/firewall/pii.py`

PII detection validator — detect PII in prompts before LLM processing.

### Class `PIIValidator`

```python
class PIIValidator
```

Detect PII in user input.

### Function `load_pii_rules`

```python
load_pii_rules(yaml_path: str | Path | None = None) -> list[tuple[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprSubscript', 'left': {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': 'load_pii_rules', 'name': 're'}, {'cls': 'ExprName', 'member': None, 'name': 'Pattern'}]}, 'slice': {'cls': 'ExprName', 'member': 'load_pii_rules', 'name': 'str'}}, {'cls': 'ExprName', 'member': 'load_pii_rules', 'name': 'str'}, {'cls': 'ExprName', 'member': 'load_pii_rules', 'name': 'Severity'}], 'implicit': True}]]
```

Load PII patterns from a YAML file.

## `contextunity.shield.firewall.pii.PIIValidator`

Path: `services/shield/src/contextunity/shield/firewall/pii.py`

### Function `check`

```python
check(text: str) -> ValidatorResult
```

Check text for PII.

## `contextunity.shield.firewall.rag`

Path: `services/shield/src/contextunity/shield/firewall/rag.py`

RAG security hardening — detect prompt injection in retrieved context.

### Class `RAGCheckResult`

```python
class RAGCheckResult
```

Result from RAG context security check.

### Class `RAGContextValidator`

```python
class RAGContextValidator
```

## `contextunity.shield.firewall.rag.RAGContextValidator`

Path: `services/shield/src/contextunity/shield/firewall/rag.py`

### Function `check_context`

```python
check_context(text: str, source: str = '', chunk_index: int = 0) -> RAGCheckResult
```

Check a single retrieved context chunk for attacks.

### Function `filter_chunks`

```python
filter_chunks(chunks: list[dict[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': 'filter_chunks', 'name': 'str'}, {'cls': 'ExprName', 'member': 'filter_chunks', 'name': 'object'}], 'implicit': True}]], text_key: str = 'text', source_key: str = 'source') -> tuple[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprSubscript', 'left': {'cls': 'ExprName', 'member': 'filter_chunks', 'name': 'list'}, 'slice': {'cls': 'ExprSubscript', 'left': {'cls': 'ExprName', 'member': 'filter_chunks', 'name': 'dict'}, 'slice': {'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': 'filter_chunks', 'name': 'str'}, {'cls': 'ExprName', 'member': 'filter_chunks', 'name': 'object'}], 'implicit': True}}}, {'cls': 'ExprSubscript', 'left': {'cls': 'ExprName', 'member': 'filter_chunks', 'name': 'list'}, 'slice': {'cls': 'ExprName', 'member': 'filter_chunks', 'name': 'RAGCheckResult'}}], 'implicit': True}]
```

Filter a list of retrieved chunks, removing unsafe ones.

## `contextunity.shield.firewall.shield`

Path: `services/shield/src/contextunity/shield/firewall/shield.py`

Shield — unified AI firewall.

### Class `Shield`

```python
class Shield
```

### Class `ShieldBlockedError`

```python
class ShieldBlockedError
```

### Class `ShieldResult`

```python
class ShieldResult
```

Aggregated results and decisions from all executed Shield validators.

## `contextunity.shield.firewall.shield.Shield`

Path: `services/shield/src/contextunity/shield/firewall/shield.py`

### Function `check`

```python
check(user_input: str, context: str = '') -> ShieldResult
```

Evaluate the provided user input and context against active security rules.

### Function `filter_or_raise`

```python
filter_or_raise(user_input: str, context: str = '') -> ShieldResult
```

Validate input and raise ShieldBlockedError immediately if blocked.

## `contextunity.shield.firewall.validators`

Path: `services/shield/src/contextunity/shield/firewall/validators.py`

Validators — deterministic and heuristic checks for prompt security.

### Class `InjectionValidator`

```python
class InjectionValidator
```

Detect prompt injection attacks via pattern matching.

### Class `JailbreakValidator`

```python
class JailbreakValidator
```

Detect jailbreak attempts via heuristic pattern matching.

### Class `Severity`

```python
class Severity
```

Threat severity levels.

### Class `ValidatorResult`

```python
class ValidatorResult
```

Result from a single validator check.

## `contextunity.shield.firewall.validators.InjectionValidator`

Path: `services/shield/src/contextunity/shield/firewall/validators.py`

### Function `check`

```python
check(text: str) -> ValidatorResult
```

Check text for prompt injection patterns.

## `contextunity.shield.firewall.validators.JailbreakValidator`

Path: `services/shield/src/contextunity/shield/firewall/validators.py`

### Function `check`

```python
check(text: str) -> ValidatorResult
```

Check text for jailbreak attempt patterns.

## `contextunity.shield.forge_provisioning`

Path: `services/shield/src/contextunity/shield/forge_provisioning.py`

Shield provisioning constants for ContextForge (contextforge project).

## `contextunity.shield.helpers`

Path: `services/shield/src/contextunity/shield/helpers.py`

Shared typing helpers for Shield gRPC handlers (re-exports and local-only utilities).

### Class `ShieldResponseFactory`

```python
class ShieldResponseFactory
```

Build a protobuf ``ContextUnit`` from a response payload mapping.

### Function `get_str_dict`

```python
get_str_dict(payload: Mapping[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': 'get_str_dict', 'name': 'str'}, {'cls': 'ExprName', 'member': 'get_str_dict', 'name': 'object'}], 'implicit': True}], key: str) -> dict[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': 'get_str_dict', 'name': 'str'}, {'cls': 'ExprName', 'member': 'get_str_dict', 'name': 'str'}], 'implicit': True}]
```

Return ``payload[key]`` as ``dict[str, str]`` (string keys and values only).

### Function `payload_str_list`

```python
payload_str_list(payload: ContextUnitPayload, key: str) -> list[str]
```

Return a list of strings from payload, accepting either list or scalar string.

### Function `protobuf_response`

```python
protobuf_response(payload: Mapping[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': 'protobuf_response', 'name': 'str'}, {'cls': 'ExprName', 'member': 'protobuf_response', 'name': 'object'}], 'implicit': True}])
```

Build a protobuf ``ContextUnit`` response from a payload mapping.

### Function `request_payload`

```python
request_payload(request: object) -> ContextUnitPayload
```

Extract typed payload from a protobuf, SDK, or test-double request.

### Function `require_str_dict`

```python
require_str_dict(payload: Mapping[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': 'require_str_dict', 'name': 'str'}, {'cls': 'ExprName', 'member': 'require_str_dict', 'name': 'object'}], 'implicit': True}], key: str) -> dict[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': 'require_str_dict', 'name': 'str'}, {'cls': 'ExprName', 'member': 'require_str_dict', 'name': 'str'}], 'implicit': True}]
```

Return ``payload[key]`` as ``dict[str, str]`` or reject invalid entries.

### Function `struct_to_payload`

```python
struct_to_payload(payload_field: Message) -> ContextUnitPayload
```

Convert a protobuf ``Struct`` payload field to ``ContextUnitPayload``.

## `contextunity.shield.middleware`

Path: `services/shield/src/contextunity/shield/middleware.py`

contextunity.router middleware — Shield integration for the Router dispatcher.

### Class `MiddlewareConfig`

```python
class MiddlewareConfig
```

Configuration for Shield middleware.

### Class `MiddlewareResult`

```python
class MiddlewareResult
```

Result from middleware processing.

### Class `ShieldMiddleware`

```python
class ShieldMiddleware
```

## `contextunity.shield.middleware.ShieldMiddleware`

Path: `services/shield/src/contextunity/shield/middleware.py`

### Function `pre_llm_guard`

```python
pre_llm_guard(user_input: str, context: str = '', rag_chunks: list[dict[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': 'pre_llm_guard', 'name': 'str'}, {'cls': 'ExprName', 'member': 'pre_llm_guard', 'name': 'object'}], 'implicit': True}]] | None = None, request_id: str = '', tenant: str = '') -> MiddlewareResult
```

Run all Shield checks before LLM processing.

## `contextunity.shield.policy`

Path: `services/shield/src/contextunity/shield/policy.py`

Declarative policy engine for authorization decisions.

### Class `ContextCondition`

```python
class ContextCondition
```

Match if a context field equals a specific value or is in a list.

### Class `OperationCondition`

```python
class OperationCondition
```

Match if requested operation matches.

### Class `PermissionCondition`

```python
class PermissionCondition
```

Match if token has the specified permission.

### Class `Policy`

```python
class Policy
```

A single authorization rule.

### Class `PolicyEngine`

```python
class PolicyEngine
```

### Class `PolicyResult`

```python
class PolicyResult
```

Result of a policy evaluation.

### Class `TenantCondition`

```python
class TenantCondition
```

Match if token can access the specified tenant.

### Class `TimeCondition`

```python
class TimeCondition
```

Match if current time is within the specified window.

## `contextunity.shield.policy.ContextCondition`

Path: `services/shield/src/contextunity/shield/policy.py`

### Function `evaluate`

```python
evaluate(token: ContextToken, context: ContextValues) -> bool
```

Evaluate.

## `contextunity.shield.policy.OperationCondition`

Path: `services/shield/src/contextunity/shield/policy.py`

### Function `evaluate`

```python
evaluate(_token: ContextToken, context: ContextValues) -> bool
```

Evaluate.

## `contextunity.shield.policy.PermissionCondition`

Path: `services/shield/src/contextunity/shield/policy.py`

### Function `evaluate`

```python
evaluate(token: ContextToken, _context: ContextValues) -> bool
```

Evaluate.

## `contextunity.shield.policy.Policy`

Path: `services/shield/src/contextunity/shield/policy.py`

### Function `matches`

```python
matches(token: ContextToken, context: ContextValues) -> bool
```

Check if ALL conditions match.

## `contextunity.shield.policy.PolicyEngine`

Path: `services/shield/src/contextunity/shield/policy.py`

### Function `evaluate`

```python
evaluate(token: ContextToken, context: ContextValues | None = None) -> PolicyResult
```

Evaluate policies against token and context.

## `contextunity.shield.policy.TenantCondition`

Path: `services/shield/src/contextunity/shield/policy.py`

### Function `evaluate`

```python
evaluate(token: ContextToken, context: ContextValues) -> bool
```

Evaluate.

## `contextunity.shield.policy.TimeCondition`

Path: `services/shield/src/contextunity/shield/policy.py`

### Function `evaluate`

```python
evaluate(_token: ContextToken, _context: ContextValues) -> bool
```

Evaluate.

## `contextunity.shield.redis_access`

Path: `services/shield/src/contextunity/shield/redis_access.py`

Typed helpers isolating redis-py at the Shield boundary.

### Class `RedisExistsClient`

```python
class RedisExistsClient
```

Minimal Redis client surface for existence checks.

### Class `RedisGetClient`

```python
class RedisGetClient
```

Minimal Redis client surface for string reads.

### Class `RedisWireClient`

```python
class RedisWireClient
```

Adapt a redis-py async client to typed Shield revocation helpers.

### Function `redis_get_text`

```python
redis_get_text(client: RedisGetClient, key: str) -> str | None
```

Return a decoded string value for ``key``, if present.

### Function `redis_key_exists`

```python
redis_key_exists(client: RedisExistsClient, key: str) -> bool
```

Return whether ``key`` exists in Redis.

## `contextunity.shield.redis_access.RedisExistsClient`

Path: `services/shield/src/contextunity/shield/redis_access.py`

### Function `exists`

```python
exists(key: str) -> int
```

## `contextunity.shield.redis_access.RedisGetClient`

Path: `services/shield/src/contextunity/shield/redis_access.py`

### Function `get`

```python
get(key: str) -> str | bytes | None
```

## `contextunity.shield.redis_access.RedisWireClient`

Path: `services/shield/src/contextunity/shield/redis_access.py`

### Function `exists`

```python
exists(key: str) -> int
```

### Function `get`

```python
get(key: str) -> str | bytes | None
```

## `contextunity.shield.revocation`

Path: `services/shield/src/contextunity/shield/revocation.py`

Token revocation store — instant token invalidation.

### Class `RevocationStore`

```python
class RevocationStore
```

## `contextunity.shield.revocation.RevocationStore`

Path: `services/shield/src/contextunity/shield/revocation.py`

### Function `close`

```python
close() -> None
```

Close Redis connection.

### Function `get_reason`

```python
get_reason(revocation_id: str) -> str | None
```

Get revocation reason (for audit).

### Function `is_revoked`

```python
is_revoked(revocation_id: str) -> bool
```

Check if a token is revoked.

### Function `revoke`

```python
revoke(revocation_id: str, ttl: int = 3600, reason: str = '') -> None
```

Revoke a token by its revocation_id.

### Function `revoke_batch`

```python
revoke_batch(revocation_ids: list[str], ttl: int = 3600, reason: str = '') -> int
```

Revoke multiple tokens at once.

## `contextunity.shield.schemas`

Path: `services/shield/src/contextunity/shield/schemas.py`

Centralized schemas for contextunity.shield telemetry and audit.

### Class `AuditEventDict`

```python
class AuditEventDict
```

Dictionary representation of a security audit event.

## `contextunity.shield.secrets`

Path: `services/shield/src/contextunity/shield/secrets/__init__.py`

contextunity.shield Secrets Subsystem.

## `contextunity.shield.secrets.backend`

Path: `services/shield/src/contextunity/shield/secrets/backend.py`

SecretBackend Protocol — pluggable secret storage interface.

### Class `SecretBackend`

```python
class SecretBackend
```

Pluggable secret storage backend.

## `contextunity.shield.secrets.backend.SecretBackend`

Path: `services/shield/src/contextunity/shield/secrets/backend.py`

### Function `delete`

```python
delete(path: str, version: int = 0, tenant_id: str = '') -> bool
```

Soft-delete a secret (or specific version). Returns success.

### Function `get`

```python
get(path: str, version: int = 0, tenant_id: str = '') -> SecretValue | None
```

Get a secret. version=0 means latest.

### Function `list`

```python
list(prefix: str = '', tenant_id: str = '') -> [SecretMeta]
```

List secrets (metadata only, no values).

### Function `put`

```python
put(path: str, value: str, tenant_id: str = '', created_by: str = '', tags: dict[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': 'put', 'name': 'str'}, {'cls': 'ExprName', 'member': 'put', 'name': 'str'}], 'implicit': True}] | None = None, ttl_seconds: int = 0) -> SecretMeta
```

Store or update a secret. Returns metadata with new version.

### Function `rotate`

```python
rotate(path: str, new_value: str, tenant_id: str = '', created_by: str = '', invalidate_previous: bool = False) -> tuple[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': 'rotate', 'name': 'int'}, {'cls': 'ExprName', 'member': 'rotate', 'name': 'int'}], 'implicit': True}]
```

Rotate a secret. Returns (old_version, new_version).

## `contextunity.shield.secrets.env_store`

Path: `services/shield/src/contextunity/shield/secrets/env_store.py`

EnvSecretStore — in-memory + env-var fallback for development.

### Class `EnvSecretStore`

```python
class EnvSecretStore
```

Environment variable + in-memory secret store for development.

## `contextunity.shield.secrets.env_store.EnvSecretStore`

Path: `services/shield/src/contextunity/shield/secrets/env_store.py`

### Function `delete`

```python
delete(path: str, version: int = 0, tenant_id: str = '') -> bool
```

Delete a secret from memory.

### Function `get`

```python
get(path: str, version: int = 0, tenant_id: str = '') -> SecretValue | None
```

Get a secret from memory or env var.

### Function `list`

```python
list(prefix: str = '', tenant_id: str = '') -> [SecretMeta]
```

List secrets matching prefix.

### Function `put`

```python
put(path: str, value: str, tenant_id: str = '', created_by: str = '', tags: dict[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': 'put', 'name': 'str'}, {'cls': 'ExprName', 'member': 'put', 'name': 'str'}], 'implicit': True}] | None = None, ttl_seconds: int = 0) -> SecretMeta
```

Store a secret in memory.

### Function `rotate`

```python
rotate(path: str, new_value: str, tenant_id: str = '', created_by: str = '', invalidate_previous: bool = False) -> tuple[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': 'rotate', 'name': 'int'}, {'cls': 'ExprName', 'member': 'rotate', 'name': 'int'}], 'implicit': True}]
```

Rotate a secret. Returns (old_version, new_version).

## `contextunity.shield.secrets.factory`

Path: `services/shield/src/contextunity/shield/secrets/factory.py`

Secret backend factory.

### Function `create_secret_backend`

```python
create_secret_backend(backend_type: SecretBackendType | str = {'cls': 'ExprAttribute', 'values': [{'cls': 'ExprName', 'member': None, 'name': 'SecretBackendType'}, {'cls': 'ExprName', 'member': None, 'name': 'ENV'}]}) -> SecretBackend
```

Create a secret backend instance.

## `contextunity.shield.secrets.models`

Path: `services/shield/src/contextunity/shield/secrets/models.py`

Data models for the Secrets subsystem.

### Class `SecretMeta`

```python
class SecretMeta
```

Metadata about a stored secret (no value).

### Class `SecretStoreConfig`

```python
class SecretStoreConfig
```

Configuration for the Secret Store subsystem.

### Class `SecretValue`

```python
class SecretValue
```

Full secret including decrypted value.

## `contextunity.shield.signing`

Path: `services/shield/src/contextunity/shield/signing/__init__.py`

contextunity.shield signing backends — Pro security features.

## `contextunity.shield.signing.kms`

Path: `services/shield/src/contextunity/shield/signing/kms.py`

Cloud KMS signing backend — Phase 2 (Enterprise).

### Class `KmsBackend`

```python
class KmsBackend
```

## `contextunity.shield.signing.kms.KmsBackend`

Path: `services/shield/src/contextunity/shield/signing/kms.py`

### Function `sign`

```python
sign(payload: bytes) -> SignedPayload
```

Sign payload using Cloud KMS.

### Function `verify`

```python
verify(token_str: str) -> bytes | None
```

Verify KMS signature using public key from KMS.

## `contextunity.shield.telemetry`

Path: `services/shield/src/contextunity/shield/telemetry.py`

OpenTelemetry integration for contextunity.shield.

### Class `InstrumentedShield`

```python
class InstrumentedShield
```

### Function `is_available`

```python
is_available() -> bool
```

Check if OpenTelemetry is available.

### Function `record_security_event`

```python
record_security_event(name: str, attributes: TraceAttributes | None = None) -> None
```

Record a security event as a span event on the current span.

### Function `set_shield_attributes`

```python
set_shield_attributes(span: _SpanLike, allowed: bool | None = None, severity: str = '', flags: list[str] | None = None, latency_ms: float = 0.0) -> None
```

Set standard Shield attributes on a span.

### Function `shield_span`

```python
shield_span(name: str, attributes: TraceAttributes | None = None) -> Generator[{'cls': 'ExprTuple', 'elements': [{'cls': 'ExprName', 'member': 'shield_span', 'name': '_SpanLike'}, 'None', 'None'], 'implicit': True}]
```

Create a traced span for a Shield operation.

## `contextunity.shield.telemetry.InstrumentedShield`

Path: `services/shield/src/contextunity/shield/telemetry.py`

### Function `check`

```python
check(user_input: str, context: str = '') -> _ShieldResultLike
```

Check with OTEL instrumentation.

### Function `filter_or_raise`

```python
filter_or_raise(user_input: str, context: str = '') -> _ShieldResultLike
```

Filter with OTEL instrumentation.

## `contextunity.shield.tls`

Path: `services/shield/src/contextunity/shield/tls.py`

gRPC TLS configuration — secure channel creation helpers.

### Class `TLSConfig`

```python
class TLSConfig
```

TLS configuration for gRPC channels.

### Function `create_secure_channel`

```python
create_secure_channel(target: str, config: TLSConfig | None = None)
```

Create a gRPC channel (secure or insecure based on config).

### Function `create_server_credentials`

```python
create_server_credentials(cert_path: str = '', key_path: str = '', ca_cert_path: str = '', require_client_cert: bool = False)
```

Create gRPC server credentials for TLS.

## `contextunity.shield.token_hash`

Path: `services/shield/src/contextunity/shield/token_hash.py`

Salted hashing for Shield admin tokens.

### Function `hash_admin_token`

```python
hash_admin_token(token_str: str) -> str
```

Hash an admin token with a random salt (PBKDF2-SHA256).

### Function `verify_admin_token_hash`

```python
verify_admin_token_hash(token_str: str, stored: str) -> bool
```

Constant-time check of a token against a stored hash (salted or legacy).
