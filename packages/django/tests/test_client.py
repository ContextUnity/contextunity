"""Django request verification for the installed ContextUnity integration."""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import pytest
from contextunity.core.config import get_core_config, reset_core_config
from contextunity.core.permissions import Permissions
from contextunity.core.sdk.client import close_contextunity_runtimes
from contextunity.core.signing import HmacBackend
from contextunity.core.token_utils.serialization import serialize_token
from contextunity.core.tokens import ContextToken, ProjectBound
from contextunity.django import ContextUnityClient, contextunity_client
from django.conf import settings
from django.http import HttpRequest


@pytest.fixture
def configured_auth(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> str:
    """Configure local HMAC verification and one canonical manifest project."""
    secret = "django-client-test-secret"
    manifest = tmp_path / "contextunity.project.yaml"
    _ = manifest.write_text(
        """apiVersion: contextunity/v1alpha8
kind: ContextUnityProject
project:
  id: django-project
  name: Django client test
  allowed_tenants: [django-project]
services:
  router:
    enabled: true
router:
  default_graph: test_graph
  graph:
    test_graph:
      builtin: dispatcher
      router_callbacks: [allowed_node]
  config:
    models:
      llm:
        default: openai/gpt-5.6-luna
""",
        encoding="utf-8",
    )
    monkeypatch.setenv("CU_MANIFEST_PATH", str(manifest))
    _ = reset_core_config()
    config = get_core_config()
    monkeypatch.setattr(config, "local_mode", True)
    monkeypatch.setattr(config.security, "platform_secret", secret)
    monkeypatch.setattr(config.security, "project_secret", "")
    monkeypatch.setattr(config, "shield_url", "")
    return secret


@pytest.fixture(autouse=True)
def configure_django_settings() -> None:
    """Configure the small Django settings surface required to construct HttpRequest."""
    if not settings.configured:
        settings.configure(DEFAULT_CHARSET="utf-8", SECRET_KEY="contextunity-test")


@pytest.fixture(autouse=True)
def close_sdk_runtime() -> Iterator[None]:
    """Stop process-local test runtimes so one test cannot retain another's transport."""
    yield
    _ = close_contextunity_runtimes()
    _ = reset_core_config()


def _request_for_token(token: ContextToken, backend: HmacBackend) -> tuple[HttpRequest, str]:
    request = HttpRequest()
    bearer = serialize_token(token, backend=backend)
    request.META["HTTP_AUTHORIZATION"] = f"Bearer {bearer}"
    return request, bearer


def _token(*, project_id: str, user_id: str = "django-user") -> ContextToken:
    return ContextToken(
        token_id=f"token-{user_id}",
        project_binding=ProjectBound(project_id),
        permissions=(Permissions.ROUTER_EXECUTE,),
        allowed_tenants=(project_id,),
        user_id=user_id,
    )


def test_contextunity_client_accepts_a_verified_exact_project_binding(configured_auth: str) -> None:
    request, _bearer = _request_for_token(
        _token(project_id="django-project"),
        HmacBackend("django-project", configured_auth),
    )

    client = contextunity_client(request=request)

    assert isinstance(client, ContextUnityClient)


def test_contextunity_client_uses_django_base_dir_when_manifest_override_is_unset(
    configured_auth: str,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    base_dir = tmp_path / "django-host"
    _ = base_dir.mkdir()
    _ = (base_dir / "contextunity.project.yaml").write_text(
        """apiVersion: contextunity/v1alpha8
kind: ContextUnityProject
project:
  id: host-project
  name: Django BASE_DIR test
  allowed_tenants: [host-project]
services:
  router:
    enabled: true
router:
  default_graph: test_graph
  graph:
    test_graph:
      builtin: dispatcher
      router_callbacks: [allowed_node]
  config:
    models:
      llm:
        default: openai/gpt-5.6-luna
""",
        encoding="utf-8",
    )
    monkeypatch.delenv("CU_MANIFEST_PATH", raising=False)
    monkeypatch.setattr(settings, "BASE_DIR", base_dir, raising=False)
    request, _bearer = _request_for_token(
        _token(project_id="host-project"),
        HmacBackend("host-project", configured_auth),
    )

    client = contextunity_client(request=request)

    assert isinstance(client, ContextUnityClient)


@pytest.mark.parametrize("failure", ("signature", "project"))
def test_contextunity_client_rejects_invalid_or_mismatched_signed_bearers(
    failure: str,
    configured_auth: str,
) -> None:
    if failure == "signature":
        request, bearer = _request_for_token(
            _token(project_id="django-project"),
            HmacBackend("django-project", configured_auth),
        )
        unsigned, signature = bearer.rsplit(".", 1)
        replacement = "A" if signature[0] != "A" else "B"
        request.META["HTTP_AUTHORIZATION"] = f"Bearer {unsigned}.{replacement}{signature[1:]}"
    else:
        request, _bearer = _request_for_token(
            _token(project_id="other-project"),
            HmacBackend("other-project", configured_auth),
        )

    with pytest.raises(PermissionError):
        _ = contextunity_client(request=request)


def test_contextunity_client_requires_authorization_header() -> None:
    request = HttpRequest()

    with pytest.raises(PermissionError, match="Authorization bearer"):
        _ = contextunity_client(request=request)
