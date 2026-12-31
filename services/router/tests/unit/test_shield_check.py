"""Public configuration lifecycle coverage for Router's Shield firewall."""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import grpc
import pytest

from contextunity.router.core.config.main import RouterConfig, reset_core_config, set_core_config
from contextunity.router.service.shield_check import (
    ShieldCheckTarget,
    check_user_input,
    get_shield_check_channel,
    resolve_shield_check_target,
)
from contextunity.router.service.shield_client import shield_verify_secret

from .shield_check_test_support import (
    ShieldChannelRecorder,
    SuccessfulShieldClient,
    UnavailableShieldClient,
)


@pytest.fixture()
def reset_router_config() -> Iterator[None]:
    """Use the public Router configuration lifecycle for Shield isolation."""
    reset_core_config()
    try:
        yield
    finally:
        reset_core_config()


@pytest.fixture()
def shield_channel_recorder(monkeypatch: pytest.MonkeyPatch) -> ShieldChannelRecorder:
    """Record Shield channel lifecycle at its external gRPC boundary."""
    from contextunity.core import shield_pb2_grpc

    recorder = ShieldChannelRecorder()
    monkeypatch.setattr("contextunity.core.grpc_utils.create_channel", recorder.create_channel)
    monkeypatch.setattr(shield_pb2_grpc, "ShieldServiceStub", UnavailableShieldClient)
    return recorder


@pytest.fixture()
def shield_scan_targets(
    monkeypatch: pytest.MonkeyPatch,
    shield_channel_recorder: ShieldChannelRecorder,
) -> list[str]:
    """Observe only the endpoint that reaches the external Scan boundary."""
    from contextunity.core import shield_pb2_grpc

    scan_targets: list[str] = []

    def successful_client(channel: grpc.aio.Channel) -> SuccessfulShieldClient:
        return SuccessfulShieldClient(
            channel,
            target_for=shield_channel_recorder.target_for,
            scan_targets=scan_targets,
        )

    def shield_metadata() -> tuple[tuple[str, str], ...]:
        return (("authorization", "Bearer test-token"),)

    monkeypatch.setattr(shield_pb2_grpc, "ShieldServiceStub", successful_client)
    monkeypatch.setattr(
        "contextunity.router.service.shield_client.shield_metadata", shield_metadata
    )
    return scan_targets


@pytest.mark.asyncio
async def test_public_config_lifecycle_replaces_and_clears_shield_channel(
    shield_channel_recorder: ShieldChannelRecorder,
    reset_router_config: None,
) -> None:
    """Each public config mutation uses its current Shield endpoint only."""
    first_url = "shield-a.internal:50054"
    second_url = "shield-b.internal:50054"
    restored_url = "localhost:50054"

    try:
        set_core_config(RouterConfig(shield_url=first_url))
        first = await check_user_input("first")
        same_config = await check_user_input("same-config")

        set_core_config(RouterConfig(local_mode=True, shield_url=first_url))
        mode_changed = await check_user_input("mode-changed")

        set_core_config(RouterConfig(shield_url=second_url))
        replaced = await check_user_input("replaced")

        set_core_config(RouterConfig())
        disabled = await check_user_input("disabled")

        set_core_config(RouterConfig(shield_url=restored_url))
        restored = await check_user_input("restored")

        reset_core_config()
        reset = await check_user_input("reset")

        assert first.blocked is True
        assert same_config.blocked is True
        assert mode_changed.blocked is True
        assert replaced.blocked is True
        assert disabled.mode == "passthrough"
        assert restored.blocked is True
        assert reset.mode == "passthrough"
        assert shield_channel_recorder.targets == [first_url, first_url, second_url, restored_url]
    finally:
        await shield_channel_recorder.close()


@pytest.mark.asyncio
async def test_same_generation_url_change_never_returns_the_stale_channel(
    shield_channel_recorder: ShieldChannelRecorder,
    reset_router_config: None,
) -> None:
    first_url = "shield-a.internal:50054"
    second_url = "shield-b.internal:50054"
    set_core_config(RouterConfig(shield_url=first_url))
    target = resolve_shield_check_target()

    try:
        first = get_shield_check_channel(target)
        second = get_shield_check_channel(
            ShieldCheckTarget(url=second_url, generation=target.generation)
        )

        assert second is not first
        assert shield_channel_recorder.targets == [first_url, second_url]
    finally:
        await shield_channel_recorder.close()


@pytest.mark.asyncio
# Configured targets must remain fail-closed regardless of target shape.
@pytest.mark.parametrize(
    "shield_url",
    ["shield.production:50054", "localhost:50054", "malformed Shield target"],
)
async def test_configured_shield_errors_fail_closed_for_all_target_shapes(
    shield_url: str,
    shield_channel_recorder: ShieldChannelRecorder,
    reset_router_config: None,
) -> None:
    """Configured Shield transport failures always block, including localhost."""
    try:
        set_core_config(RouterConfig(shield_url=shield_url))

        result = await check_user_input("hello", request_id="request", tenant="tenant")

        assert result.blocked is True
        assert result.reason == "Shield unavailable"
        assert result.mode == "shield"
        assert shield_channel_recorder.targets == [shield_url]
    finally:
        await shield_channel_recorder.close()


@pytest.mark.asyncio
@pytest.mark.parametrize("shield_url", ["", "  "])
async def test_no_shield_passthrough_never_creates_a_channel(
    shield_url: str,
    shield_channel_recorder: ShieldChannelRecorder,
    reset_router_config: None,
) -> None:
    """Blank configuration disables Shield without creating a remote channel."""
    try:
        set_core_config(RouterConfig(shield_url=shield_url))
        result = await check_user_input("blank")

        assert result.mode == "passthrough"
        assert shield_channel_recorder.targets == []
    finally:
        await shield_channel_recorder.close()


def test_unconfigured_shield_verify_returns_false_without_a_secret(
    reset_router_config: None,
) -> None:
    """Secret verification fails closed when Router has no Shield endpoint."""
    set_core_config(RouterConfig())

    assert shield_verify_secret("tenant/secret", "candidate", tenant_id="tenant") is False


@pytest.mark.asyncio
async def test_malformed_configured_shield_fails_closed_after_public_reset(
    monkeypatch: pytest.MonkeyPatch,
    shield_channel_recorder: ShieldChannelRecorder,
    reset_router_config: None,
    tmp_path: Path,
) -> None:
    """A malformed configured Shield file cannot bypass the firewall after reset."""
    config_file = tmp_path / "router.yml"
    config_file.write_text(
        "shield_url: shield.production:50054\nport: not-a-port\n",
        encoding="utf-8",
    )
    monkeypatch.setenv("CU_ROUTER_CONFIG_FILE", str(config_file))
    reset_core_config()

    try:
        result = await check_user_input("config-read-error")

        assert result.blocked is True
        assert result.reason == "Shield unavailable"
        assert result.mode == "shield"
        assert shield_channel_recorder.targets == []
    finally:
        reset_core_config()
        await shield_channel_recorder.close()


@pytest.mark.asyncio
@pytest.mark.parametrize("transition", ["url", "disabled", "reset"])
async def test_public_config_transition_never_reuses_an_acquired_channel(
    transition: str,
    shield_channel_recorder: ShieldChannelRecorder,
    reset_router_config: None,
) -> None:
    """A public check after config publication never uses its prior channel."""
    first_url = "shield-a.internal:50054"
    second_url = "shield-b.internal:50054"
    set_core_config(RouterConfig(shield_url=first_url))

    try:
        first = await check_user_input("first")
        if transition == "url":
            set_core_config(RouterConfig(shield_url=second_url))
        elif transition == "disabled":
            set_core_config(RouterConfig())
        else:
            reset_core_config()

        current = await check_user_input("current")

        if transition == "url":
            assert first.blocked is True
            assert current.blocked is True
            assert shield_channel_recorder.targets == [first_url, second_url]
        else:
            assert first.blocked is True
            assert current.mode == "passthrough"
            assert shield_channel_recorder.targets == [first_url]
    finally:
        await shield_channel_recorder.close()


@pytest.mark.asyncio
@pytest.mark.parametrize("transition", ["url", "disabled", "reset"])
async def test_config_change_after_channel_acquisition_blocks_stale_scan(
    transition: str,
    monkeypatch: pytest.MonkeyPatch,
    shield_channel_recorder: ShieldChannelRecorder,
    shield_scan_targets: list[str],
    reset_router_config: None,
) -> None:
    """A public config change during client construction cannot start a stale Scan."""
    from contextunity.core import shield_pb2_grpc

    first_url = "shield-a.internal:50054"
    second_url = "shield-b.internal:50054"
    set_core_config(RouterConfig(shield_url=first_url))
    changed = False

    def reconfigured_client(channel: grpc.aio.Channel) -> SuccessfulShieldClient:
        nonlocal changed
        if not changed:
            changed = True
            if transition == "url":
                set_core_config(RouterConfig(shield_url=second_url))
            elif transition == "disabled":
                set_core_config(RouterConfig())
            else:
                reset_core_config()
        return SuccessfulShieldClient(
            channel,
            target_for=shield_channel_recorder.target_for,
            scan_targets=shield_scan_targets,
        )

    monkeypatch.setattr(shield_pb2_grpc, "ShieldServiceStub", reconfigured_client)
    try:
        result = await check_user_input("current")

        assert changed is True
        if transition == "url":
            assert result.blocked is False
            assert shield_channel_recorder.targets == [first_url, second_url]
            assert shield_scan_targets == [second_url]
        else:
            assert result.mode == "passthrough"
            assert shield_channel_recorder.targets == [first_url]
            assert shield_scan_targets == []
    finally:
        await shield_channel_recorder.close()


pytestmark = pytest.mark.ordinary
