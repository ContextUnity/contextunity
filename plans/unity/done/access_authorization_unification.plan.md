---
name: Unified Authorization & AccessManager
overview: Unify permission checking, tenant/user/tool authorization, and ContextUnit access control in ContextUnity via one canonical `AuthorizationEngine`, manifest-driven policy compilation, coordinated migration for `contextmed`, `traverse`, `pinkpony`, `tagrai`, and a full docs sweep without forgotten tails.
todos:
  - id: audit-core-authz
    content: Fix the code-verified current model of `ContextToken`, permission inheritance, service interceptors, AccessManager duplication, and tool authorization
    status: done
  - id: define-authz-target
    content: Define the canonical target authorization model for all ContextUnity services
    status: done
  - id: manifest-authz-extension
    content: Design manifest contract extensions for authz without noise and runtime semantics duplication
    status: done
  - id: service-file-matrix
    content: Create a file-by-file backlog for contextcore, contextrouter, contextbrain, contextworker, contextshield, contextzero, contextview, contextcommerce
    status: done
  - id: docs-website-sweep
    content: Compile a full list of docs / fulldoc / website updates for the new authorization model
    status: done
  - id: project-migration-authz
    content: Document simultaneous migration of project manifests and authz runtime for contextmed, traverse, pinkpony, tagrai
    status: done
isProject: false
---

# Unified Authorization & AccessManager Plan

**Related Plans:**
- [Unified Project Manifest](../unified_project_manifest_66253c21.plan.md)
- [Security: Per-Project Signing & Token Isolation](./security_asymmetric_isolation.plan.md)

## Goal

Formulate one canonical authorization plan for `ContextUnity` that:

- Removes the duplication of `AccessManager` and scattered permission logic;
- Separates **token verification** from **authorization decisions**, while bringing them into a single coherent pipeline;
- Makes `ContextToken` attenuation real, not nominal;
- Unifies `RPC -> permission`, `tool -> permission`, `tenant -> authorization`, and `user/resource -> authorization`;
- Integrates with `contextunity.project.yaml` without manifest noise and duplicate runtime internals;
- Provides a single complete execution path for migrating connected projects;
- Covers code, tests, documentation, website docs, and generated artifacts without forgotten tails.

## Canonical Direction

This plan does not replace the manifest plan and does not exist separately from it.

Correct interpretation:

- `unified_project_manifest_66253c21.plan.md` defines the **project-to-platform contract**;
- this plan defines the **authorization model** that fulfills this contract in runtime;
- `security_asymmetric_isolation.plan.md` defines the **signing / identity bootstrap / session token model**;
- all three plans must evolve together.

## Cross-Plan Dependencies

| This plan phase | Depends on Manifest plan | Nature |
|---|---|---|
| Phase 2: Manifest authz contract | `v1alpha Target Schema`, `Migration Overlay`, `BiDi` mini-spec, `Worker` mini-spec | Authz model must fit into the schema without duplicating runtime semantics |
| Phase 5: Project migration | Phase 5-6 manifest pilots | Project manifests, overlays, generators, and authz migration must change synchronously |

| This plan phase | Depends on Security plan | Nature |
|---|---|---|
| Phase 1: Verified auth context | Security phases on verified token path | Authorization engine functions only with an already verified token |
| Phase 3: Service interception | Security interceptor rewrite | Service interceptors must operate on a shared token verification model |

**Execution order:**

1. Security bootstrap / verified token path
2. Core authorization unification
3. Manifest authz contract + generators
4. Service migration
5. Project manifest / overlay migration

## Problem Statement

`ContextUnity` is already progressively adopting proper token signature validation, but authorization remains fragmented:

- different services verify permissions differently;
- `AccessManager` is not a single core primitive;
- inheritance, wildcards, and admin semantics are inconsistent;
- tool authorization in the Router is disconnected from the manifest contract;
- tenant/user/resource checks exist in multiple incompatible locations;
- docs often describe one model, while the code executes another.

Result:

- it is difficult to reason about system security holistically;
- the manifest cannot act as a true policy contract;
- project migrations run the risk of porting old chaos onto a new declarative surface.

Historical Problems Resolved:

- Docs and naming formerly implied a standard security pipeline, but the helper returned an empty list and relied on service-local wiring.
- There was no first-class admin authorization model. Read/write admin RPCs were not governed by a clear `RPC -> permission -> tenant` contract.
- Some runtime paths effectively picked `allowed_tenants[0]`.
- Project/service code sometimes did not require an explicit target tenant.


## Canonical Authorization Model

Canonical rule:

- All authorization decisions must pass through one engine in `contextcore`.
- Service-local `AccessManager` duplicates must disappear.
- Handlers, interceptors, Router tool wrappers, and worker/service helpers must not invent their own permission logic.

Proposed surface:

```python
decision = authorize(
    token=verified_token,
    permission="brain:read",
    tenant_id="contextmed",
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



## Acceptance Criteria
n
- no duplicated `AccessManager` remains outside `contextcore`;
- one canonical verified auth context exists and is used by all security-sensitive boundaries;
- `TokenBuilder.attenuate()` enforces true capability narrowing;
- gRPC and HTTP outbound propagation preserve actual narrowed token semantics;
- every service has an explicit, accurate `RPC -> permission` contract or generated equivalent;
- `ContextView` has a real admin authorization model;
- Router tool authorization consumes manifest-generated authz bundle rather than tool-name heuristics;
- stable manifest no longer requires redundant `permission: tool:<tool_name>` noise for standard tools;
- connected projects' manifests and overlays can express authorization intent cleanly;
- docs, website docs, service fulldocs and diagrams all describe the same authorization model.

