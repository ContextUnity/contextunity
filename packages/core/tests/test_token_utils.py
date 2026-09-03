"""HTTP token extraction and verifier-backend construction."""

from __future__ import annotations

import base64
from types import MappingProxyType, SimpleNamespace

import pytest
from contextunity.core.config import SharedConfig, SharedSecurityConfig
from contextunity.core.ed25519 import Ed25519Backend
from contextunity.core.signing import HmacBackend
from contextunity.core.token_utils.http import (
    build_verifier_backend_from_token_string,
    extract_token_string_from_http_request,
)
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from starlette.datastructures import Headers

pytestmark = pytest.mark.unit


def _ed25519_public_b64() -> str:
    public = Ed25519PrivateKey.generate().public_key()
    der = public.public_bytes(
        encoding=serialization.Encoding.DER,
        format=serialization.PublicFormat.SubjectPublicKeyInfo,
    )
    return base64.b64encode(der).decode()


def _hmac_config(*, platform_secret: str) -> SharedConfig:
    return SharedConfig(
        security=SharedSecurityConfig(platform_secret=platform_secret, project_secret=""),
    )


class TestExtractTokenStringFromHttpRequest:
    @pytest.mark.parametrize(
        ("request_obj", "expected_token"),
        [
            (SimpleNamespace(META={"HTTP_AUTHORIZATION": "Bearer my-token"}), "my-token"),
            (SimpleNamespace(META={"HTTP_AUTHORIZATION": "bearer my-token"}), ""),
            (SimpleNamespace(META={"HTTP_AUTHORIZATION": "Basic user:pass"}), ""),
            (SimpleNamespace(META={"HTTP_AUTHORIZATION": "Bearer    "}), ""),
            (SimpleNamespace(META={"HTTP_X_CONTEXT_TOKEN": "my-x-token"}), "my-x-token"),
            (SimpleNamespace(headers={"authorization": "Bearer my-token"}), "my-token"),
            (SimpleNamespace(headers={"authorization": "bearer my-token"}), ""),
            (SimpleNamespace(headers={"authorization": "Basic user:pass"}), ""),
            (SimpleNamespace(headers={"authorization": "Bearer"}), ""),
            (SimpleNamespace(headers={"authorization": b"Bearer bytes-token"}), "bytes-token"),
            (SimpleNamespace(headers={"x-context-token": "my-x-token-header"}), "my-x-token-header"),
            (SimpleNamespace(session={"context_token": " session-token "}), "session-token"),
            (SimpleNamespace(session={"context_token": "   "}), ""),
            (SimpleNamespace(session={"context_token": None}), ""),
            (SimpleNamespace(session={"context_token": 123}), ""),
            (SimpleNamespace(), ""),
            (SimpleNamespace(META={}), ""),
            (SimpleNamespace(META=MappingProxyType({"HTTP_AUTHORIZATION": "Bearer mapping-meta"})), ""),
            (SimpleNamespace(headers={}), ""),
            (
                SimpleNamespace(headers=MappingProxyType({"authorization": "Bearer mapping-token"})),
                "mapping-token",
            ),
            (
                SimpleNamespace(headers=Headers({"authorization": "Bearer starlette-token"})),
                "starlette-token",
            ),
        ],
        ids=[
            "django_bearer",
            "django_bearer_lowercase",
            "django_basic",
            "django_bearer_empty",
            "django_x_header",
            "fastapi_bearer",
            "fastapi_bearer_lowercase",
            "fastapi_basic",
            "fastapi_bearer_too_short",
            "fastapi_bearer_bytes",
            "fastapi_x_header",
            "session_valid",
            "session_whitespace",
            "session_none",
            "session_int",
            "empty",
            "empty_meta",
            "mapping_meta_ignored",
            "empty_headers",
            "mapping_headers",
            "starlette_headers",
        ],
    )
    def test_extraction_variations(self, request_obj: object, expected_token: str) -> None:
        assert extract_token_string_from_http_request(request_obj) == expected_token


class TestBuildVerifierBackend:
    @pytest.mark.parametrize(
        ("token_str", "shield_url", "config", "fetch_raises"),
        [
            ("too.few", "", None, False),
            ("too.many.parts.here", "", None, False),
            ("legacykid.payload.sig", "", None, False),
            ("proj:hmac-v1.payload.sig", "", _hmac_config(platform_secret=""), False),
            ("proj:session-1.payload.sig", "", None, False),
            ("proj:other-1.payload.sig", "", None, False),
            (
                "proj:hmac-v1.payload.sig",
                "http://shield",
                _hmac_config(platform_secret="my-secret"),
                False,
            ),
            ("proj:session-1.payload.sig", "http://shield", None, True),
        ],
        ids=[
            "too_few_parts",
            "too_many_parts",
            "legacy_kid",
            "hmac_missing_secret",
            "session_without_shield",
            "unknown_key_version",
            "hmac_rejected_when_shield_enabled",
            "session_shield_fetch_fails",
        ],
    )
    def test_build_verifier_backend_rejects(
        self,
        token_str: str,
        shield_url: str,
        config: SharedConfig | None,
        fetch_raises: bool,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        if fetch_raises:

            def _fail(*_args: object, **_kwargs: object) -> tuple[str, str]:
                raise RuntimeError("shield unavailable")

            monkeypatch.setattr(
                "contextunity.core.token_utils.http.fetch_project_public_key_sync",
                _fail,
            )
        assert (
            build_verifier_backend_from_token_string(
                token_str,
                shield_url=shield_url,
                config=config,
            )
            is None
        )

    def test_hmac_backend_success(self) -> None:
        backend = build_verifier_backend_from_token_string(
            "proj:hmac-v1.payload.sig",
            config=_hmac_config(platform_secret="my-secret"),
        )
        assert isinstance(backend, HmacBackend)

    def test_ed25519_backend_fetches_from_shield(self, monkeypatch: pytest.MonkeyPatch) -> None:
        public_b64 = _ed25519_public_b64()
        captured: list[tuple[str, str, str, str]] = []

        def _fetch(
            project_id: str,
            kid: str,
            shield_url: str,
            *,
            provenance: str,
            config: SharedConfig | None = None,
        ) -> tuple[str, str]:
            captured.append((project_id, kid, shield_url, provenance))
            assert config is None
            return (public_b64, kid)

        monkeypatch.setattr("contextunity.core.token_utils.http.fetch_project_public_key_sync", _fetch)
        backend = build_verifier_backend_from_token_string(
            "proj:session-1.payload.sig",
            shield_url="http://shield",
        )
        assert captured == [("proj", "proj:session-1", "http://shield", "service:http:fetch_public_key")]
        assert isinstance(backend, Ed25519Backend)
