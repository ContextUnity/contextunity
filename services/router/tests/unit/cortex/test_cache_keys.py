"""Cache key layout: last ``:`` separates tenant from rest (tenant may contain ``:``)."""

from __future__ import annotations

import pytest

from contextunity.router.cortex.services.cache import (
    make_query_cache_key,
    make_session_cache_key,
    make_settings_cache_key,
    parse_namespaced_cache_key,
    parse_tenant_cache_body,
)


def test_parse_tenant_cache_body_uses_last_colon() -> None:
    assert parse_tenant_cache_body("acme:hash") == ("acme", "hash")
    assert parse_tenant_cache_body("acme:prod:hash") == ("acme:prod", "hash")
    assert parse_tenant_cache_body("hash") == (None, "hash")


def test_session_key_roundtrip_with_colon_in_tenant() -> None:
    key = make_session_cache_key("sess-1", tenant_id="acme:prod")
    assert key == "session:acme:prod:sess-1"
    parsed = parse_namespaced_cache_key(key, kind="session")
    assert parsed == ("acme:prod", "sess-1")


def test_query_and_settings_keys_parse() -> None:
    q = make_query_cache_key("hello", tenant_id="t1")
    tenant, rest = parse_namespaced_cache_key(q, kind="query") or (None, "")
    assert tenant == "t1"
    assert len(rest) == 16  # sha256 prefix

    s = make_settings_cache_key("max_tokens", tenant_id="acme:x")
    assert parse_namespaced_cache_key(s, kind="settings") == ("acme:x", "max_tokens")


pytestmark = pytest.mark.ordinary
