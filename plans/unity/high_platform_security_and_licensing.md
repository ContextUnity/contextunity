# Platform Security, Licensing & Commercial Protection

> **Status**: 📋 Planning
> **Created**: 2026-02-18
> **Priority**: HIGH
> **Scope**: Cross-cutting — Shield, Core, Router, Zero, Workshop
> **Blast Radius**: High (affects all closed-source services + CI/CD)
> **Depends on**: `shield/high_secrets_vault_and_encryption.md` (Ed25519 keys), `token-enforcement-plan.md` (ContextToken)

---

## 0. Executive Summary

Three pillars of commercial protection for ContextUnity B2B licensing:

1. **AOT Compilation** — Nuitka/Cython compilation of closed-source modules (Shield, Zero, Workshop)
   into native binaries (`.so`/`.pyd`), eliminating source-code readability
2. **Ed25519 License Signing** — Cryptographic license enforcement using existing ContextCore/Shield
   Ed25519 infrastructure; license files signed with private key, verified with compiled-in public key
3. **Technical Security Audit** — Pentest & Red Team strategy for a $1,500–$3,000 AppSec engagement

---

## 1. AOT Compilation (Closed-Source Binary Protection)

### 1.1 What Gets Compiled

| Module | Reason | Open-Source? |
|--------|--------|-------------|
| **ContextShield** | Security engine, policy, token signing | ❌ Closed |
| **ContextZero** | PII masking, privacy proxy | ❌ Closed |
| **ContextWorkshop** | Pipeline compiler, MCP, DevOps | ❌ Closed |
| **ContextRouter** (cortex/) | Agent orchestration graphs | ❌ Closed |
| **ContextCore** | Types, SDK, protocols | ✅ Open (shared kernel) |
| **ContextBrain** | RAG, memory, gRPC service | ✅ Open |
| **ContextWorker** | Temporal orchestration | ✅ Open |

### 1.2 Compilation Strategy: Nuitka

**Why Nuitka over Cython:**
- Nuitka compiles entire Python packages → `.so` without manual annotation
- Cython requires `.pyx` conversion, `cdef` annotations, loses Pydantic compat
- Nuitka supports `gRPC`, `Pydantic`, `asyncio` out of the box
- Output: C-compiled shared libraries, stripping Python bytecode

```bash
# Example: compile contextshield package to binary module
python -m nuitka \
  --module src/contextshield \
  --include-package=contextshield \
  --no-pyi-file \
  --remove-output \
  --output-dir=dist/
```

**Result:** `contextshield.cpython-313-x86_64-linux-gnu.so` — drop-in replacement for the source package.

### 1.3 CI/CD Pipeline Integration

```yaml
# .github/workflows/build-binary.yml
name: Build Binary Packages

on:
  release:
    types: [published]

jobs:
  compile:
    strategy:
      matrix:
        module: [contextshield, contextzero, contextworkshop]
        os: [ubuntu-24.04]
        python: ["3.13"]

    steps:
      - uses: actions/checkout@v4

      - name: Install Nuitka
        run: pip install nuitka ordered-set

      - name: Compile ${{ matrix.module }}
        run: |
          python -m nuitka \
            --module services/${{ matrix.module }}/src/${{ matrix.module }} \
            --include-package=${{ matrix.module }} \
            --no-pyi-file \
            --output-dir=dist/${{ matrix.module }}/

      - name: Build Docker image with compiled binaries
        run: |
          docker build \
            -f infrastructure/docker/Dockerfile.${{ matrix.module }}.binary \
            -t ghcr.io/contextunity/${{ matrix.module }}:${{ github.ref_name }}-binary \
            .
```

### 1.4 Docker Image Structure (Binary Distribution)

```dockerfile
# infrastructure/docker/Dockerfile.contextshield.binary
FROM python:3.13-slim

# Install runtime dependencies only (no source)
COPY requirements.runtime.txt /tmp/
RUN pip install --no-cache-dir -r /tmp/requirements.runtime.txt

# Copy COMPILED binary modules (not source)
COPY dist/contextshield/*.so /opt/contextshield/
COPY dist/contextzero/*.so /opt/contextzero/

# Copy open-source packages (source is fine)
COPY services/contextcore/src/contextcore /opt/contextcore/
COPY services/contextbrain/src/contextbrain /opt/contextbrain/

# License verification runs on import
ENV PYTHONPATH=/opt
ENTRYPOINT ["python", "-m", "contextshield"]
```

### 1.5 Files to Create

| File | Description |
|------|-------------|
| `infrastructure/docker/Dockerfile.contextshield.binary` | Binary Shield image |
| `infrastructure/docker/Dockerfile.contextzero.binary` | Binary Zero image |
| `infrastructure/docker/Dockerfile.contextworkshop.binary` | Binary Workshop image |
| `infrastructure/nuitka/compile.sh` | Compilation script (all modules) |
| `infrastructure/nuitka/requirements.runtime.txt` | Runtime-only deps (no dev) |
| `.github/workflows/build-binary.yml` | CI/CD for binary builds |

---

## 2. Ed25519 License Signing System

### 2.1 Architecture

```
YOU (Private Key Holder)                    CLIENT (Docker Image)
────────────────────────                    ─────────────────────
1. Generate Ed25519 keypair
   Private key → USB / KMS
   Public key  → compiled into binary

2. Sign license JSON:                       4. On service startup:
   {                                           contextshield.license.verify()
     "client": "Agency_X",                       │
     "tenant_id": "agency-x",                    ├─ Read /etc/cu/license.json
     "expires": "2026-12-31",                    ├─ Read embedded public key
     "tenant_limit": 5,                          ├─ Verify Ed25519 signature
     "services": ["router", "brain",             ├─ Check expiry date
                   "shield", "zero"],             ├─ Check tenant_limit
     "issued_at": "2026-02-18",                  ├─ Check allowed services
     "serial": "CU-2026-0001"                    │
   }                                             ├─ ✅ PASS → boot normally
                                                  └─ ❌ FAIL → exit(1)
3. Deliver:
   - Docker Compose file
   - license.json (signed)
   - license.json.sig (Ed25519 signature)
```

### 2.2 License Model

```python
# contextshield/licensing/models.py
from pydantic import BaseModel, Field
from datetime import date

class LicensePayload(BaseModel):
    """License file schema (JSON, signed with Ed25519)."""

    client: str = Field(description="Client company name")
    tenant_id: str = Field(description="Tenant identifier in ContextUnity")
    serial: str = Field(description="License serial number (CU-YYYY-NNNN)")
    issued_at: date = Field(description="Issue date")
    expires: date = Field(description="Expiration date")
    tenant_limit: int = Field(default=1, description="Max tenants allowed")
    services: list[str] = Field(
        default_factory=lambda: ["router", "brain"],
        description="Allowed services: router, brain, shield, zero, worker, workshop",
    )
    features: dict[str, bool] = Field(
        default_factory=dict,
        description="Feature flags: pii_masking, voice_mode, analytics, etc.",
    )
```

### 2.3 License Verification (Compiled into Binary)

```python
# contextshield/licensing/verifier.py
"""License verifier — compiled into .so via Nuitka.

The PUBLIC_KEY is hardcoded here. The private key NEVER touches this file.
After Nuitka compilation, extracting or modifying the public key
requires reverse-engineering C-compiled machine code.
"""
import sys
import json
import logging
from datetime import date
from pathlib import Path

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
from cryptography.hazmat.primitives.serialization import load_pem_public_key

logger = logging.getLogger(__name__)

# Public key embedded at build time (replaced by CI/CD or build script)
_PUBLIC_KEY_PEM = b"""-----BEGIN PUBLIC KEY-----
MCowBQYDK2VwAyEA... (Ed25519 public key — injected during build)
-----END PUBLIC KEY-----"""

_LICENSE_DIR = Path("/etc/contextunity/")
_LICENSE_FILE = _LICENSE_DIR / "license.json"
_SIGNATURE_FILE = _LICENSE_DIR / "license.json.sig"


def verify_license() -> dict:
    """Verify license on service startup. Returns license payload or exit(1)."""

    if not _LICENSE_FILE.exists():
        logger.critical("LICENSE MISSING: %s not found. Exiting.", _LICENSE_FILE)
        sys.exit(1)

    if not _SIGNATURE_FILE.exists():
        logger.critical("SIGNATURE MISSING: %s not found. Exiting.", _SIGNATURE_FILE)
        sys.exit(1)

    # Load license data
    license_bytes = _LICENSE_FILE.read_bytes()
    signature = _SIGNATURE_FILE.read_bytes()

    # Verify Ed25519 signature
    try:
        public_key: Ed25519PublicKey = load_pem_public_key(_PUBLIC_KEY_PEM)
        public_key.verify(signature, license_bytes)
    except Exception:
        logger.critical("LICENSE INVALID: cryptographic signature verification failed. Exiting.")
        sys.exit(1)

    # Parse and validate
    license_data = json.loads(license_bytes)

    # Check expiration
    expires = date.fromisoformat(license_data["expires"])
    if date.today() > expires:
        logger.critical("LICENSE EXPIRED on %s. Contact support. Exiting.", expires)
        sys.exit(1)

    logger.info(
        "License verified: client=%s serial=%s expires=%s services=%s",
        license_data["client"],
        license_data["serial"],
        license_data["expires"],
        license_data["services"],
    )
    return license_data
```

### 2.4 License CLI Tool (Private — Your Machine Only)

```python
# scripts/license_tool.py (NEVER shipped to clients)
"""License generation tool — runs on YOUR machine only.

Usage:
    python scripts/license_tool.py generate \
        --client "Agency X" \
        --tenant-id "agency-x" \
        --expires 2026-12-31 \
        --tenant-limit 5 \
        --services router,brain,shield,zero \
        --private-key /path/to/ed25519_private.pem \
        --output ./licenses/agency-x/

    python scripts/license_tool.py verify \
        --license ./licenses/agency-x/license.json \
        --public-key ./keys/ed25519_public.pem
"""
```

### 2.5 Integration Points

```python
# In each closed-source service startup:

# contextshield/__main__.py
from contextshield.licensing.verifier import verify_license

def main():
    license_data = verify_license()  # exit(1) if invalid

    # Check this service is licensed
    if "shield" not in license_data.get("services", []):
        logger.critical("ContextShield not included in license. Exiting.")
        sys.exit(1)

    # Normal startup...
    serve()
```

### 2.6 Files to Create

| File | Location | Description |
|------|----------|-------------|
| `licensing/__init__.py` | contextshield | Exports |
| `licensing/models.py` | contextshield | LicensePayload Pydantic model |
| `licensing/verifier.py` | contextshield | License verification (compiled) |
| `licensing/constants.py` | contextshield | Feature flag constants |
| `scripts/license_tool.py` | repo root (NEVER shipped) | License generation CLI |
| `tests/test_licensing.py` | contextshield | Verification tests |

---

## 3. Technical Security Audit (Pentest Strategy)

### 3.1 Scope for AppSec Engagement ($1,500–$3,000)

**Target**: Hire a senior AppSec engineer (Python/gRPC experience) for a focused technical pentest.

### 3.2 Attack Vectors to Test

| # | Attack Vector | Target Service | ТЗ (Terms of Reference) |
|---|--------------|---------------|------------------------|
| 1 | **Prompt Injection → Code Execution** | Router → Worker | "Craft a prompt that bypasses ContextShield guard and executes arbitrary shell commands in the Worker sandbox" |
| 2 | **Memory Dump (RAM)** | Zero | "During an active `destroy_session()`, dump RAM and search for ephemeral AES-256 keys or plaintext PII" |
| 3 | **Token Forgery** | Shield | "Forge a valid ContextToken without the private key. Attempt replay attacks with expired tokens" |
| 4 | **gRPC Interception** | All services | "Intercept gRPC traffic between Router↔Brain. Attempt MITM with self-signed certs" |
| 5 | **Tenant Isolation Bypass** | Brain, Shield | "As tenant A, attempt to access tenant B's knowledge nodes, secrets, or agent traces" |
| 6 | **License Bypass** | Shield (binary) | "Given the compiled .so binary, attempt to bypass license verification or extract the public key" |
| 7 | **PII Leakage** | Zero, Router | "Send data through the PII masking pipeline and verify no PII appears in logs, traces, or error messages" |

### 3.3 Deliverables from Pentest

1. **Pentest Report** (Executive Summary) — PDF, suitable for CTO-level sharing
2. **Vulnerability List** — Severity-rated (Critical/High/Medium/Low/Info)
3. **Remediation Recommendations** — Specific code-level fixes
4. **Retest Confirmation** — After fixes, verify vulnerabilities are closed

### 3.4 Pre-Pentest Preparation

- [ ] Set up isolated test cluster (separate from production)
- [ ] Create test tenant with sample data (no real PII)
- [ ] Provide auditor with:
  - Architecture diagram (service mesh topology)
  - gRPC proto files (public interface)
  - Test credentials and access
  - Docker Compose for local environment setup
- [ ] Sign NDA with auditor

### 3.5 Post-Pentest Actions

- [ ] Fix all Critical and High vulnerabilities
- [ ] Document fixes in `docs/security/pentest-remediation.md`
- [ ] Re-run pentest on fixed issues
- [ ] Store final report in secure location (NOT in git)
- [ ] Create "Security" page for marketing (summary, not full report)

---

## 4. Implementation Roadmap

### Phase 1: License Infrastructure (3–4 days)

- [ ] 1.1 Create `LicensePayload` Pydantic model in Shield
- [ ] 1.2 Implement `verify_license()` in Shield
- [ ] 1.3 Create `scripts/license_tool.py` (generation CLI)
- [ ] 1.4 Generate Ed25519 keypair (store private on USB/KMS)
- [ ] 1.5 Wire license verification into Shield startup
- [ ] 1.6 Wire license verification into Zero startup
- [ ] 1.7 Wire license verification into Workshop startup
- [ ] 1.8 Tests: valid license, expired, forged, missing, wrong services
- Depends on: `shield/high_secrets_vault_and_encryption.md` § Ed25519

### Phase 2: AOT Compilation Pipeline (2–3 days)

- [ ] 2.1 Install Nuitka, test compilation of contextshield
- [ ] 2.2 Resolve Nuitka compatibility issues (Pydantic, gRPC, asyncio)
- [ ] 2.3 Create `infrastructure/nuitka/compile.sh`
- [ ] 2.4 Create binary Dockerfiles
- [ ] 2.5 Create GitHub Actions workflow for binary builds
- [ ] 2.6 Verify: compiled binary passes all existing tests
- [ ] 2.7 Verify: license check works in compiled binary
- Depends on: Phase 1

### Phase 3: Security Audit Preparation (1–2 days)

- [ ] 3.1 Prepare isolated test cluster
- [ ] 3.2 Write attack-vector TORs (Terms of Reference)
- [ ] 3.3 Find AppSec engineer (HackerOne, Upwork)
- [ ] 3.4 NDA + engagement
- Depends on: Phase 2, deployed cluster

### Phase 4: Pentest Execution & Remediation (1–2 weeks)

- [ ] 4.1 Pentest execution (auditor)
- [ ] 4.2 Receive report
- [ ] 4.3 Fix vulnerabilities
- [ ] 4.4 Retest
- [ ] 4.5 Archive final report
- Depends on: Phase 3

---

## Risks & Mitigations

| Risk | Probability | Impact | Mitigation |
|------|------------|--------|------------|
| Nuitka fails on complex Pydantic models | Medium | High | Test early; fallback to Cython for specific modules |
| gRPC stubs incompatible with Nuitka | Low | Critical | Compiled modules import protobuf stubs from non-compiled contextcore |
| License bypass via Python import hook | Low | Medium | Compiled code doesn't expose standard import paths |
| Pentest reveals critical vulnerability | High | Critical | Budget time for fixes before first B2B sale |
| Master key for license signing gets lost | Low | Critical | Backup on encrypted USB + cloud KMS escrow |

## Not in Scope

- ❌ SaaS license server (phone-home validation) — too much infra for current stage
- ❌ Hardware dongles — outdated for cloud-native deployment
- ❌ Obfuscation without compilation — easily reversed, false sense of security
- ❌ SOC2 / ISO27001 formal compliance — $30k+, paper exercise, not needed yet
