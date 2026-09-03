"""PassByRef public seam: threshold mint, envelope parse/reject, tenant, replay."""

from __future__ import annotations

import uuid
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime, timedelta
from typing import TypedDict

import pytest
from contextunity.core.passbyref import (
    DEFAULT_PASSBYREF_THRESHOLD_BYTES,
    PassByRefError,
    ReferenceExpiredError,
    ReferenceHashMismatchError,
    ReferenceMissingError,
    ReferenceTenantMismatchError,
    ReferenceUnsupportedKindError,
    is_pass_by_ref,
    maybe_pass_by_ref,
    resolve_pass_by_ref,
    resolve_pass_by_ref_batch,
)
from contextunity.core.sdk.contextunit import ContextUnit
from contextunity.core.types import ContextUnitPayload, JsonDict

TENANT = "contextmed"
_OTHER_TENANT = "commerce-pim"
_UnitFactory = Callable[["FakeBlackboardClient"], Awaitable[ContextUnit]]


class _StoredRecord(TypedDict):
    tenant_id: str
    content: ContextUnitPayload


class FakeBlackboardClient:
    """In-memory ``BlackboardRefClient``; PassByRef only talks write/read."""

    def __init__(self) -> None:
        self.store: dict[str, _StoredRecord] = {}
        self.write_calls = 0
        self.read_calls = 0
        self.last_ttl_seconds: int | None = None

    async def write_blackboard(
        self,
        *,
        tenant_id: str,
        scope_path: str,
        content: ContextUnitPayload,
        metadata: JsonDict | None = None,
        ttl_seconds: int | None = None,
        created_by: str | None = None,
    ) -> ContextUnitPayload:
        del metadata, created_by
        self.write_calls += 1
        self.last_ttl_seconds = ttl_seconds
        record_id = str(uuid.uuid4())
        self.store[record_id] = {"tenant_id": tenant_id, "content": dict(content)}
        return {
            "id": record_id,
            "scope_path": scope_path,
            "created_at": datetime.now(UTC).isoformat(),
        }

    async def read_blackboard(self, *, ids: list[str], tenant_id: str) -> ContextUnitPayload:
        self.read_calls += 1
        records: list[ContextUnitPayload] = []
        for record_id in ids:
            record = self.store.get(record_id)
            if record is not None and record["tenant_id"] == tenant_id:
                records.append({"id": record_id, "content": record["content"]})
        return {"records": records}


def _large_payload(suffix: str = "") -> ContextUnitPayload:
    return {"data": f"{'x' * (DEFAULT_PASSBYREF_THRESHOLD_BYTES + 100)}{suffix}"}


def _ref_envelope(
    *,
    memory_ref: str | None = None,
    ref_kind: str = "blackboard",
    content_hash: str = "sha256:deadbeef",
    expires_at: str | None = None,
    origin_tenant_id: str = TENANT,
) -> ContextUnitPayload:
    return {
        "memory_ref": memory_ref or str(uuid.uuid4()),
        "ref_kind": ref_kind,
        "content_hash": content_hash,
        "expires_at": expires_at,
        "origin_tenant_id": origin_tenant_id,
    }


async def _mint_ref(client: FakeBlackboardClient, *, suffix: str = "") -> ContextUnit:
    return await maybe_pass_by_ref(
        ContextUnit(payload=_large_payload(suffix)),
        tenant_id=TENANT,
        scope_path=f"{TENANT}.step1",
        brain_client=client,
    )


async def _expired_envelope(client: FakeBlackboardClient) -> ContextUnit:
    del client
    return ContextUnit(payload=_ref_envelope(expires_at=(datetime.now(UTC) - timedelta(seconds=1)).isoformat()))


async def _missing_envelope(client: FakeBlackboardClient) -> ContextUnit:
    del client
    return ContextUnit(payload=_ref_envelope(expires_at=None))


async def _tenant_mismatch_ref(client: FakeBlackboardClient) -> ContextUnit:
    return await _mint_ref(client)


async def _hash_mismatch_ref(client: FakeBlackboardClient) -> ContextUnit:
    ref_unit = await _mint_ref(client)
    memory_ref = ref_unit.payload.get("memory_ref")
    assert isinstance(memory_ref, str)
    client.store[memory_ref]["content"] = {"data": "tampered"}
    return ref_unit


async def _unsupported_kind(client: FakeBlackboardClient) -> ContextUnit:
    del client
    return ContextUnit(payload={"memory_ref": str(uuid.uuid4()), "ref_kind": "s3"})


async def _malformed_expires(client: FakeBlackboardClient) -> ContextUnit:
    del client
    return ContextUnit(payload=_ref_envelope(expires_at="not-a-timestamp"))


async def _naive_expired(client: FakeBlackboardClient) -> ContextUnit:
    del client
    naive_past = (datetime.now(UTC) - timedelta(seconds=5)).replace(tzinfo=None).isoformat()
    return ContextUnit(payload=_ref_envelope(expires_at=naive_past))


@pytest.mark.asyncio
async def test_payload_below_threshold_remains_inline() -> None:
    client = FakeBlackboardClient()
    unit = ContextUnit(payload={"key": "small"})

    result = await maybe_pass_by_ref(unit, tenant_id=TENANT, scope_path=f"{TENANT}.step1", brain_client=client)

    assert result is unit
    assert not is_pass_by_ref(result.payload)
    assert client.write_calls == 0


@pytest.mark.parametrize("ttl_seconds", [None, 60])
@pytest.mark.asyncio
async def test_payload_above_threshold_becomes_ref(ttl_seconds: int | None) -> None:
    client = FakeBlackboardClient()
    unit = ContextUnit(payload=_large_payload())

    result = await maybe_pass_by_ref(
        unit,
        tenant_id=TENANT,
        scope_path=f"{TENANT}.step1",
        brain_client=client,
        ttl_seconds=ttl_seconds,
    )

    assert result is not unit
    assert result.trace_id == unit.trace_id
    assert result.parent_unit_id == unit.parent_unit_id
    assert is_pass_by_ref(result.payload)
    assert result.payload["ref_kind"] == "blackboard"
    assert result.payload["memory_ref"]
    assert "router:auto_passbyref" in result.provenance
    assert client.write_calls == 1
    assert client.last_ttl_seconds == ttl_seconds
    if ttl_seconds:
        assert result.payload["expires_at"] is not None
    else:
        assert result.payload.get("expires_at") is None


@pytest.mark.asyncio
async def test_resolve_valid_ref_restores_payload_and_provenance() -> None:
    client = FakeBlackboardClient()
    original = _large_payload()
    unit = ContextUnit(payload=original)
    ref_unit = await maybe_pass_by_ref(unit, tenant_id=TENANT, scope_path=f"{TENANT}.step1", brain_client=client)

    resolved = await resolve_pass_by_ref(ref_unit, tenant_id=TENANT, brain_client=client)

    assert resolved.payload == original
    assert resolved.trace_id == unit.trace_id
    assert "router:resolve_ref" in resolved.provenance

    envelope_dict: ContextUnitPayload = {**ref_unit.payload, "provenance": ["router:auto_passbyref"]}
    from_envelope = await resolve_pass_by_ref(ContextUnit(payload=envelope_dict), tenant_id=TENANT, brain_client=client)
    assert from_envelope.payload == original
    assert from_envelope.provenance == ["router:auto_passbyref", "router:resolve_ref"]

    batch_from_envelope = await resolve_pass_by_ref_batch(
        [ContextUnit(payload=envelope_dict)], tenant_id=TENANT, brain_client=client
    )
    assert batch_from_envelope[0].provenance == ["router:auto_passbyref", "router:resolve_ref"]


@pytest.mark.parametrize(
    ("factory", "error_type", "resolve_tenant", "read_calls", "also_batch", "match"),
    [
        pytest.param(
            _expired_envelope,
            ReferenceExpiredError,
            TENANT,
            0,
            False,
            None,
            id="expired-no-brain",
        ),
        pytest.param(
            _missing_envelope,
            ReferenceMissingError,
            TENANT,
            1,
            False,
            None,
            id="missing",
        ),
        pytest.param(
            _tenant_mismatch_ref,
            ReferenceTenantMismatchError,
            _OTHER_TENANT,
            0,
            False,
            None,
            id="tenant-mismatch-no-brain",
        ),
        pytest.param(
            _hash_mismatch_ref,
            ReferenceHashMismatchError,
            TENANT,
            1,
            False,
            None,
            id="hash-mismatch",
        ),
        pytest.param(
            _unsupported_kind,
            ReferenceUnsupportedKindError,
            TENANT,
            0,
            True,
            None,
            id="unsupported-kind",
        ),
        pytest.param(
            _malformed_expires,
            PassByRefError,
            TENANT,
            0,
            False,
            "malformed",
            id="malformed-expires-at",
        ),
        pytest.param(
            _naive_expired,
            ReferenceExpiredError,
            TENANT,
            0,
            False,
            None,
            id="naive-expires-at-utc",
        ),
    ],
)
@pytest.mark.asyncio
async def test_resolve_rejects_ref(
    factory: _UnitFactory,
    error_type: type[PassByRefError],
    resolve_tenant: str,
    read_calls: int,
    also_batch: bool,
    match: str | None,
) -> None:
    client = FakeBlackboardClient()
    unit = await factory(client)

    with pytest.raises(error_type, match=match) as exc:
        await resolve_pass_by_ref(unit, tenant_id=resolve_tenant, brain_client=client)

    assert client.read_calls == read_calls
    assert exc.value.event_type == error_type.event_type
    ref_kind = unit.payload.get("ref_kind")
    if isinstance(ref_kind, str):
        assert exc.value.details["ref_kind"] == ref_kind
    if also_batch:
        client.read_calls = 0
        with pytest.raises(error_type):
            await resolve_pass_by_ref_batch([unit], tenant_id=resolve_tenant, brain_client=client)
        assert client.read_calls == 0


@pytest.mark.asyncio
async def test_batch_resolve_uses_one_brain_read_call() -> None:
    client = FakeBlackboardClient()
    units = [ContextUnit(payload={"data": f"{'y' * DEFAULT_PASSBYREF_THRESHOLD_BYTES}{i}"}) for i in range(3)]
    ref_units = [
        await maybe_pass_by_ref(unit, tenant_id=TENANT, scope_path=f"{TENANT}.step{i}", brain_client=client)
        for i, unit in enumerate(units)
    ]
    assert client.write_calls == 3
    inline = ContextUnit(payload={"small": "inline"})

    resolved = await resolve_pass_by_ref_batch([*ref_units, inline], tenant_id=TENANT, brain_client=client)

    assert client.read_calls == 1
    for original, result in zip(units, resolved[:-1], strict=True):
        assert result.payload == original.payload
        assert "router:resolve_ref" in result.provenance
    assert resolved[-1] is inline


@pytest.mark.asyncio
async def test_batch_resolve_passes_through_non_ref_units_unchanged() -> None:
    client = FakeBlackboardClient()
    units = [ContextUnit(payload={"small": "inline"})]

    resolved = await resolve_pass_by_ref_batch(units, tenant_id=TENANT, brain_client=client)

    assert resolved == units
    assert client.read_calls == 0
