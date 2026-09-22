# ADR-0015: Encrypt Payloads at the External Object-Offload Boundary

## Status
Accepted

## Context
ContextUnity keeps hot cognitive memory and service-owned state behind their
own authenticated storage contracts. Large payloads, cold Parquet exports,
backups, sandbox outputs, datasets, adapters, and future CAS blobs may leave
that trusted storage boundary for S3/R2 or another external S3-compatible
object store.

Row-level security, service authorization, TLS, and provider-side encryption
do not protect payload bytes after a bucket credential, object-store operator,
backup copy, or storage account is compromised. Application-level encryption
is therefore required before a protected payload crosses the external object
offload boundary.

Field-level encryption of Flat Memory or a special encrypted Engram View path
does not follow this threat boundary: encrypting a derived view while its
canonical Brain sources remain readable adds complexity without materially
reducing exposure.

## Decision
Protected payload bytes are application-level encrypted before they are
written to external S3/R2/S3-compatible object storage. S3 stores ciphertext,
never plaintext.

Encryption is selected by the storage trust boundary, not by the Brain record
kind:

* Blackboard PassByRef and ordinary Brain records inside the trusted Brain
  storage boundary are not encrypted by this decision.
* A BrainEngram, Engram View, cold export, backup, sandbox result, dataset, or
  other payload is encrypted when its bytes are offloaded to an external
  object backend.
* A local filesystem backend may store plaintext only under an explicit local
  posture. A MinIO/S3-compatible prod-like test must exercise the encrypted
  path and may not silently downgrade to plaintext.

The external reference contract is a closed discriminated union. An encrypted
object reference carries an opaque object URI, ciphertext integrity, bounded
payload metadata, protection algorithm, key epoch or wrapped-data-key
reference, and tenant/project/purpose/schema bindings used as authenticated
context. It does not expose plaintext or long-lived key material. A trusted
local reference is a separate variant rather than an encrypted reference with
optional fields missing.

The payload and the reference manifest have different protection:

* payload bytes are encrypted;
* the reference/manifest is signed and contains only opaque location and
  protection metadata;
* hashes, object names, logs, audit records, UDB occurrences, and errors must
  not reveal payload content or cross-tenant equality information.

### Ownership

* The domain owner (Brain for cold memory and backup policy) classifies the
  payload, authorizes offload, and owns the durable logical object pointer.
* ContextWorker performs bounded streaming, multipart object I/O, retries, and
  readback. It does not choose policy, persist long-lived keys, or mutate a
  domain owner's records directly.
* ContextShield owns cryptographic authorization, long-lived key material,
  key epochs, encryption/decryption policy, and signed crypto receipts. A
  bounded implementation may use a Shield streaming session or an ephemeral
  per-object data key; long-lived KEKs and tenant/project master keys never
  leave Shield.
* The object store is an untrusted ciphertext store and has no policy or
  pointer authority.

### Write and read contracts

The write path is:

1. domain owner creates a typed offload plan with verified identity, purpose,
   classification, size/schema bounds, and source integrity;
2. Worker streams the payload through the Shield-authorized encryption path;
3. Worker writes ciphertext to an allowlisted external object destination and
   verifies ciphertext integrity/readback;
4. Shield issues a signed protection receipt;
5. the domain owner validates the receipt and atomically registers the logical
   encrypted object reference.

The read path authorizes the logical reference, downloads ciphertext, selects
the recorded key epoch, decrypts through the Shield-authorized path, verifies
plaintext integrity, and returns only a bounded ephemeral stream/reference.
Any missing receipt, wrong tenant/project/purpose/AAD, unknown epoch, hash
mismatch, unavailable Shield, or plaintext fallback fails closed.

### AtomicShadowSwap

AtomicShadowSwap is the rotation protocol for encrypted external objects. It
streams an old object into new ciphertext at a shadow URI, verifies readback
and a Shield receipt, lets the domain owner compare-and-swap its logical
pointer, keeps the old object for a bounded grace window, and only then cleans
up the old object and retires the old epoch when no live references remain.

Here, compare-and-swap is the version-checked pointer operation; it is not
Content-Addressable Storage. The pointer owner is whichever domain persists the
logical reference being changed. For a direct object reference that is the
producer/domain registry. For a Phase 10 CAS-backed object with unchanged
plaintext during key or ciphertext rotation, the CAS binding registry owns the
versioned `backing_ref` and may keep the opaque `cas_ref` stable. If plaintext
content changes, the CAS layer creates a new content binding and the consuming
domain separately compare-and-swaps its own logical pointer to the new
`cas_ref`.

Shield owns crypto/key-transition authorization; the domain owner owns its
pointer commit; Worker owns execution only. Worker may not update Brain or
Shield authority tables directly.

### Phase handoff

* Phase 5 supplies canonical memory identities, revisions and provenance, not
  a cold-export producer or snapshot runtime. Snapshot/backup and migration
  consumers belong to Phase 9/10.
* Phase 6 extends the CU-451 Brain-owned `ExecutionTraceArtifact/v1` protection
  and archive path as its first concrete external-object consumer. It preserves
  artifact identity, lifecycle and authorized Brain/Forge reads while adding
  durable Effect Authorization, signed protection receipts and rotation under
  the Brain -> Worker -> Shield -> S3 -> Brain ownership boundary.
* Phase 7 reuses the contract for sandbox and heavy-job outputs.
* Phase 9 reuses it for restorable backups.
* Phase 10 reuses it for Content-Addressable Storage, Borg, ContextSeed,
  datasets, and adapters without inventing another encryption envelope.
  Content-Addressable Storage is an optional artifact-addressing wrapper over
  these refs; it does not perform or replace AtomicShadowSwap's pointer
  compare-and-swap.

## Alternatives considered

* Encrypt all Flat Memory fields. Rejected: it changes search, graph, indexing,
  migration, and availability semantics without matching the external-storage
  threat boundary.
* Encrypt Engram View as the first arbitrary ShieldCipher caller. Rejected: a
  derived encrypted view does not protect its canonical plaintext sources.
* Depend only on S3 server-side encryption. Rejected: storage credentials and
  provider/KMS access commonly share a failure domain, and local S3-compatible
  backends do not provide one portable enforcement contract.
* Send large plaintext blobs through unary ContextUnit RPCs. Rejected: this
  violates ADR-0005 and creates transport, memory, and availability hazards.

## Consequences

* Phase 6 consumes the existing protected-artifact producer; it does not require
  a Phase 5 cold-export implementation or bring Phase 9/10 snapshot work forward.
* `Encrypt`/`Decrypt` are no longer arbitrary string utilities. Their product
  contract is bounded external-object protection with typed inputs, receipts,
  denial cases, and a real caller.
* Object-ref resolution must distinguish trusted-local and encrypted-external
  variants and fail closed on unsupported or incomplete protection metadata.
* Key rotation and cryptographic erasure require a complete reference-provider
  inventory; an epoch cannot be erased while any live object still needs it.
* Signing object metadata does not replace encrypting payload bytes, and
  encrypting payload bytes does not replace authorization, redaction, or
  integrity verification.

## Non-goals

* Blanket application-level encryption of Postgres/Flat Memory fields.
* Encrypting object URIs or ordinary metadata as a substitute for opaque paths
  and authorization.
* Giving Worker durable key or domain-record authority.
* Defining CAS addressing, Borg deduplication, backup policy, or tenant BYOK in
  this ADR; those capabilities consume this boundary when their phases arrive.
