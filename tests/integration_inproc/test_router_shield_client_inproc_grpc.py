"""Real aio Shield boundary coverage for Router's public secret client."""

from __future__ import annotations

import asyncio
import socket
import threading
from collections.abc import Iterator
from pathlib import Path

import pytest
from contextunity.core.authz.context import (
    get_auth_context,
    reset_auth_context,
    set_auth_context,
)
from contextunity.core.exceptions import PlatformServiceError, SecurityError
from contextunity.core.signing import (
    HmacBackend,
    get_signing_backend,
)
from contextunity.router.service.shield_client import shield_get_secret, shield_verify_secret

from tests.integration_inproc.router_shield_client_grpc_support import (
    PROJECT_ID,
    PROMPT_PATH,
    TENANT_ID,
    ShieldGrpcHarness,
    start_shield_grpc_harness,
)

pytestmark = [pytest.mark.integration, pytest.mark.inproc]


@pytest.fixture()
def shield_grpc_harness(tmp_path: Path) -> Iterator[ShieldGrpcHarness]:
    harness = start_shield_grpc_harness(tmp_path)
    previous_auth_context = get_auth_context()
    try:
        yield harness
    finally:
        if previous_auth_context is None:
            reset_auth_context()
        else:
            set_auth_context(previous_auth_context)
        harness.close()


def _seed_secret(harness: ShieldGrpcHarness, path: str, value: str) -> None:
    asyncio.run(harness.seed_secret(path, value, tenant_id=TENANT_ID))


def _start_overlapping_harnesses(
    first_root: Path,
    second_root: Path,
) -> tuple[ShieldGrpcHarness, ShieldGrpcHarness]:
    """Start two harnesses without leaking the first if the second fails."""
    first = start_shield_grpc_harness(first_root)
    try:
        second = start_shield_grpc_harness(second_root)
    except BaseException:
        first.close()
        raise
    return first, second


def test_public_client_round_trip_preserves_attenuated_metadata_and_secret_scopes(
    shield_grpc_harness: ShieldGrpcHarness,
) -> None:
    shield_grpc_harness.authorization(("shield:secrets:read",))
    _seed_secret(shield_grpc_harness, PROMPT_PATH, "opaque-token")
    assert (
        shield_get_secret(PROMPT_PATH, shield_url=shield_grpc_harness.endpoint, tenant_id=TENANT_ID) == "opaque-token"
    )
    assert shield_verify_secret(
        PROMPT_PATH, "opaque-token", shield_url=shield_grpc_harness.endpoint, tenant_id=TENANT_ID
    )


def test_public_client_rejects_a_missing_secret_with_public_wire_error(shield_grpc_harness: ShieldGrpcHarness) -> None:
    shield_grpc_harness.authorization(("shield:secrets:read",))
    with pytest.raises(PlatformServiceError) as error:
        shield_get_secret(PROMPT_PATH, shield_url=shield_grpc_harness.endpoint, tenant_id=TENANT_ID)
    assert "not_found" in str(error.value)
    assert shield_grpc_harness.backend.is_empty


def test_public_client_returns_false_when_secret_verification_mismatches(
    shield_grpc_harness: ShieldGrpcHarness,
) -> None:
    shield_grpc_harness.authorization(("shield:secrets:read",))
    _seed_secret(shield_grpc_harness, PROMPT_PATH, "stored-token")
    assert not shield_verify_secret(
        PROMPT_PATH, "different-token", shield_url=shield_grpc_harness.endpoint, tenant_id=TENANT_ID
    )


def test_public_client_rejects_missing_secret_verification_with_public_wire_error(
    shield_grpc_harness: ShieldGrpcHarness,
) -> None:
    shield_grpc_harness.authorization(("shield:secrets:read",))
    with pytest.raises(PlatformServiceError) as error:
        shield_verify_secret(
            PROMPT_PATH, "candidate-token", shield_url=shield_grpc_harness.endpoint, tenant_id=TENANT_ID
        )
    assert "not_found" in str(error.value)


def test_public_client_sanitizes_storage_outage_without_plaintext_fallback(
    shield_grpc_harness: ShieldGrpcHarness,
) -> None:
    shield_grpc_harness.authorization(("shield:secrets:read",))
    _seed_secret(shield_grpc_harness, PROMPT_PATH, "never-in-error")
    shield_grpc_harness.backend.outage_message = "storage outage exposed never-in-error"
    with pytest.raises(SecurityError) as error:
        shield_get_secret(PROMPT_PATH, shield_url=shield_grpc_harness.endpoint, tenant_id=TENANT_ID)
    assert "never-in-error" not in str(error.value)
    assert "storage outage" not in str(error.value)
    assert PROJECT_ID in PROMPT_PATH


def test_public_client_fails_closed_when_the_grpc_transport_is_unreachable(
    shield_grpc_harness: ShieldGrpcHarness,
) -> None:
    shield_grpc_harness.authorization(("shield:secrets:read",))
    endpoint = shield_grpc_harness.endpoint
    shield_grpc_harness.close()
    with pytest.raises(SecurityError):
        shield_get_secret(PROMPT_PATH, shield_url=endpoint, tenant_id=TENANT_ID)
    assert shield_grpc_harness.backend.is_empty


def test_public_client_rejects_correctly_signed_foreign_project_hmac_at_transport(
    shield_grpc_harness: ShieldGrpcHarness,
) -> None:
    shield_grpc_harness.authorization(("shield:secrets:read",), project_id="foreign-project")

    with pytest.raises(SecurityError):
        shield_get_secret(
            PROMPT_PATH,
            shield_url=shield_grpc_harness.endpoint,
            tenant_id=TENANT_ID,
        )

    assert shield_grpc_harness.backend.read_requests == []


def test_overlapping_harnesses_preserve_signing_sentinel_and_scope_hmac_authority(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    sentinel = HmacBackend("sentinel", "sentinel-test-key")
    previous_auth_context = get_auth_context()
    first_root = tmp_path / "first"
    second_root = tmp_path / "second"
    first_root.mkdir()
    second_root.mkdir()
    first, second = _start_overlapping_harnesses(first_root, second_root)
    monkeypatch.setattr("contextunity.core.signing.registry._active_backend", sentinel)
    try:
        first.authorization(("shield:secrets:read",))
        _seed_secret(first, PROMPT_PATH, "first-secret")
        _seed_secret(second, PROMPT_PATH, "second-secret")

        assert get_signing_backend() is sentinel
        assert shield_get_secret(PROMPT_PATH, shield_url=first.endpoint, tenant_id=TENANT_ID) == "first-secret"
        with pytest.raises(SecurityError):
            shield_get_secret(PROMPT_PATH, shield_url=second.endpoint, tenant_id=TENANT_ID)
        assert second.backend.read_requests == []

        second.authorization(("shield:secrets:read",))
        assert shield_get_secret(PROMPT_PATH, shield_url=second.endpoint, tenant_id=TENANT_ID) == "second-secret"
        first.close()
        assert get_signing_backend() is sentinel
    finally:
        if previous_auth_context is None:
            reset_auth_context()
        else:
            set_auth_context(previous_auth_context)
        first.close()
        second.close()


def test_second_harness_startup_failure_closes_first_server_thread(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A failed second harness startup closes the already-running first server."""
    started: list[ShieldGrpcHarness] = []
    original_thread_ids = {thread.ident for thread in threading.enumerate() if thread.is_alive()}
    real_start = start_shield_grpc_harness

    def fail_second_start(path: Path) -> ShieldGrpcHarness:
        if started:
            raise RuntimeError("injected second harness startup failure")
        harness = real_start(path)
        started.append(harness)
        return harness

    monkeypatch.setattr(
        "tests.integration_inproc.test_router_shield_client_inproc_grpc.start_shield_grpc_harness",
        fail_second_start,
    )

    with pytest.raises(RuntimeError, match="injected second harness startup failure"):
        _start_overlapping_harnesses(tmp_path / "first", tmp_path / "second")

    assert len(started) == 1
    host, port = started[0].endpoint.rsplit(":", maxsplit=1)
    with pytest.raises(OSError):
        socket.create_connection((host, int(port)), timeout=1)
    assert {thread.ident for thread in threading.enumerate() if thread.is_alive()} == original_thread_ids
