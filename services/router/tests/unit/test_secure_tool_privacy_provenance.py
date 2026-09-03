"""Public SecureTool provenance regressions for privacy-classified tools."""

from __future__ import annotations

import asyncio
import time
from collections.abc import Awaitable, Generator, Iterable
from contextlib import contextmanager
from dataclasses import dataclass, field
from typing import Protocol

import pytest
from contextunity.core import ContextToken
from contextunity.core.exceptions import SecurityError
from contextunity.core.tokens import TokenBuilder
from langchain_core.tools import BaseTool
from langchain_core.tools.base import ArgsSchema
from pydantic import BaseModel, ConfigDict, ValidationError
from pytest import MonkeyPatch

from contextunity.router.core.context import (
    get_accumulated_provenance,
    get_current_access_token,
    init_provenance_accumulator,
    reset_current_access_token,
    reset_provenance_accumulator,
    set_current_access_token,
)
from contextunity.router.modules.tools.secure import SecureTool


class ProbeInput(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    query: str


def test_probe_input_rejects_extra_fields_and_mutation() -> None:
    payload = ProbeInput(query="strict")

    with pytest.raises(ValidationError):
        ProbeInput.model_validate({"query": "strict", "unexpected": "value"})
    with pytest.raises(ValidationError):
        payload.query = "mutated"


@dataclass
class InvocationRecord:
    calls: list[str] = field(default_factory=list)
    allowed_tenant_scopes: list[tuple[str, ...]] = field(default_factory=list)


class WrappedProbeTool(BaseTool):
    name: str = "privacy_provenance_probe"
    description: str = "Records only public wrapped-tool invocations."
    args_schema: ArgsSchema | None = ProbeInput
    record: InvocationRecord
    failure: str = ""

    def _run(self, query: str) -> str:
        self.record.calls.append(query)
        token = get_current_access_token()
        self.record.allowed_tenant_scopes.append(token.allowed_tenants if token is not None else ())
        if self.failure == "exception":
            raise RuntimeError("wrapped sync failure")
        return query

    async def _arun(self, query: str) -> str:
        self.record.calls.append(query)
        if self.failure == "cancel":
            raise asyncio.CancelledError("wrapped async cancellation")
        return query


class PublicTool(Protocol):
    def invoke(self, input: dict[str, str]) -> str: ...

    def ainvoke(self, input: dict[str, str]) -> Awaitable[str]: ...


def _token(*permissions: str, allowed_tenants: tuple[str, ...] = ("tenant-a",)) -> ContextToken:
    return ContextToken(
        token_id="privacy-provenance-token",
        user_id="privacy-provenance-user",
        permissions=permissions,
        allowed_tenants=allowed_tenants,
        exp_unix=time.time() + 300,
    )


@contextmanager
def _access(token: ContextToken) -> Generator[None]:
    token_ref = set_current_access_token(token)
    try:
        yield
    finally:
        reset_current_access_token(token_ref)


def _wrapped(
    record: InvocationRecord,
    *,
    permission: str = "privacy:inspect",
    tags: list[str] | None = None,
    failure: str = "",
    allowed_tenants: tuple[str, ...] = (),
) -> PublicTool:
    return SecureTool.wrap(
        WrappedProbeTool(record=record, failure=failure, tags=tags),
        permission=permission,
        allowed_tenants=allowed_tenants,
    )


def test_public_invoke_records_exactly_one_privacy_provenance_entry() -> None:
    record = InvocationRecord()
    provenance_ref = init_provenance_accumulator()
    try:
        with _access(_token("privacy:inspect", "privacy:inspect:read")):
            assert _wrapped(record).invoke({"query": "sync"}) == "sync"

        assert get_accumulated_provenance() == ["privacy_tool:privacy_provenance_probe:read"]
        assert record.calls == ["sync"]
    finally:
        reset_provenance_accumulator(provenance_ref)


@pytest.mark.asyncio
async def test_public_ainvoke_records_exactly_one_privacy_provenance_entry() -> None:
    record = InvocationRecord()
    provenance_ref = init_provenance_accumulator()
    try:
        with _access(_token("privacy:inspect", "privacy:inspect:read")):
            assert await _wrapped(record).ainvoke({"query": "async"}) == "async"

        assert get_accumulated_provenance() == ["privacy_tool:privacy_provenance_probe:read"]
        assert record.calls == ["async"]
    finally:
        reset_provenance_accumulator(provenance_ref)


@pytest.mark.parametrize(
    ("permission", "tags", "expected"),
    [
        ("shield:scan", None, "shield_tool:privacy_provenance_probe:read"),
        ("privacy:inspect", ["federated"], "federated_tool:privacy_provenance_probe:read"),
    ],
    ids=("shield", "federated"),
)
def test_public_invoke_distinguishes_non_privacy_provenance_prefixes(
    permission: str, tags: list[str] | None, expected: str
) -> None:
    record = InvocationRecord()
    provenance_ref = init_provenance_accumulator()
    try:
        with _access(_token(permission, f"{permission}:read")):
            assert (
                _wrapped(record, permission=permission, tags=tags).invoke({"query": "classified"})
                == "classified"
            )

        assert get_accumulated_provenance() == [expected]
        assert record.calls == ["classified"]
    finally:
        reset_provenance_accumulator(provenance_ref)


def test_public_invoke_missing_privacy_token_preserves_empty_provenance_and_context() -> None:
    record = InvocationRecord()
    provenance_ref = init_provenance_accumulator()
    try:
        with pytest.raises(SecurityError):
            _wrapped(record).invoke({"query": "blocked"})

        assert get_accumulated_provenance() == []
        assert get_current_access_token() is None
        assert record.calls == []
    finally:
        reset_provenance_accumulator(provenance_ref)


def test_public_invoke_denied_privacy_token_preserves_empty_provenance_and_context() -> None:
    record = InvocationRecord()
    parent = _token("privacy:other", "privacy:other:read")
    provenance_ref = init_provenance_accumulator()
    try:
        with _access(parent):
            with pytest.raises(SecurityError):
                _wrapped(record).invoke({"query": "blocked"})
            assert get_current_access_token() is parent

        assert get_accumulated_provenance() == []
        assert record.calls == []
    finally:
        reset_provenance_accumulator(provenance_ref)


def test_public_invoke_privacy_attenuation_records_one_classified_entry_safely() -> None:
    record = InvocationRecord()
    parent = _token(
        "privacy:inspect",
        "privacy:inspect:read",
        allowed_tenants=("tenant-a", "tenant-b"),
    )
    provenance_ref = init_provenance_accumulator()
    try:
        with _access(parent):
            assert (
                _wrapped(record, allowed_tenants=("tenant-a",)).invoke({"query": "narrowed"})
                == "narrowed"
            )
            assert get_current_access_token() is parent

        attenuation_entry, classified_entry = get_accumulated_provenance()
        assert isinstance(attenuation_entry, str)
        assert isinstance(classified_entry, str)
        assert attenuation_entry == (
            "attenuation:privacy_provenance_probe:parent_tenant_count=2:child_tenant_count=1"
        )
        assert parent.token_id not in attenuation_entry
        assert "tenant-a" not in attenuation_entry
        assert "tenant-b" not in attenuation_entry
        assert parent.user_id is not None
        assert parent.user_id not in attenuation_entry
        assert "privacy:inspect" not in attenuation_entry
        assert classified_entry == "privacy_tool:privacy_provenance_probe:read"
        assert get_accumulated_provenance().count(classified_entry) == 1
        assert record.calls == ["narrowed"]
        assert record.allowed_tenant_scopes == [("tenant-a",)]
    finally:
        reset_provenance_accumulator(provenance_ref)


def _raise_attenuation_failure(
    _builder: TokenBuilder,
    _token: ContextToken,
    *,
    permissions: Iterable[str] | None = None,
    allowed_tenants: Iterable[str] | None = None,
    ttl_s: float | None = None,
    agent_id: str | None = None,
) -> ContextToken:
    raise ValueError("forced attenuation failure")


def test_public_invoke_privacy_attenuation_failure_preserves_context_and_does_not_execute(
    monkeypatch: MonkeyPatch,
) -> None:
    record = InvocationRecord()
    parent = _token("privacy:inspect", "privacy:inspect:read")
    monkeypatch.setattr(TokenBuilder, "attenuate", _raise_attenuation_failure)
    provenance_ref = init_provenance_accumulator()
    try:
        with _access(parent):
            with pytest.raises(SecurityError, match="Token attenuation failed"):
                _wrapped(record).invoke({"query": "blocked"})
            assert get_current_access_token() is parent

        assert get_accumulated_provenance() == []
        assert record.calls == []
    finally:
        reset_provenance_accumulator(provenance_ref)


def test_public_invoke_restores_parent_token_after_wrapped_exception() -> None:
    record = InvocationRecord()
    parent = _token("privacy:inspect", "privacy:inspect:read")
    provenance_ref = init_provenance_accumulator()
    try:
        with _access(parent):
            with pytest.raises(RuntimeError, match="wrapped sync failure"):
                _wrapped(record, failure="exception").invoke({"query": "raise"})
            assert get_current_access_token() is parent

        assert get_accumulated_provenance() == ["privacy_tool:privacy_provenance_probe:read"]
        assert record.calls == ["raise"]
    finally:
        reset_provenance_accumulator(provenance_ref)


@pytest.mark.asyncio
async def test_public_ainvoke_restores_parent_token_after_wrapped_cancellation() -> None:
    record = InvocationRecord()
    parent = _token("privacy:inspect", "privacy:inspect:read")
    provenance_ref = init_provenance_accumulator()
    try:
        with _access(parent):
            with pytest.raises(asyncio.CancelledError, match="wrapped async cancellation"):
                await _wrapped(record, failure="cancel").ainvoke({"query": "cancel"})
            assert get_current_access_token() is parent

        assert get_accumulated_provenance() == ["privacy_tool:privacy_provenance_probe:read"]
        assert record.calls == ["cancel"]
    finally:
        reset_provenance_accumulator(provenance_ref)


pytestmark = pytest.mark.ordinary
