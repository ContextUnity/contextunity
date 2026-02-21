---
title: "Enterprise Compliance & Key Management"
description: "How ContextShield integrates with Cloud Key Management Systems (KMS), hardware security modules, and automated compliance checking for SOC2, HIPAA, and GDPR."
---

Enterprise deployments of ContextUnity follow strict Security-by-Design invariants, specifically regarding Secret Management and Token Signing. These features are encapsulated within **ContextShield**, freeing the core modules from enterprise infrastructure assumptions.

## 1. Compliance Checker

ContextShield includes an automated `ComplianceChecker` engine designed to audit the system's operational posture dynamically and output compliance reports.

It verifies whether the deployment meets the necessary operational guidelines for **SOC2**, **GDPR**, **HIPAA**, and **PCI-DSS**.

```python
from contextshield.compliance import ComplianceChecker

checker = ComplianceChecker(standards=["soc2", "hipaa"])
report = checker.check()

if not report.passed:
    print(f"FAILED: {report.summary()}")
```

### Compliance Standard Validations
1. **SOC2 Type II**: Validates the presence of Audit Logging config, TLS configuration mapping, and mandatory Token Signing.
2. **GDPR**: Validates that privacy masking policies (via ContextZero bindings) are linked into the Shield policy engine and PII boundaries exist.
3. **HIPAA**: Ensures rigorous KMS-backed encryption settings and enforces file-level permissions checks (e.g., forbidding `0644` permissions on any fallback local keys).
4. **PCI-DSS**: Enforces strict TLS settings and checks for the complete absence of local environment `os.environ` secret ingestion.

## 2. Hardware-Backed Signing (Cloud KMS)

By default in development, ContextUnity uses local Ed25519 keypairs for generating and validating `ContextToken`s. However, in Enterprise deployments, **Keys Never Leave KMS/HSM**.

ContextShield provides the `KmsBackend` which delegates all cryptographic signing capabilities to **Google Cloud KMS** (or AWS/Azure equivalents).

### Wire Interface
The signing wire format maintains consistency with the entire ecosystem: `kid.payload_b64.signature_b64`

```python
from contextshield.signing.kms import KmsBackend

# The application only holds the Resource string and `kid` (Key ID), 
# preventing raw private key material from ever entering the Python VM.
kms_signer = KmsBackend(
    key_resource="projects/acme/locations/global/keyRings/kr/cryptoKeys/k/cryptoKeyVersions/1",
    kid="prod-kms-v1"
)

signed_payload = kms_signer.sign(b"token_payload")
```

### Verification Optimization
To avoid imposing network latency on every gRPC call validation, the `KmsBackend.verify()` method fetches and caches the Public Key from the KMS provider, executing the cryptographic verification natively on the local instance using cryptography primitives.

## 3. Secret Management Posture

ContextShield provides enterprise adapters to ensure that no tokens or passwords are ever passed directly into environment variables. 
Instead, workloads run via **Workload Identity**, retrieving secrets directly from the **Secret Manager**. 

- Any unexpected fallback to long-lived static keys triggers standard ContextShield audit logs (alerting as a **Break-glass** event). 
- Network Perimeters (e.g., VPC Service Controls) are strictly assumed across interactions between the Brain PostgreSQL Database and the Host Application.
