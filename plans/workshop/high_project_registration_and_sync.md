# Project Registration & Sync Pipeline (Workshop)

> **Status**: PLAN
> **Created**: 2026-04-01
> **Scope**: Workshop (CI/CD DevOps processor), View (Admin Approval UI)

## 0. Executive Summary

Transition the project registration process and security policy validation from scattered Ansible scripts on application servers (push-model) to a centralized infrastructure factory using **ContextWorkshop**. 

By making **ContextWorkshop** the single infrastructural backend endpoint for manifest ingestion, the application infrastructure scripts no longer need to know internal gRPC endpoints or house raw Shield API keys. Meanwhile, **ContextView** acts strictly as the human interface (Human-in-the-Loop) to approve any resulting security deltas.

---

## 1. Architectural Separation (Control Plane)

### Current State
Ansible SSHs into VMs -> Parses local `contextunity.project.yaml` -> Runs python scripts that talk directly to `ContextShield` DB or gRPC.

### Target State (Workshop/View Federation)
```mermaid
graph TD
    A[Ansible / CI Pipeline] -->|curl: POST Manifest| B[ContextWorkshop API]
    B -->|Parse & Diff Generation| B
    B -->|Submit HITL Workflow| C(Temporal Workflow Checkpoint)
    D[Admin via ContextView UI] -->|Reviews Diff| C
    D -->|Click Approve| C
    C -->|gRPC: SyncProjectPolicy| E[ContextShield]
    C -->|gRPC: RegisterTemplate| F[ContextRouter]
    G[Project Python SDK] -->|gRPC: Fetch/Consume Runtime Config| F
```

- **ContextWorkshop** becomes the only infrastructural component with `shield:policy:write` rights.
- Custom application servers no longer require access to Shield or its keys.

---

## 2. Infrastructure Flow

### 2.1 Pushing from CI/CD
Ansible playbooks will be simplified across all projects. Instead of managing complex dependencies and secrets, the deploy pipeline issues a standard REST call:
```bash
curl -X POST https://api.contextworkshop.net/v1/projects/sync \
     -H "Authorization: Bearer <WORKSHOP_DEPLOY_TOKEN>" \
     -F "manifest=@contextunity.project.yaml"
```

### 2.2 Processing in ContextWorkshop
1. Instantiates a Temporal Workflow inside ContextWorker.
2. The Workflow extracts the security schemas, tool requirements, and LLM bindings from the manifest.
3. Retrieves the current state from Shield to compute the **Delta (Diff)**: *Which tools are being added? Which rights are revoked?*
4. The Workflow performs a LangGraph `interrupt()` or relies on Temporal Signals, halting execution to require visual approval.

### 2.3 Approval in ContextView
1. The **ContextView Dashboard** parses the "Pending Approval" state of the Workflow.
2. It visually renders the Diff to the administrator.
3. Upon confirmation, ContextView issues the resume Signal/gRPC call back to the Workshop's workflow structure.

### 2.4 Final Application
ContextWorkshop resumes and definitively completes registration by targeting internal infrastructure:
- `SyncProjectPolicy` via gRPC to **ContextShield**.
- `RegisterGraphTemplate` via gRPC to **ContextRouter**.

---

## 3. Security (Isolation)

Since ContextWorkshop is now the central infrastructure hub:
1. It is authenticated internally within the mesh using a unique **Service Identity Token** signed natively.
2. Project software applications (*data plane*) are *completely stripped* of the ability to register their own global manifest capabilities. They can only strictly *consume* whatever was pre-registered by Workshop.

## 4. Risk Analysis
- **Single Point of Failure**: If Workshop goes down, CI/CD registration of new deployments halts. (Mitigation: Workshop is deployed as a standard HA resilient Temporal client).
- **Vulnerability Chain**: If an attacker gains access to ContextWorkshop, they will be able to generate and inject malicious Shield policies across the ecosystem. 
  - **Mitigation**: `api.contextworkshop.net` MUST NEVER be exposed to the public internet. It must exist exclusively within the internal mesh or behind strict zero-trust perimeters (Cloudflare Access/VPNs) with robust IP Allow-lists.
