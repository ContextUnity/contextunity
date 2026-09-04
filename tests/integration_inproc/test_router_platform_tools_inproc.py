"""Public platform-node regressions for Router file-download privacy."""

from __future__ import annotations

import json
from typing import ClassVar

import pytest
from contextunity.core import ContextToken, TokenBuilder
from contextunity.core.exceptions import PlatformServiceError
from contextunity.core.narrowing import as_json_dict
from contextunity.core.sdk.payload import get_str
from contextunity.core.tokens import ProjectBound
from contextunity.core.types import JsonDict
from contextunity.router.cortex.compiler.node_executors.platform import make_platform_node
from contextunity.router.cortex.types import GraphState, require_graph_state
from langchain_core.messages import HumanMessage

pytestmark = pytest.mark.inproc

_PROJECT_ID = "test-project"
_TENANT_ID = "test-tenant"
_API_KEY = "needed-api-key"


class _HttpResponse:
    """External HTTP response fake behind the public platform-node seam."""

    status = 200

    def read(self, amount: int) -> bytes:
        _ = amount
        return b"downloaded public content"

    def getheader(self, name: str, default: str | None = None) -> str | None:
        if name == "Content-Type":
            return "text/plain"
        return default


class _RecordingHttpConnection:
    """Protocol-sized HTTP boundary fake recording construction and requests."""

    constructions: ClassVar[list[tuple[str, int | None, float | None]]] = []
    requests: ClassVar[list[tuple[str, str, dict[str, str]]]] = []

    def __init__(self, host: str, port: int | None = None, timeout: float | None = None) -> None:
        self.constructions.append((host, port, timeout))

    def request(
        self,
        method: str,
        url: str,
        body: object = None,
        headers: dict[str, str] | None = None,
    ) -> None:
        _ = body
        self.requests.append((method, url, dict(headers or {})))

    def getresponse(self) -> _HttpResponse:
        return _HttpResponse()

    def close(self) -> None:
        return None


def _router_execute_token(token_builder: TokenBuilder) -> ContextToken:
    """Mint the minimum platform-node capability for the registered tool."""
    return token_builder.mint_root(
        user_ctx={},
        permissions=("router:execute",),
        project_binding=ProjectBound(_PROJECT_ID),
        allowed_tenants=(_TENANT_ID,),
        user_id="inproc-platform-tool",
        ttl_s=3600.0,
    )


def _download_state(token: ContextToken, url: str, *, api_key: str = "") -> GraphState:
    """Build the typed graph state passed to the public platform node."""
    return require_graph_state(
        {
            "tenant_id": _TENANT_ID,
            "messages": [HumanMessage(content="download the supplied file")],
            "metadata": {
                "project_id": _PROJECT_ID,
                "project_config": {"project_id": _PROJECT_ID},
            },
            "dynamic": {},
            "download_url": url,
            "download_api_key": api_key,
            "__token__": token,
        }
    )


def _file_download_node(tool_config: JsonDict):
    """Compile the registered binding through its production gateway."""
    return make_platform_node(
        {
            "name": "public_file_download",
            "type": "tool",
            "tool_binding": "router_file_download",
            "config": {"output_mode": "direct", "tool_config": tool_config},
        },
        {},
    )


@pytest.mark.asyncio
async def test_registered_file_download_rejects_metadata_endpoint_before_http_effect(
    token_builder: TokenBuilder,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The public gateway rejects link-local metadata URLs before HTTP construction."""
    import contextunity.router.cortex.compiler.platform_tools.ingest as ingest_module

    _RecordingHttpConnection.constructions.clear()
    _RecordingHttpConnection.requests.clear()
    monkeypatch.setattr(ingest_module.http.client, "HTTPConnection", _RecordingHttpConnection)
    executor = _file_download_node({})

    with pytest.raises(PlatformServiceError, match="unsafe URL rejected"):
        await executor(_download_state(_router_execute_token(token_builder), "http://169.254.169.254/latest"), {})

    assert _RecordingHttpConnection.constructions == []
    assert _RecordingHttpConnection.requests == []


@pytest.mark.asyncio
async def test_registered_file_download_redacts_api_key_from_public_result_metadata(
    token_builder: TokenBuilder,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The public gateway sends the key upstream but never returns it in metadata."""
    import contextunity.router.cortex.compiler.platform_tools.ingest as ingest_module

    _RecordingHttpConnection.constructions.clear()
    _RecordingHttpConnection.requests.clear()
    monkeypatch.setattr(ingest_module.http.client, "HTTPConnection", _RecordingHttpConnection)
    executor = _file_download_node({"auth_mode": "api_key", "api_key_param": "api_key"})

    result = await executor(
        _download_state(
            _router_execute_token(token_builder),
            "http://downloads.example.test/archive.txt?visible=yes",
            api_key=_API_KEY,
        ),
        {},
    )

    assert _RecordingHttpConnection.requests == [
        (
            "GET",
            "/archive.txt?visible=yes&api_key=needed-api-key",
            {"User-Agent": "Mozilla/5.0 (compatible; contextunity-router/1.0)"},
        )
    ]
    metadata = as_json_dict(result["download_metadata"])
    display_url = get_str(metadata, "url")
    assert display_url
    assert _API_KEY not in display_url
    assert "api_key=REDACTED" in display_url
    assert _API_KEY not in json.dumps(result, sort_keys=True)
