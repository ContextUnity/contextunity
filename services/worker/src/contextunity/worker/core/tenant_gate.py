"""Shared tenant allowlist policy for Worker-owned background jobs."""

from __future__ import annotations


def ordered_worker_tenants(raw: str) -> list[str]:
    """Preserve config order while dropping blank and duplicate tenant IDs."""
    ordered: list[str] = []
    seen: set[str] = set()
    for part in raw.split(","):
        tenant = part.strip()
        if tenant and tenant not in seen:
            seen.add(tenant)
            ordered.append(tenant)
    return ordered


def worker_tenants(raw: str) -> set[str]:
    """Return the explicit Worker tenant allowlist."""
    return set(ordered_worker_tenants(raw))


def is_reserved_worker_tenant(tenant_id: str, *, allow_documentation: bool) -> bool:
    """Return whether a job must reject a reserved tenant.

    Documentation enrichment is the sole Worker path allowed to consume ``_doc``;
    synthesis and every other underscore-prefixed tenant remain fail-closed.
    """
    return tenant_id.startswith("_") and not (allow_documentation and tenant_id == "_doc")


__all__ = [
    "is_reserved_worker_tenant",
    "ordered_worker_tenants",
    "worker_tenants",
]
