# CU-461 byte-lock verification receipt

- **Recorded UTC:** `2026-07-23T17:05:00Z`
- **Production manifest:** `cu461.production-byte-lock.20260723T162500Z.md`
- **Production manifest SHA-256:** `sha256:b6db4b2a51e8d0af10a4028aa1ed98eac93906102eca1e216a63544ed81cecc5`
- **Primary command artifact:** `/tmp/cu461_verify_byte_lock.py`
- **Primary result:** `BYTE LOCK VALID: 40 files`
- **Production scope coverage:** all 40 production/proto/test/config/doc rows in the manifest.
- **Pi review lineage:** `83b57c2d-75ed-4dee-9f50-e20818ab6f53`

The isolated reviewer command broker does not expose a SHA-256 operation, so no reviewer checksum execution is claimed. Evidence is intentionally split:

1. The primary read-only checksum gate reproduces every production-manifest row immediately before review.
2. The in-repository bundle `MANIFEST.txt` binds the current copied task, Phase 5 authority, production manifest, and this receipt. It is regenerated after each documentary fix and contains no self-hash.
3. Pi review-agents supplies reviewers with its repository snapshot plus an exact current changed-file manifest for each re-check. Those coordinator-owned digests bind the actual bytes reviewed and supersede any prior-round scope digest.

The independent reviewer obligation is to verify manifest coverage/status and use the coordinator-supplied current snapshot identity. It must not require or claim a checksum command forbidden by its own sandbox.
