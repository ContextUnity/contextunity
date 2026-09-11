"""Bounded Forge MCP consumers for parent-pinned Engram Views."""

from __future__ import annotations

import json
from pathlib import Path
from uuid import UUID

import mcp.types as mt
import pytest
from contextunity.core.engram_view import (
    EngramMarkdownResponse,
    EngramViewExpandResponse,
    EngramViewFocusResponse,
    EngramViewIndex,
    EngramViewLine,
    EngramViewRequest,
    EngramViewResponse,
    ExpandEngramViewRequest,
    FocusEngramViewRequest,
)
from contextunity.core.engrams import EngramEvidenceUuidRef, EngramRecord
from contextunity.core.exceptions import ConfigurationError, PlatformServiceError
from contextunity.core.permissions import Permissions
from contextunity.core.search_cells import SearchScope
from contextunity.core.tokens import ContextToken
from fastmcp import FastMCP
from fastmcp.exceptions import ResourceError
from fastmcp.resources.base import ResourceResult
from fastmcp.server.middleware import MiddlewareContext
from pydantic import BaseModel

from contextunity.forge.auth import mcp as mcp_auth
from contextunity.forge.auth.operator_bearer import resolve_operator_bearer_string
from contextunity.forge.lab.mcp.tools import engrams
from contextunity.forge.mcp.capacity import (
    CapacitySettings,
    ForgeMcpCapacityError,
    ForgeMcpCapacityMiddleware,
    McpCapacityAdmission,
)
from contextunity.forge.mcp.errors import ContextUnityMcpErrorMiddleware

_ENGRAM_ID = UUID("11111111-1111-1111-1111-111111111111")
_REQUEST = EngramViewRequest(
    engram_id=_ENGRAM_ID,
    scope=SearchScope(mode="tenant"),
    expected_revision=1,
    expected_source_hash="a" * 64,
    expected_content_hash="b" * 64,
)


class _Brain:
    def __init__(
        self,
        *,
        view: EngramViewIndex | None,
        record: EngramRecord | None = None,
        focus: EngramViewFocusResponse | None = None,
        expand: EngramViewExpandResponse | None = None,
    ) -> None:
        self.view = view
        self.record = record
        self.focus = focus
        self.expand = expand
        self.closed = 0
        self.view_request: EngramViewRequest | None = None
        self.record_request: tuple[str, SearchScope] | None = None

    async def close(self) -> None:
        self.closed += 1

    async def get_engram_view(self, request: EngramViewRequest) -> EngramViewIndex | None:
        self.view_request = request
        return self.view

    async def get_engram(self, *, engram_id: str, scope: SearchScope) -> EngramRecord | None:
        self.record_request = (engram_id, scope)
        return self.record

    async def focus_engram_view(self, request: FocusEngramViewRequest) -> EngramViewFocusResponse:
        self.view_request = request
        assert self.focus is not None
        return self.focus

    async def expand_engram_view(
        self, request: ExpandEngramViewRequest
    ) -> EngramViewExpandResponse:
        self.view_request = request
        assert self.expand is not None
        return self.expand


def _open_brain(brain: _Brain):
    def factory(*, label: str) -> _Brain:
        assert label == "engram-views"
        return brain

    return factory


def _skip_response_budget(_response: BaseModel) -> None:
    pass


def _view_response(*, view: EngramViewIndex) -> EngramViewResponse:
    return EngramViewResponse.model_construct(view=view)


def _markdown_response(*, record: EngramRecord) -> EngramMarkdownResponse:
    return EngramMarkdownResponse.model_construct(record=record)


def _resource_context(uri: str) -> MiddlewareContext[mt.ReadResourceRequestParams]:
    return MiddlewareContext(message=mt.ReadResourceRequestParams(uri=uri))


def _brain_token(_bearer: str | None) -> ContextToken:
    return ContextToken(token_id="t", permissions=(Permissions.BRAIN_READ,))


@pytest.mark.asyncio
async def test_view_resource_and_tool_return_the_sdk_view_without_local_projection_reads(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    view = EngramViewIndex.model_construct()
    brain = _Brain(view=view)
    monkeypatch.setattr(engrams, "brain_client_from_operator_bearer", _open_brain(brain))
    monkeypatch.setattr(engrams, "_bounded", _skip_response_budget)
    monkeypatch.setattr(engrams, "EngramViewResponse", _view_response)

    result = await engrams.get_engram_view(_REQUEST)
    resource = await engrams.read_engram_view_resource(
        _ENGRAM_ID,
        1,
        "a" * 64,
        "b" * 64,
    )

    assert isinstance(result, EngramViewResponse)
    assert result.view is view
    assert isinstance(resource, EngramViewResponse)
    assert resource.view is view
    assert brain.view_request == _REQUEST
    assert brain.record_request is None
    assert brain.closed == 2


@pytest.mark.asyncio
async def test_focus_and_expand_forward_only_the_typed_bounded_sdk_requests(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    reference = EngramEvidenceUuidRef(kind="brain_cell", id=_ENGRAM_ID)
    focus = EngramViewFocusResponse.model_construct(
        kind="focus", line=EngramViewLine(line_id="summary-1", text="summary")
    )
    expand = EngramViewExpandResponse.model_construct(kind="expand", reference=reference)
    brain = _Brain(view=None, focus=focus, expand=expand)
    monkeypatch.setattr(engrams, "brain_client_from_operator_bearer", _open_brain(brain))

    focus_request = FocusEngramViewRequest(**_REQUEST.model_dump(), line_id="summary-1")
    focused = await engrams.focus_engram_view(focus_request)
    assert brain.view_request == focus_request
    expand_request = ExpandEngramViewRequest(**_REQUEST.model_dump(), reference=reference)
    expanded = await engrams.expand_engram_view(expand_request)

    assert focused is focus
    assert expanded is expand
    assert brain.view_request == expand_request
    assert brain.closed == 2


@pytest.mark.asyncio
async def test_unavailable_view_uses_only_the_sdk_authorized_markdown_fallback(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    record = EngramRecord.model_construct(markdown="authorized canonical Markdown")
    brain = _Brain(view=None, record=record)
    monkeypatch.setattr(engrams, "brain_client_from_operator_bearer", _open_brain(brain))
    monkeypatch.setattr(engrams, "_bounded", _skip_response_budget)
    monkeypatch.setattr(engrams, "EngramMarkdownResponse", _markdown_response)

    result = await engrams.get_engram_view(_REQUEST)

    assert isinstance(result, EngramMarkdownResponse)
    assert result.record is record
    assert brain.record_request == (str(_ENGRAM_ID), _REQUEST.scope)
    assert brain.closed == 1


@pytest.mark.asyncio
async def test_brain_rejected_lifecycle_uses_sdk_markdown_fallback_without_view_leak(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Forge sees Brain lifecycle rejection only as an unavailable SDK View."""
    record = EngramRecord.model_construct(markdown="authorized canonical Markdown")
    brain = _Brain(view=None, record=record)
    monkeypatch.setattr(engrams, "brain_client_from_operator_bearer", _open_brain(brain))
    monkeypatch.setattr(engrams, "_bounded", _skip_response_budget)
    monkeypatch.setattr(engrams, "EngramMarkdownResponse", _markdown_response)

    result = await engrams.get_engram_view(_REQUEST)

    assert isinstance(result, EngramMarkdownResponse)
    assert result.record is record
    assert brain.view_request == _REQUEST
    assert brain.record_request == (str(_ENGRAM_ID), _REQUEST.scope)


@pytest.mark.asyncio
async def test_denied_or_foreign_subject_never_returns_canonical_markdown(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def denied(*, label: str) -> _Brain:
        assert label == "engram-views"
        raise ConfigurationError("denied")

    monkeypatch.setattr(engrams, "brain_client_from_operator_bearer", denied)
    with pytest.raises(ConfigurationError):
        await engrams.get_engram_view(_REQUEST)

    rpc_failure = _Brain(
        view=None,
        record=EngramRecord.model_construct(markdown="must not become a fallback"),
    )

    async def fail_view(_request: EngramViewRequest) -> EngramViewIndex | None:
        raise PlatformServiceError("Brain RPC denied")

    monkeypatch.setattr(rpc_failure, "get_engram_view", fail_view)
    monkeypatch.setattr(engrams, "brain_client_from_operator_bearer", _open_brain(rpc_failure))
    with pytest.raises(PlatformServiceError):
        await engrams.get_engram_view(_REQUEST)
    assert rpc_failure.record_request is None

    foreign = _Brain(view=None)
    monkeypatch.setattr(engrams, "brain_client_from_operator_bearer", _open_brain(foreign))
    with pytest.raises(engrams.ForgeEngramViewUnavailableError) as raised:
        await engrams.get_engram_view(_REQUEST)

    assert "Markdown" not in raised.value.message
    assert foreign.record_request == (str(_ENGRAM_ID), _REQUEST.scope)


@pytest.mark.asyncio
async def test_registration_exposes_one_resource_template_and_three_read_only_tools() -> None:
    mcp = FastMCP("test")
    engrams.register(mcp)

    assert {tool.name for tool in await mcp.list_tools()} == {
        "get_engram_view",
        "focus_engram_view",
        "expand_engram_view",
    }
    assert [template.uri_template for template in await mcp.list_resource_templates()] == [
        "engram://view/{engram_id}/{expected_revision}/{expected_source_hash}/{expected_content_hash}"
    ]


@pytest.mark.asyncio
async def test_resource_capacity_is_standard_and_releases_after_exceptions(tmp_path: Path) -> None:
    admission = McpCapacityAdmission(CapacitySettings(tmp_path / "runtime", 1, 1, 1))
    held = admission.acquire("get_doc_job_status")
    middleware = ForgeMcpCapacityMiddleware(admission)
    context = _resource_context("engram://view/valid")
    invoked = False

    async def succeed(context: MiddlewareContext[mt.ReadResourceRequestParams]) -> ResourceResult:
        _ = context
        nonlocal invoked
        invoked = True
        return ResourceResult("ok")

    with pytest.raises(ForgeMcpCapacityError):
        await middleware.on_read_resource(context, succeed)
    assert not invoked
    errors = ContextUnityMcpErrorMiddleware()

    async def capacity_call(
        context: MiddlewareContext[mt.ReadResourceRequestParams],
    ) -> ResourceResult:
        return await middleware.on_read_resource(context, succeed)

    with pytest.raises(ResourceError) as captured:
        await errors.on_read_resource(context, capacity_call)
    assert json.loads(str(captured.value))["error_code"] == "FORGE_MCP_CAPACITY"
    held.release()

    async def fail(context: MiddlewareContext[mt.ReadResourceRequestParams]) -> ResourceResult:
        _ = context
        raise RuntimeError("resource failed")

    with pytest.raises(RuntimeError, match="resource failed"):
        await middleware.on_read_resource(context, fail)
    lease = admission.acquire("get_doc_job_status")
    lease.release()


@pytest.mark.asyncio
async def test_malformed_resource_pins_are_rejected_before_opening_the_sdk(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    mcp = FastMCP("test")
    engrams.register(mcp)

    def should_not_open(*, label: str) -> _Brain:
        raise AssertionError(f"SDK opened for {label}")

    monkeypatch.setattr(engrams, "brain_client_from_operator_bearer", should_not_open)
    uri = f"engram://view/{_ENGRAM_ID}/0/{'a' * 64}/{'b' * 64}"

    with pytest.raises(ResourceError, match="expected_revision"):
        await mcp.read_resource(uri)


@pytest.mark.asyncio
async def test_verified_resource_bearer_is_forwarded_to_the_sdk(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    bearer = "verified-resource-bearer"
    view = EngramViewIndex.model_construct()
    brain = _Brain(view=view)
    monkeypatch.setattr(mcp_auth, "_http_bearer", lambda: bearer)
    monkeypatch.setattr(mcp_auth, "verify_mcp_bearer", _brain_token)
    monkeypatch.setattr(engrams, "brain_client_from_operator_bearer", _open_brain(brain))
    monkeypatch.setattr(engrams, "_bounded", _skip_response_budget)
    monkeypatch.setattr(engrams, "EngramViewResponse", _view_response)
    middleware = mcp_auth.ForgeMcpAuthMiddleware()

    async def read(context: MiddlewareContext[mt.ReadResourceRequestParams]) -> ResourceResult:
        _ = context
        assert resolve_operator_bearer_string() == bearer
        await engrams.read_engram_view_resource(_ENGRAM_ID, 1, "a" * 64, "b" * 64)
        return ResourceResult("ok")

    result = await middleware.on_read_resource(
        _resource_context(f"engram://view/{_ENGRAM_ID}/1/{'a' * 64}/{'b' * 64}"),
        read,
    )

    assert result.contents[0].content == "ok"
    assert brain.closed == 1


@pytest.mark.asyncio
async def test_resource_response_larger_than_96_kib_fails_closed(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    record = EngramRecord.model_construct(markdown="canonical Markdown must not escape")
    brain = _Brain(view=None, record=record)

    class LargeResponse(BaseModel):
        content: str

    def oversized_markdown_response(*, record: EngramRecord) -> LargeResponse:
        assert record is brain.record
        return LargeResponse(content="x" * (96 * 1024 + 1))

    monkeypatch.setattr(engrams, "brain_client_from_operator_bearer", _open_brain(brain))
    monkeypatch.setattr(engrams, "EngramMarkdownResponse", oversized_markdown_response)

    with pytest.raises(engrams.ForgeEngramViewResponseTooLargeError) as raised:
        await engrams.read_engram_view_resource(_ENGRAM_ID, 1, "a" * 64, "b" * 64)

    assert "Markdown" not in raised.value.message
