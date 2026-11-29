"""Factories for stable generic Cell-source test identities."""

from urllib.parse import quote

from contextunity.core.cell_source import CellSourceRef
from contextunity.core.types import JsonDict


def make_cell_source_ref(
    *, kind: str, source_key: str, payload: JsonDict | None = None
) -> CellSourceRef:
    """Build a generic source reference with a deterministic test URI."""
    encoded_kind = quote(kind, safe="-._~")
    encoded_key = quote(source_key, safe="-._~")
    return CellSourceRef(
        kind=kind,
        source_uri=f"urn:contextunity:brain-test:{encoded_kind}:{encoded_key}",
        source_key=source_key,
        payload={} if payload is None else payload,
    )
