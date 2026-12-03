"""GCS tool confinement to the verified ``{tenant}/{project}/`` scope.

The Google Cloud Storage client is the only faked boundary; tools run through
their public LangChain ``ainvoke`` seam with a verified execution token.
"""

from __future__ import annotations

from contextvars import Token

import pytest
from contextunity.core.authz.context import reset_auth_context
from contextunity.core.narrowing import await_object, object_attr
from contextunity.core.project_binding import PlatformBound, ProjectBinding, ProjectBound
from contextunity.core.tokens import ContextToken, TokenBuilder
from contextunity.core.types import JsonDict, is_json_dict

from contextunity.router.core import get_core_config
from contextunity.router.core.context import reset_current_access_token, set_current_access_token
from contextunity.router.modules.tools.gcs_tools import gcs_download, gcs_list, gcs_upload

_BUCKET = "shared-bucket"


class _FakeBlob:
    def __init__(self, store: dict[str, bytes], name: str) -> None:
        self._store = store
        self.name = name
        self.size: int | None = len(store.get(name, b""))
        self.content_type: str | None = "text/plain"
        self.updated: object | None = None

    def exists(self) -> bool:
        return self.name in self._store

    def download_as_bytes(self) -> bytes:
        return self._store[self.name]

    def upload_from_string(self, data: bytes | str, content_type: str | None = None) -> None:
        del content_type
        self._store[self.name] = data.encode() if isinstance(data, str) else data


class _FakeBucket:
    def __init__(self, store: dict[str, bytes]) -> None:
        self._store = store

    def blob(self, blob_name: str) -> _FakeBlob:
        return _FakeBlob(self._store, blob_name)

    def list_blobs(self, prefix: str = "", max_results: int | None = None) -> list[_FakeBlob]:
        names = sorted(name for name in self._store if name.startswith(prefix))
        return [_FakeBlob(self._store, name) for name in names[:max_results]]


class _FakeClient:
    def __init__(self, store: dict[str, bytes]) -> None:
        self._store = store

    def bucket(self, bucket_name: str) -> _FakeBucket:
        assert bucket_name == _BUCKET
        return _FakeBucket(self._store)


@pytest.fixture
def gcs_store(monkeypatch: pytest.MonkeyPatch) -> dict[str, bytes]:
    store: dict[str, bytes] = {"tenant-b/proj-a/secret.txt": b"other tenant"}
    monkeypatch.setattr(
        "contextunity.router.modules.providers.storage.gcs._load_gcs_client",
        lambda: _FakeClient(store),
    )
    monkeypatch.setattr(get_core_config().router, "gcs_default_bucket", _BUCKET)
    reset_auth_context()
    return store


def _bind(binding: ProjectBinding, tenants: tuple[str, ...]) -> Token[ContextToken | None]:
    token = TokenBuilder().mint_root(
        user_ctx={},
        permissions=("storage:read", "storage:write"),
        ttl_s=60,
        project_binding=binding,
        allowed_tenants=tenants,
    )
    return set_current_access_token(token)


async def _invoke(tool: object, payload: JsonDict) -> JsonDict:
    invoke = object_attr(tool, "ainvoke")
    assert callable(invoke)
    result = await await_object(invoke(payload))
    assert is_json_dict(result)
    return result


_REJECTED = [
    (gcs_upload, {"content": "x", "path": "../../tenant-b/proj-a/secret.txt"}),
    (gcs_upload, {"content": "x", "path": "/tenant-b/proj-a/secret.txt"}),
    (gcs_download, {"path": "a/../../../tenant-b/proj-a/secret.txt"}),
    (gcs_download, {"path": "a//b"}),
    (gcs_download, {"path": ""}),
    (gcs_list, {"prefix": "../"}),
    (gcs_list, {"prefix": "..\\tenant-b"}),
]


@pytest.mark.asyncio
@pytest.mark.parametrize(("tool", "payload"), _REJECTED)
async def test_paths_outside_scope_are_rejected_without_gcs_effect(
    gcs_store: dict[str, bytes], tool: object, payload: JsonDict
) -> None:
    ref = _bind(ProjectBound("proj-a"), ("tenant-a",))
    try:
        result = await _invoke(tool, payload)
    finally:
        reset_current_access_token(ref)

    assert result["success"] is False
    assert "content" not in result
    assert gcs_store == {"tenant-b/proj-a/secret.txt": b"other tenant"}


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("binding", "tenants"),
    [
        (PlatformBound(), ("tenant-a",)),
        (ProjectBound("proj-a"), ()),
        (ProjectBound("proj-a"), ("a", "b")),
    ],
    ids=["platform-bound", "no-tenant", "ambiguous-tenant"],
)
async def test_unbound_identity_fails_closed(
    gcs_store: dict[str, bytes], binding: ProjectBinding, tenants: tuple[str, ...]
) -> None:
    ref = _bind(binding, tenants)
    try:
        result = await _invoke(gcs_upload, {"content": "x", "path": "out.txt"})
    finally:
        reset_current_access_token(ref)

    assert result["success"] is False
    assert gcs_store == {"tenant-b/proj-a/secret.txt": b"other tenant"}


@pytest.mark.asyncio
async def test_operations_are_confined_to_verified_scope(gcs_store: dict[str, bytes]) -> None:
    ref = _bind(ProjectBound("proj-a"), ("tenant-a",))
    try:
        uploaded = await _invoke(gcs_upload, {"content": "report", "path": "exports/r.csv"})
        downloaded = await _invoke(gcs_download, {"path": "exports/r.csv"})
        listed = await _invoke(gcs_list, {"prefix": ""})
    finally:
        reset_current_access_token(ref)

    assert uploaded["gcs_uri"] == f"gs://{_BUCKET}/tenant-a/proj-a/exports/r.csv"
    assert gcs_store["tenant-a/proj-a/exports/r.csv"] == b"report"
    assert downloaded["content"] == "report"
    blobs = listed["blobs"]
    assert isinstance(blobs, list)
    assert [blob["name"] for blob in blobs if is_json_dict(blob)] == ["exports/r.csv"]
