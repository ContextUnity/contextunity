---
name: Unified Authorization & AccessManager
overview: Уніфікувати перевірку permissions, tenant/user/tool authorization і ContextUnit access control у ContextUnity через один canonical `AuthorizationEngine`, manifest-driven policy compilation, узгоджену міграцію `nszu`, `traverse`, `pinkpony`, `tagrai` та повний docs sweep без forgotten tails.
todos:
  - id: audit-core-authz
    content: Зафіксувати code-verified поточну модель `ContextToken`, permission inheritance, service interceptors, AccessManager duplication і tool authorization
    status: done
  - id: define-authz-target
    content: Визначити canonical target authorization model для всіх сервісів ContextUnity
    status: done
  - id: manifest-authz-extension
    content: Спроєктувати розширення manifest contract для authz без noise і дублювання runtime semantics
    status: done
  - id: service-file-matrix
    content: Скласти file-by-file backlog для contextcore, contextrouter, contextbrain, contextworker, contextshield, contextzero, contextview, contextcommerce
    status: done
  - id: docs-website-sweep
    content: Скласти повний список docs / fulldoc / website updates для нового authorization model
    status: done
  - id: project-migration-authz
    content: Розписати одночасну міграцію project manifests і authz runtime для nszu, traverse, pinkpony, tagrai
    status: done
isProject: false
---

# Unified Authorization & AccessManager Plan

**Related Plans:**
- [Unified Project Manifest](file:///home/oleksii/Projects/contextunity/plans/unified_project_manifest_66253c21.plan.md)
- [Security: Per-Project Signing & Token Isolation](file:///home/oleksii/Projects/contextunity/plans/security_asymmetric_isolation.plan.md)

## Goal

Сформувати один canonical authorization plan для `ContextUnity`, який:

- прибирає дублювання `AccessManager` і розмазану permission logic;
- відділяє **token verification** від **authorization decisions**, але зводить їх до одного узгодженого pipeline;
- робить `ContextToken` attenuation реальною, а не номінальною;
- уніфікує `RPC -> permission`, `tool -> permission`, `tenant -> authorization`, `user/resource -> authorization`;
- інтегрується з `contextunity.project.yaml` без manifest noise і без дублювання runtime internals;
- дає один повний execution path для міграції `nszu`, `traverse`, `pinkpony`, `tagrai`;
- покриває код, тести, документацію, website docs і generated artifacts без forgotten tails.

## Canonical Direction

Цей план не замінює manifest plan і не існує окремо від нього.

Правильне читання:

- `unified_project_manifest_66253c21.plan.md` визначає **project-to-platform contract**;
- цей план визначає **authorization model**, який виконує цей contract у runtime;
- `security_asymmetric_isolation.plan.md` визначає **signing / identity bootstrap / session token model**;
- усі три плани повинні еволюціонувати разом.

## Cross-Plan Dependencies

| This plan phase | Depends on Manifest plan | Nature |
|---|---|---|
| Phase 2: Manifest authz contract | `v1alpha Target Schema`, `Migration Overlay`, `BiDi` mini-spec, `Worker` mini-spec | Authz model має лягти в schema без дублювання runtime semantics |
| Phase 5: Project migration | Phase 5-6 manifest pilots | Project manifests, overlays, generators і authz migration мають змінюватися синхронно |

| This plan phase | Depends on Security plan | Nature |
|---|---|---|
| Phase 1: Verified auth context | Security phases on verified token path | Authorization engine працює лише з уже verified token |
| Phase 3: Service interception | Security interceptor rewrite | Service interceptors мають працювати на спільному token verification model |

**Execution order:**

1. Security bootstrap / verified token path
2. Core authorization unification
3. Manifest authz contract + generators
4. Service migration
5. Project manifest / overlay migration

## Problem Statement

`ContextUnity` уже поступово приходить до нормальної перевірки token signatures, але authorization лишається фрагментованою:

- різні сервіси по-різному перевіряють permissions;
- `AccessManager` не є одним core primitive;
- inheritance, wildcards і admin semantics непослідовні;
- tool authorization у Router відрізана від manifest contract;
- tenant/user/resource checks живуть у кількох несумісних місцях;
- docs часто описують один model, а код виконує інший.

Результат:

- важко reasoning-ити про безпеку системи цілісно;
- manifest не може бути справжнім policy contract;
- project migrations ризикують перенести старий chaos у новий declarative surface.

## Code-Verified Current State

### 1. Core token and permission surface

Ключові файли:

- [services/contextcore/src/contextcore/tokens.py](/home/oleksii/Projects/contextunity/services/contextcore/src/contextcore/tokens.py)
- [services/contextcore/src/contextcore/token_utils.py](/home/oleksii/Projects/contextunity/services/contextcore/src/contextcore/token_utils.py)
- [services/contextcore/src/contextcore/signing.py](/home/oleksii/Projects/contextunity/services/contextcore/src/contextcore/signing.py)
- [services/contextcore/src/contextcore/security/interceptors.py](/home/oleksii/Projects/contextunity/services/contextcore/src/contextcore/security/interceptors.py)
- [services/contextcore/src/contextcore/security/guard.py](/home/oleksii/Projects/contextunity/services/contextcore/src/contextcore/security/guard.py)
- [services/contextcore/src/contextcore/security/__init__.py](/home/oleksii/Projects/contextunity/services/contextcore/src/contextcore/security/__init__.py)
- [services/contextcore/src/contextcore/permissions/constants.py](/home/oleksii/Projects/contextunity/services/contextcore/src/contextcore/permissions/constants.py)
- [services/contextcore/src/contextcore/permissions/inheritance.py](/home/oleksii/Projects/contextunity/services/contextcore/src/contextcore/permissions/inheritance.py)
- [services/contextcore/src/contextcore/permissions/access.py](/home/oleksii/Projects/contextunity/services/contextcore/src/contextcore/permissions/access.py)
- [services/contextcore/src/contextcore/permissions/policy.py](/home/oleksii/Projects/contextunity/services/contextcore/src/contextcore/permissions/policy.py)

Поточний стан:

- `ContextToken` є canonical capability carrier;
- signing/verification уже винесені в `contextcore`;
- interceptor model вже існує;
- permission helpers already partially exist;
- але authorization decisions не зведені в один engine.

### 2. Duplicated AccessManager model outside `contextcore`

Ключові файли:

- [services/contextbrain/src/contextbrain/core/tokens.py](/home/oleksii/Projects/contextunity/services/contextbrain/src/contextbrain/core/tokens.py)
- [services/contextrouter/src/contextrouter/core/tokens.py](/home/oleksii/Projects/contextunity/services/contextrouter/src/contextrouter/core/tokens.py)

Проблема:

- `AccessManager` дублюється щонайменше в `contextbrain` і `contextrouter`;
- сервісні реалізації можуть дрейфувати незалежно від core;
- частина auth semantics не проходить через `contextcore` взагалі.

### 3. Interceptor coverage is inconsistent

Ключові файли:

- [services/contextbrain/src/contextbrain/service/interceptors.py](/home/oleksii/Projects/contextunity/services/contextbrain/src/contextbrain/service/interceptors.py)
- [services/contextrouter/src/contextrouter/service/interceptors.py](/home/oleksii/Projects/contextunity/services/contextrouter/src/contextrouter/service/interceptors.py)
- [services/contextworker/src/contextworker/interceptors.py](/home/oleksii/Projects/contextunity/services/contextworker/src/contextworker/interceptors.py)
- [services/contextzero/src/contextzero/service/interceptors.py](/home/oleksii/Projects/contextunity/services/contextzero/src/contextzero/service/interceptors.py)
- [services/contextshield/src/contextshield/service/interceptors.py](/home/oleksii/Projects/contextunity/services/contextshield/src/contextshield/service/interceptors.py)
- [services/contextview/src/contextunity/service/server.py](/home/oleksii/Projects/contextunity/services/contextview/src/contextunity/service/server.py)
- [services/contextview/src/contextunity/service/admin_service.py](/home/oleksii/Projects/contextunity/services/contextview/src/contextunity/service/admin_service.py)

Проблема:

- не всі сервіси використовують однаково сильний interceptor boundary;
- `ContextView` фактично не має достатньо жорсткої central authorization boundary;
- `RPC_PERMISSION_MAP` у деяких сервісах не відповідає живому proto/service surface.

### 4. Tool authorization in Router is disconnected from manifest contract

Ключові файли:

- [services/contextrouter/src/contextrouter/modules/tools/secure.py](/home/oleksii/Projects/contextunity/services/contextrouter/src/contextrouter/modules/tools/secure.py)
- [services/contextrouter/src/contextrouter/cortex/graphs/dispatcher_agent/nodes/security.py](/home/oleksii/Projects/contextunity/services/contextrouter/src/contextrouter/cortex/graphs/dispatcher_agent/nodes/security.py)
- [services/contextcore/src/contextcore/manifest/models.py](/home/oleksii/Projects/contextunity/services/contextcore/src/contextcore/manifest/models.py)
- [services/contextcore/src/contextcore/manifest/generators.py](/home/oleksii/Projects/contextunity/services/contextcore/src/contextcore/manifest/generators.py)

Проблема:

- `RouterTool.permission` уже є в schema;
- runtime enforcement переважно дивиться на `tool name` і custom helper semantics;
- `allowed_tools` працює, але richer authz contract майже не доходить до runtime.

### 5. HTTP and non-gRPC propagation drift

Ключові файли:

- [services/contextcore/src/contextcore/token_utils.py](/home/oleksii/Projects/contextunity/services/contextcore/src/contextcore/token_utils.py)
- [services/contextcommerce/src/contextcommerce/core/auth.py](/home/oleksii/Projects/contextunity/services/contextcommerce/src/contextcommerce/core/auth.py)
- [services/contextcommerce/src/contextcommerce/core/middleware.py](/home/oleksii/Projects/contextunity/services/contextcommerce/src/contextcommerce/core/middleware.py)
- [services/contextcommerce/src/contextcommerce/pim/router_dispatch.py](/home/oleksii/Projects/contextunity/services/contextcommerce/src/contextcommerce/pim/router_dispatch.py)

Проблема:

- HTTP paths не завжди використовують той самий signed/verified token model;
- є hardcoded tenant fallback behavior;
- outbound token propagation already weakens attenuation semantics.

## Verified Weak Points That Must Be Fixed

### A. `TokenBuilder.attenuate()` is not real attenuation

Проблема:

- child token може отримати будь-який explicit permission set без subset-check.

Наслідок:

- capability attenuation не є formally safe;
- least privilege на внутрішніх service-to-service hops ненадійний.

### B. `create_grpc_metadata_with_token()` neutralizes per-call tokens

Проблема:

- helper з `backend` не serializes passed token, а використовує backend metadata;
- це ламає per-call attenuation і scoped service tokens.

Наслідок:

- caller може думати, що передав narrowed token;
- on-wire фактично йде інший token/auth context.

### C. Permission semantics drift across layers

Проблема:

- `expand_permissions()` використовується не всюди;
- `ContextToken.has_permission()`, service-local AccessManager, helper functions і tool checks не уніфіковані;
- `admin:all`, `admin:*`, `admin` не зведені до одного canonical meaning.

Наслідок:

- одна й та сама capability може бути accepted у межі сервісу і rejected deeper in runtime.

### D. `SecureTool` checks are semantically wrong

Проблема:

- runtime перевіряє tool access переважно за `tool name`;
- `required_permission`, `required_scope`, manifest-declared policy і risk semantics не є authoritative.

Наслідок:

- manifest може бути декларативно багатшим за runtime;
- authorization bundle не стає реальною enforcement surface.

### E. `check_tool_scope(..., "execute")` vs `ToolScope(read|write|admin)`

Проблема:

- scope vocabulary already inconsistent inside Router security flow.

Наслідок:

- risk / HITL policy evaluation не може бути повністю коректною.

### F. Unsafe token extraction still appears in security-sensitive code

Проблема:

- verified/unsafe parsing boundaries нечіткі;
- handler-level code інколи читає token із metadata самостійно.

Наслідок:

- security review стає складною;
- легко випадково використати parse-only helper у critical path.

### G. `get_security_interceptors()` creates false confidence

Проблема:

- docs і назва imply standard security pipeline;
- фактично helper повертає порожній список і покладається на service-local wiring.

### H. `ContextView` is under-protected

Проблема:

- немає first-class admin authorization model;
- read/write admin RPCs не підпорядковані чіткому `RPC -> permission -> tenant` contract.

### I. Tenant targeting is ambiguous

Проблема:

- деякі runtime paths effectively pick `allowed_tenants[0]`;
- project/service code інколи не вимагає explicit target tenant.

### J. Manifest authz surface is under-specified and noisy

Проблема:

- `router.tools[].permission` у формі `tool:execute_medical_sql` дублює те, що вже виражено `tool type + tool name`;
- current schema already has `allowed_tools`, but not a fully normalized authz contract;
- permissions are partly manifest-described, partly runtime-hardcoded.

Наслідок:

- manifest becomes noisy when it repeats implied semantics;
- but still underpowered where real policy is needed.

## Canonical Target Model

## 1. One `AuthorizationEngine` in `contextcore`

Canonical rule:

- усі authorization decisions мають проходити через один engine у `contextcore`;
- service-local `AccessManager` дублікати мають зникнути;
- handlers, interceptors, Router tool wrappers і worker/service helpers не повинні invent власну permission logic.

Proposed surface:

```python
decision = authorize(
    token=verified_token,
    permission="brain:read",
    tenant_id="nszu",
    user_id=None,
    resource=None,
    tool_name=None,
    scope=None,
    service="brain",
    rpc_name="Search",
)
```

Return shape:

- `allowed: bool`
- `reason: str | None`
- `effective_permissions: tuple[str, ...]`
- `effective_tenant: str | None`
- `audit_tags: dict[str, str]`

## 2. Verified auth context as a first-class runtime object

Canonical rule:

- verification happens once at the boundary;
- downstream code receives a `VerifiedAuthContext`, not raw metadata.

Proposed shape:

```python
@dataclass
class VerifiedAuthContext:
    token: ContextToken
    token_string: str
    project_id: str | None
    caller_kind: Literal["project", "service", "user", "admin"]
    effective_permissions: tuple[str, ...]
    effective_tenants: tuple[str, ...]
    active_tenant: str | None
```

Rules:

- interceptors create it;
- handlers read it from context;
- no service should re-parse metadata directly for authorization.

## 3. Separate three policy layers cleanly

The model must distinguish:

1. **Authentication / token verification**
   - signature validity
   - expiry
   - revocation

2. **Capability ceiling**
   - what token is allowed to do at all

3. **Runtime policy**
   - manifest-compiled rules
   - Shield policy-store restrictions
   - HITL / risk / destructive action confirmation

## 4. Canonical permission registry

All runtime permission names must be centralized in:

- [services/contextcore/src/contextcore/permissions/constants.py](/home/oleksii/Projects/contextunity/services/contextcore/src/contextcore/permissions/constants.py)

Rules:

- no ad-hoc permission strings in runtime code;
- one canonical admin wildcard form only;
- one canonical naming convention for:
  - RPC permissions
  - tool permissions
  - registration permissions
  - worker permissions
  - shield/admin/view permissions

Recommended direction:

- keep service namespaces explicit:
  - `router:execute`
  - `brain:read`
  - `worker:submit`
  - `shield:put_secret`
  - `admin:read`
- use derived tool permissions under one namespace:
  - internal runtime form may be `tool:execute:<tool_name>` or `tool:<tool_name>`
  - but manifest must not require writing redundant strings when derivable

## 5. Real attenuation

`TokenBuilder.attenuate()` must guarantee:

- child permissions are subset of parent expanded permissions;
- tenant set cannot widen;
- ttl cannot widen;
- risky scopes cannot widen;
- delegation chain remains auditable.

## 6. Explicit tenant targeting

Canonical rule:

- multi-tenant token does not authorize ambiguous runtime behavior;
- calls that operate on tenant data must resolve one explicit target tenant.

Rules:

- no `allowed_tenants[0]` fallback semantics;
- service boundary checks must verify `target_tenant in token.allowed_tenants`;
- project executors and tool calls must declare target tenant when needed.

## Manifest Contract Expansion

This plan extends the manifest plan. It does **not** replace it.

### Design rule: no redundant permission noise in manifest

This is **bad** for the stable contract when it only restates the tool name:

```yaml
router:
  tools:
    - name: execute_medical_sql
      permission: tool:execute_medical_sql
```

Why this is bad:

- `tool` is already known from section semantics;
- `execute_medical_sql` is already the tool identity;
- this makes manifest noisy without adding policy meaning.

### Canonical tool authz shape

Recommended stable shape:

```yaml
router:
  tools:
    - name: execute_medical_sql
      type: sql
      execution: federated
      authz:
        scope: read
        tenant_binding: explicit
        risk: standard
```

Compiled runtime meaning:

- derived permission key from tool identity
- derived execution capability from tool definition
- explicit manifest policy only where it adds meaning:
  - scope
  - tenant binding
  - risk
  - optional permission override

### Optional override for non-standard authorization

Only when one permission governs multiple tools or a tool maps to a shared capability:

```yaml
router:
  tools:
    - name: bulk_link_products
      type: commerce
      execution: federated
      authz:
        permission_override: commerce:link_products
        scope: write
        risk: confirm
```

Rule:

- `permission_override` is optional;
- standard tools default to derived permission;
- manifest should express policy intent, not repeated identity strings.

### Proposed manifest authz extensions

#### `router.tools[].authz`

Proposed fields:

- `scope`
  - `read`
  - `write`
  - `admin`
- `tenant_binding`
  - `explicit`
  - `inherited`
- `risk`
  - `standard`
  - `confirm`
  - `forbidden`
- `permission_override` (optional)
- `requires_user_binding` (optional)

#### `router.policy.authz`

Proposed fields:

- `allowed_permission_profiles`
- `denied_permissions`
- `hitl_policy_ref`
- `default_tool_scope`
- `default_tenant_binding`

#### `services.<service>.authz`

For direct service integrations:

```yaml
services:
  brain:
    enabled: true
    authz:
      direct_permissions:
        - brain:read
      tenant_scope: required
```

#### `worker.authz`

```yaml
worker:
  mode: trigger-only
  authz:
    submit_permission: worker:submit
    status_permission: worker:status
    tenant_scope: required
```

#### `integration.authz_outputs`

Generated artifacts:

- `rpc_permission_map`
- `tool_authz_bundle`
- `tenant_binding_rules`
- `view_admin_policy`
- `worker_access_policy`

### What must stay out of manifest

- raw permission strings that are purely derived from tool identity
- raw implementation-specific interceptor knobs
- low-level auth metadata transport details
- duplicated service-internal fallback semantics

## File-by-File Implementation Plan

## Phase 1: Core authorization unification in `contextcore`

### 1.1 `services/contextcore/src/contextcore/tokens.py`

Required changes:

- enforce real attenuation in `TokenBuilder.attenuate()`
- normalize `has_permission()` semantics around expanded permissions
- decide whether `user_namespace` is auth input or metadata only
- add delegation provenance if absent

### 1.2 `services/contextcore/src/contextcore/token_utils.py`

Required changes:

- split parse-only vs verify-only APIs cleanly
- make `extract_and_verify_token_from_grpc_metadata()` the only security-safe boundary helper
- redesign `create_grpc_metadata_with_token()` so per-call token attenuation is preserved
- align HTTP propagation helpers with signed serialized token model

### 1.3 `services/contextcore/src/contextcore/sdk/router_client.py`

Required changes:

- ensure outbound Router calls carry the actual narrowed token, not backend-default metadata
- stop silently discarding per-call authorization intent

### 1.4 `services/contextcore/src/contextcore/sdk/stream.py`

Required changes:

- align BiDi stream token propagation with the same verified / attenuated token model
- make stream reconnects preserve canonical auth semantics

### 1.5 `services/contextcore/src/contextcore/signing.py`

Required changes:

- ensure auth backend metadata emission does not silently override per-call narrowed tokens
- separate authentication backend from effective request token semantics

### 1.6 `services/contextcore/src/contextcore/security/interceptors.py`

Required changes:

- delegate final authorization decision to new `AuthorizationEngine`
- accept `VerifiedAuthContext`
- centralize `permission + tenant + scope` logic

### 1.7 `services/contextcore/src/contextcore/security/__init__.py`

Required changes:

- stop returning empty “security interceptor” lists as canonical API
- either generate standard interceptors or remove misleading abstraction

### 1.8 `services/contextcore/src/contextcore/security/guard.py`

Required changes:

- keep validation responsibilities narrow
- avoid mixing verification and business authorization

### 1.9 `services/contextcore/src/contextcore/permissions/constants.py`

Required changes:

- canonicalize all permission strings
- add missing namespaces used in runtime
- normalize admin wildcard semantics

### 1.10 `services/contextcore/src/contextcore/permissions/inheritance.py`

Required changes:

- make inheritance complete and testable
- align `admin` semantics with canonical registry
- ensure expansion rules are used everywhere through one engine

### 1.11 `services/contextcore/src/contextcore/permissions/access.py`

Required changes:

- fold tool/graph/registration access helpers into one common authorization API
- keep only thin convenience wrappers over the canonical engine

### 1.12 `services/contextcore/src/contextcore/permissions/policy.py`

Required changes:

- align `ToolScope` with actual runtime use
- remove invalid `"execute"` ambiguity unless promoted to canonical scope
- make risk/HITL policy compatible with manifest-generated rules

### 1.13 `services/contextcore/src/contextcore/sdk/bootstrap.py`

Required changes:

- compile and attach canonical authz artifacts together with registration bundle generation
- stop hiding authorization behavior behind implicit startup defaults

### 1.14 New module(s)

Recommended additions:

- `services/contextcore/src/contextcore/authz/engine.py`
- `services/contextcore/src/contextcore/authz/context.py`
- `services/contextcore/src/contextcore/authz/compiler.py`

## Phase 2: Remove service-local authorization drift

### 2.0 Proto and client contract alignment

The following contract surfaces must stay aligned with generated/interceptor authorization:

- [services/contextcore/protos/router.proto](/home/oleksii/Projects/contextunity/services/contextcore/protos/router.proto)
- [services/contextcore/protos/brain.proto](/home/oleksii/Projects/contextunity/services/contextcore/protos/brain.proto)
- [services/contextcore/protos/worker.proto](/home/oleksii/Projects/contextunity/services/contextcore/protos/worker.proto)
- [services/contextcore/protos/shield.proto](/home/oleksii/Projects/contextunity/services/contextcore/protos/shield.proto)
- [services/contextcore/protos/admin.proto](/home/oleksii/Projects/contextunity/services/contextcore/protos/admin.proto)
- [services/contextcore/protos/zero.proto](/home/oleksii/Projects/contextunity/services/contextcore/protos/zero.proto)

Client/service drift explicitly called out for correction:

- [services/contextview/src/contextunity/service/admin_service.py](/home/oleksii/Projects/contextunity/services/contextview/src/contextunity/service/admin_service.py)
- [services/contextview/src/contextunity/api/admin_client.py](/home/oleksii/Projects/contextunity/services/contextview/src/contextunity/api/admin_client.py)
- generated `*_pb2.py` / `*_pb2_grpc.py` files after proto updates

### 2.1 `services/contextbrain/src/contextbrain/core/tokens.py`

- remove duplicated `AccessManager`
- migrate service to core authorization engine

### 2.2 `services/contextrouter/src/contextrouter/core/tokens.py`

- remove duplicated `AccessManager`
- migrate Router-specific permission logic to core engine

### 2.3 `services/contextbrain/src/contextbrain/service/helpers.py`

- replace ad-hoc read/write/user/tenant permission checks with engine-backed helpers

### 2.4 `services/contextbrain/src/contextbrain/service/interceptors.py`

- align `RPC_PERMISSION_MAP` with actual proto/handlers
- use generated map where possible

### 2.5 `services/contextworker/src/contextworker/interceptors.py`

- align worker RPC permissions
- remove double enforcement drift where possible

### 2.6 `services/contextworker/src/contextworker/service.py`

- stop re-parsing metadata for authorization
- require verified auth context
- add explicit tenant/resource checks for workflow visibility

### 2.7 `services/contextrouter/src/contextrouter/service/interceptors.py`

- align Router RPC map with actual runtime API
- remove semantic drift between interceptor permission and handler/tool permission

### 2.8 `services/contextrouter/src/contextrouter/service/security.py`

- merge dispatcher-specific auth semantics into canonical engine-backed checks

### 2.9 `services/contextrouter/src/contextrouter/modules/tools/secure.py`

- enforce by compiled permission contract, not by tool name fallback
- consume scope and risk from generated authz bundle

### 2.10 `services/contextrouter/src/contextrouter/cortex/graphs/dispatcher_agent/nodes/security.py`

- align tool scope vocabulary
- consume manifest-compiled tool authz metadata

### 2.11 `services/contextrouter/src/contextrouter/core/agent_config_cache.py`

- reconcile permission profile intersection with canonical engine

### 2.12 `services/contextshield/src/contextshield/service/interceptors.py`

- align shield RPC permission map with live PKI/session-token APIs

### 2.13 `services/contextshield/src/contextshield/service/shield_service.py`

- stop using unsafe extraction paths for tenant/permission decisions

### 2.14 `services/contextzero/src/contextzero/service/interceptors.py`

- validate zero service remains aligned with the canonical registry and generated maps

### 2.15 `services/contextview/src/contextunity/service/server.py`

- add first-class admin permission interceptor wiring

### 2.16 `services/contextview/src/contextunity/service/admin_service.py`

- replace “any valid token” semantics with explicit admin permission checks
- add tenant-aware filtering and write authorization

### 2.17 `services/contextcommerce/src/contextcommerce/core/auth.py`

- align HTTP auth extraction with verified token model

### 2.18 `services/contextcommerce/src/contextcommerce/core/middleware.py`

- attach verified auth context, not raw parsed token

### 2.19 `services/contextcommerce/src/contextcommerce/pim/router_dispatch.py`

- remove hardcoded tenant fallbacks
- ensure outbound attenuation survives transport

### 2.20 `services/contextview/src/contextunity/api/admin_client.py`

- align admin client RPC surface with proto and service
- make admin calls use explicit admin authorization semantics

### 2.21 `services/contextview/src/contextunity/api/admin_token.py`

- align minted/admin helper tokens with canonical permission registry
- remove weak “any valid token is enough” assumptions

## Phase 3: Make manifest authz executable

### 3.1 `services/contextcore/src/contextcore/manifest/models.py`

Required changes:

- make `router.tools[].permission` optional or replace with `authz.permission_override`
- add `router.tools[].authz`
- add service-level `authz` blocks where needed
- ensure schema stays target-state only

### 3.2 `services/contextcore/src/contextcore/manifest/generators.py`

Required changes:

- compile derived tool permissions
- emit canonical `rpc_permission_map`
- emit `tool_authz_bundle`
- emit tenant binding rules
- emit worker/view/admin authz artifacts

### 3.3 `services/contextrouter/src/contextrouter/service/mixins/registration.py`

Required changes:

- register compiled authz bundle together with tools/graph
- stop relying on runtime-only name-based tool security

### 3.4 Generated artifact surface

New/expanded artifacts:

- `router registration bundle`
- `tool_authz_bundle`
- `rpc_permission_map`
- `worker access policy`
- `view admin policy`
- `docs-facing authz summary`

## Phase 4: Tests and drift-prevention

### Core tests

Required additions/updates:

- attenuation subset enforcement tests
- inheritance parity tests
- admin wildcard semantics tests
- signed gRPC metadata roundtrip with narrowed token
- signed HTTP header roundtrip
- verified auth context tests

### Service tests

Required additions/updates:

- complete `RPC_PERMISSION_MAP` parity tests against actual protos
- `ContextView` admin read/write authorization tests
- Router tool authz tests consuming manifest-generated permissions
- worker tenant/resource visibility tests
- commerce outbound propagation tests

### Contract / conformance tests

Required additions/updates:

- no service-local `AccessManager` duplicates
- no raw ad-hoc permission strings outside canonical registry
- no unsafe token extractor in security-sensitive code
- all services wire canonical interceptors

Suggested test files to touch:

- [services/contextrouter/tests/test_interceptors.py](/home/oleksii/Projects/contextunity/services/contextrouter/tests/test_interceptors.py)
- [services/contextrouter/tests/unit/test_service_contracts.py](/home/oleksii/Projects/contextunity/services/contextrouter/tests/unit/test_service_contracts.py)
- [services/contextbrain/tests/test_interceptors.py](/home/oleksii/Projects/contextunity/services/contextbrain/tests/test_interceptors.py)
- plus new tests under `contextcore`, `contextworker`, `contextshield`, `contextview`, `contextcommerce`

## Phase 5: Project migration and manifest updates

This plan must be executed together with manifest migrations, not after them.

### `nszu`

Manifest changes:

- remove noisy explicit tool permission if it only mirrors tool identity
- add `router.tools[].authz.scope = read`
- add explicit tenant binding and service authz sections

Runtime changes:

- SQL tool authorization compiled from manifest
- verified tenant-bound execution in BiDi executor

Project files likely impacted:

- [/home/oleksii/Projects/cu-projects/nszu/src/chat/apps.py](/home/oleksii/Projects/cu-projects/nszu/src/chat/apps.py)
- [/home/oleksii/Projects/cu-projects/nszu/src/chat/router_client.py](/home/oleksii/Projects/cu-projects/nszu/src/chat/router_client.py)
- manifest / overlay artifacts generated for NSZU

### `traverse`

Manifest changes:

- express matcher/gardener/wiki authz through `role_bindings` + tool/group authz
- declare which commerce tools are federated / router-local and with what scope
- define worker submit/status permissions explicitly

Runtime changes:

- commerce connectors stop relying on implicit tenant/path behavior
- worker/background flows stop using hidden auth assumptions

Project files likely impacted:

- [/home/oleksii/Projects/cu-projects/traverse/.mise.toml](/home/oleksii/Projects/cu-projects/traverse/.mise.toml)
- [/home/oleksii/Projects/cu-projects/traverse/connectors/sync_products.py](/home/oleksii/Projects/cu-projects/traverse/connectors/sync_products.py)
- [/home/oleksii/Projects/contextunity/services/contextcommerce/src/contextcommerce/pim/apps.py](/home/oleksii/Projects/contextunity/services/contextcommerce/src/contextcommerce/pim/apps.py)

### `pinkpony`

Manifest changes:

- target manifest stays `remote-router` / `service-integrated`
- authz contract must express worker-heavy orchestration cleanly

Runtime changes:

- remove embedded Router authorization assumptions
- move to generated authz bundle + service-based runtime

Project files likely impacted:

- [/home/oleksii/Projects/cu-projects/pinkpony/src/pinkpony/core/router.py](/home/oleksii/Projects/cu-projects/pinkpony/src/pinkpony/core/router.py)
- [/home/oleksii/Projects/cu-projects/pinkpony/src/pinkpony/config.py](/home/oleksii/Projects/cu-projects/pinkpony/src/pinkpony/config.py)

### `tagrai`

Manifest changes:

- target manifest stays `remote-router` / `service-integrated`
- authz contract must replace direct embedded host assumptions

Runtime changes:

- host/router coupling removed
- generated service authz bindings replace custom embedding-time defaults

Project files likely impacted:

- [/home/oleksii/Projects/cu-projects/tagrai/apps/api/src/main.py](/home/oleksii/Projects/cu-projects/tagrai/apps/api/src/main.py)
- [/home/oleksii/Projects/cu-projects/tagrai/apps/api/src/core/app_settings.py](/home/oleksii/Projects/cu-projects/tagrai/apps/api/src/core/app_settings.py)

## Documentation Sweep

## Known docs/runtime mismatches to eliminate

The docs sweep must explicitly remove these mismatches:

- docs that imply `get_security_interceptors()` provides a complete standard security stack;
- docs that describe `AccessManager` as a coherent global primitive when it is currently duplicated;
- docs that imply interceptor maps are complete when `RPC_PERMISSION_MAP` is stale;
- docs that present `router.tools[].permission` as required manifest noise for standard tools;
- docs that blur token verification, permission authorization, tenant binding, and HITL policy into one concept;
- docs that present `ContextView` as fully admin-protected without a real admin permission model.

## Service fulldocs

Must be updated:

- [services/contextcore/contextcore-fulldoc.md](/home/oleksii/Projects/contextunity/services/contextcore/contextcore-fulldoc.md)
- [services/contextbrain/contextbrain-fulldoc.md](/home/oleksii/Projects/contextunity/services/contextbrain/contextbrain-fulldoc.md)
- [services/contextrouter/contextrouter-fulldoc.md](/home/oleksii/Projects/contextunity/services/contextrouter/contextrouter-fulldoc.md)
- [services/contextshield/contextshield-fulldoc.md](/home/oleksii/Projects/contextunity/services/contextshield/contextshield-fulldoc.md)
- [services/contextworker/contextworker-fulldoc.md](/home/oleksii/Projects/contextunity/services/contextworker/contextworker-fulldoc.md)
- [services/contextzero/contextzero-fulldoc.md](/home/oleksii/Projects/contextunity/services/contextzero/contextzero-fulldoc.md)
- [services/contextview/contextview-fulldoc.md](/home/oleksii/Projects/contextunity/services/contextview/contextview-fulldoc.md)
- [services/contextcommerce/contextcommerce-fulldoc.md](/home/oleksii/Projects/contextunity/services/contextcommerce/contextcommerce-fulldoc.md)

## Service READMEs

Must be reviewed and updated:

- [services/contextcore/README.md](/home/oleksii/Projects/contextunity/services/contextcore/README.md)
- [services/contextbrain/README.md](/home/oleksii/Projects/contextunity/services/contextbrain/README.md)
- [services/contextrouter/README.md](/home/oleksii/Projects/contextunity/services/contextrouter/README.md)
- [services/contextshield/README.md](/home/oleksii/Projects/contextunity/services/contextshield/README.md)
- [services/contextworker/README.md](/home/oleksii/Projects/contextunity/services/contextworker/README.md)
- [services/contextzero/README.md](/home/oleksii/Projects/contextunity/services/contextzero/README.md)
- [services/contextview/README.md](/home/oleksii/Projects/contextunity/services/contextview/README.md)
- [services/contextcommerce/README.md](/home/oleksii/Projects/contextunity/services/contextcommerce/README.md)

## Root / architecture docs

Must be updated:

- [docs/projects.md](/home/oleksii/Projects/contextunity/docs/projects.md)
- [docs/contextunity-fulldoc.md](/home/oleksii/Projects/contextunity/docs/contextunity-fulldoc.md)
- [docs/architecture.md](/home/oleksii/Projects/contextunity/docs/architecture.md)
- [docs/deployment.md](/home/oleksii/Projects/contextunity/docs/deployment.md)
- [docs/infrastructure-services.md](/home/oleksii/Projects/contextunity/docs/infrastructure-services.md)
- [docs/README.md](/home/oleksii/Projects/contextunity/docs/README.md)

## Website docs

High-priority rewrites/updates:

- [docs/website/src/content/docs/core/permissions.md](/home/oleksii/Projects/contextunity/docs/website/src/content/docs/core/permissions.md)
- [docs/website/src/content/docs/core/security.md](/home/oleksii/Projects/contextunity/docs/website/src/content/docs/core/security.md)
- [docs/website/src/content/docs/core/security-scope.md](/home/oleksii/Projects/contextunity/docs/website/src/content/docs/core/security-scope.md)
- [docs/website/src/content/docs/concepts/contexttoken.md](/home/oleksii/Projects/contextunity/docs/website/src/content/docs/concepts/contexttoken.md)
- [docs/website/src/content/docs/concepts/contextunit.md](/home/oleksii/Projects/contextunity/docs/website/src/content/docs/concepts/contextunit.md)
- [docs/website/src/content/docs/core/sdk.md](/home/oleksii/Projects/contextunity/docs/website/src/content/docs/core/sdk.md)
- [docs/website/src/content/docs/core/brain-client.md](/home/oleksii/Projects/contextunity/docs/website/src/content/docs/core/brain-client.md)
- [docs/website/src/content/docs/router/tools.md](/home/oleksii/Projects/contextunity/docs/website/src/content/docs/router/tools.md)
- [docs/website/src/content/docs/router/dispatcher.md](/home/oleksii/Projects/contextunity/docs/website/src/content/docs/router/dispatcher.md)
- [docs/website/src/content/docs/router/agents.md](/home/oleksii/Projects/contextunity/docs/website/src/content/docs/router/agents.md)
- [docs/website/src/content/docs/worker/workflows.md](/home/oleksii/Projects/contextunity/docs/website/src/content/docs/worker/workflows.md)
- [docs/website/src/content/docs/worker/agents.md](/home/oleksii/Projects/contextunity/docs/website/src/content/docs/worker/agents.md)
- [docs/website/src/content/docs/worker/configuration.md](/home/oleksii/Projects/contextunity/docs/website/src/content/docs/worker/configuration.md)
- [docs/website/src/content/docs/brain/index.mdx](/home/oleksii/Projects/contextunity/docs/website/src/content/docs/brain/index.mdx)
- [docs/website/src/content/docs/brain/knowledge.md](/home/oleksii/Projects/contextunity/docs/website/src/content/docs/brain/knowledge.md)
- [docs/website/src/content/docs/brain/memory.md](/home/oleksii/Projects/contextunity/docs/website/src/content/docs/brain/memory.md)
- [docs/website/src/content/docs/brain/rag.md](/home/oleksii/Projects/contextunity/docs/website/src/content/docs/brain/rag.md)
- [docs/website/src/content/docs/router/index.mdx](/home/oleksii/Projects/contextunity/docs/website/src/content/docs/router/index.mdx)
- [docs/website/src/content/docs/core/index.mdx](/home/oleksii/Projects/contextunity/docs/website/src/content/docs/core/index.mdx)
- [docs/website/src/content/docs/view.mdx](/home/oleksii/Projects/contextunity/docs/website/src/content/docs/view.mdx)
- [docs/website/src/content/docs/shield.mdx](/home/oleksii/Projects/contextunity/docs/website/src/content/docs/shield.mdx)
- [docs/website/src/content/docs/architecture.md](/home/oleksii/Projects/contextunity/docs/website/src/content/docs/architecture.md)
- [docs/website/src/content/docs/quickstart.md](/home/oleksii/Projects/contextunity/docs/website/src/content/docs/quickstart.md)

Secondary consistency pass:

- [docs/website/src/content/docs/index.mdx](/home/oleksii/Projects/contextunity/docs/website/src/content/docs/index.mdx)
- [docs/website/src/content/docs/infra/services.md](/home/oleksii/Projects/contextunity/docs/website/src/content/docs/infra/services.md)
- [docs/website/src/content/docs/concepts/grpc.md](/home/oleksii/Projects/contextunity/docs/website/src/content/docs/concepts/grpc.md)
- [docs/website/src/content/docs/concepts/glossary.md](/home/oleksii/Projects/contextunity/docs/website/src/content/docs/concepts/glossary.md)
- [docs/website/src/content/docs/core/configuration.md](/home/oleksii/Projects/contextunity/docs/website/src/content/docs/core/configuration.md)
- [docs/website/src/content/docs/core/discovery.md](/home/oleksii/Projects/contextunity/docs/website/src/content/docs/core/discovery.md)
- [docs/website/src/content/docs/router/configuration.md](/home/oleksii/Projects/contextunity/docs/website/src/content/docs/router/configuration.md)
- [docs/website/src/content/docs/commerce/index.mdx](/home/oleksii/Projects/contextunity/docs/website/src/content/docs/commerce/index.mdx)
- [docs/website/src/content/docs/commerce/matcher.mdx](/home/oleksii/Projects/contextunity/docs/website/src/content/docs/commerce/matcher.mdx)
- [docs/website/src/content/docs/commerce/enrichment.mdx](/home/oleksii/Projects/contextunity/docs/website/src/content/docs/commerce/enrichment.mdx)

## Diagrams / assets

Must be reviewed for semantic drift:

- [docs/website/src/assets/diagrams/concepts-contexttoken.d2](/home/oleksii/Projects/contextunity/docs/website/src/assets/diagrams/concepts-contexttoken.d2)
- [docs/website/src/assets/diagrams/concepts-contextunit.d2](/home/oleksii/Projects/contextunity/docs/website/src/assets/diagrams/concepts-contextunit.d2)
- [docs/website/src/assets/diagrams/architecture-sequence.d2](/home/oleksii/Projects/contextunity/docs/website/src/assets/diagrams/architecture-sequence.d2)
- [docs/website/src/assets/diagrams/view.d2](/home/oleksii/Projects/contextunity/docs/website/src/assets/diagrams/view.d2)

## Acceptance Criteria

- no duplicated `AccessManager` remains outside `contextcore`;
- one canonical verified auth context exists and is used by all security-sensitive boundaries;
- `TokenBuilder.attenuate()` enforces true capability narrowing;
- gRPC and HTTP outbound propagation preserve actual narrowed token semantics;
- every service has an explicit, accurate `RPC -> permission` contract or generated equivalent;
- `ContextView` has a real admin authorization model;
- Router tool authorization consumes manifest-generated authz bundle rather than tool-name heuristics;
- stable manifest no longer requires redundant `permission: tool:<tool_name>` noise for standard tools;
- `nszu`, `traverse`, `pinkpony`, `tagrai` manifests and overlays can express authorization intent cleanly;
- docs, website docs, service fulldocs and diagrams all describe the same authorization model.

## Recommended Execution Order

1. Fix core token attenuation and outbound metadata semantics.
2. Introduce `AuthorizationEngine` and `VerifiedAuthContext` in `contextcore`.
3. Unify service interceptors and remove service-local `AccessManager` drift.
4. Extend manifest authz contract and generators.
5. Migrate Router tool enforcement to compiled authz bundles.
6. Migrate `nszu` then `traverse`.
7. Migrate `pinkpony` then `tagrai`.
8. Perform full docs + website sweep only after runtime semantics are stable.
