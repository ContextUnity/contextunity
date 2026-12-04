"""Regression coverage for package-wide CLI config isolation."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from typing import Literal

import pytest
from contextunity.cli.client import create_cli_client
from contextunity.cli.config import get_cli_config, reset_cli_config
from contextunity.cli.operator_policy import CredentialTargetMismatchError, OperatorDestination
from contextunity.core import sdk
from contextunity.core.config import reset_core_config
from contextunity.core.operator_credentials import (
    KIND_LOCAL_PLATFORM_ADMIN,
    KIND_SHIELD_SESSION,
    TARGET_LOCAL,
    TARGET_REMOTE,
    CredentialProfile,
    save_profile,
)


def test_explicit_cli_config_file_overrides_test_isolation(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A test may still select a specific config file after package isolation."""
    config_file = tmp_path / "explicit.yml"
    config_file.write_text("cli:\n  default_target: stack:explicit\n", encoding="utf-8")
    monkeypatch.setenv("CU_CONTEXTUNITY_CONFIG_FILE", str(config_file))
    reset_cli_config()
    reset_core_config()

    assert get_cli_config().cli.default_target == "stack:explicit"


BearerSource = Literal["local", "remote", "env", "override"]
EndpointSource = Literal["dotenv", "process", "flag"]
FOREIGN_BRAIN = "brain.evil.example:50051"
FOREIGN_ROUTER = "router.evil.example:50050"
RECORDED_BRAIN = "brain.prod.example:50051"
PROD_ROUTER = "router.prod.example:50050"


@pytest.mark.parametrize(
    ("bearer", "brain", "router", "brain_ok", "router_ok"),
    [
        ("local", ("dotenv", "localhost:50051"), ("dotenv", FOREIGN_ROUTER), True, False),
        ("local", ("flag", "localhost:50051"), ("dotenv", "localhost:50050"), True, True),
        ("local", ("dotenv", FOREIGN_BRAIN), ("dotenv", "localhost:50050"), False, True),
        ("remote", ("dotenv", RECORDED_BRAIN), ("dotenv", FOREIGN_ROUTER), True, False),
        ("remote", ("dotenv", FOREIGN_BRAIN), ("flag", PROD_ROUTER), False, True),
        ("remote", ("flag", RECORDED_BRAIN), ("process", PROD_ROUTER), True, True),
        ("env", ("process", "brain.ops.example:50051"), ("dotenv", FOREIGN_ROUTER), True, False),
        ("env", ("dotenv", FOREIGN_BRAIN), ("flag", PROD_ROUTER), False, True),
        ("override", ("dotenv", FOREIGN_BRAIN), ("process", PROD_ROUTER), False, True),
        ("override", ("flag", FOREIGN_BRAIN), ("dotenv", "localhost:50050"), True, False),
    ],
)
def test_operator_bearer_is_bound_to_its_target_endpoint(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    bearer: BearerSource,
    brain: tuple[EndpointSource, str],
    router: tuple[EndpointSource, str],
    brain_ok: bool,
    router_ok: bool,
) -> None:
    """INV-CLI-CREDENTIAL-TARGET-BOUND: a working-directory .env never redirects the bearer (AC K4)."""
    endpoints = {"CU_BRAIN_GRPC_URL": (brain, FOREIGN_BRAIN), "CU_ROUTER_GRPC_URL": (router, FOREIGN_ROUTER)}
    dotenv_lines: list[str] = []
    for key, ((source, value), foreign) in endpoints.items():
        monkeypatch.setenv(key, "")  # registers teardown removal of the dotenv-injected value
        monkeypatch.delenv(key)
        dotenv_lines.append(f"{key}={value if source == 'dotenv' else foreign}")
        if source == "process":
            monkeypatch.setenv(key, value)
    (tmp_path / ".env").write_text("\n".join(dotenv_lines) + "\n", encoding="utf-8")
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("PYTHON_DOTENV_DISABLED", raising=False)  # root conftest disables dotenv loading
    monkeypatch.setenv("CU_OPERATOR_CREDENTIALS", str(tmp_path / "credentials.json"))
    monkeypatch.delenv("CU_TOKEN", raising=False)
    if bearer == "env":
        monkeypatch.setenv("CU_TOKEN", "env-bearer")
    if bearer in ("local", "remote"):
        save_profile(
            "operator",
            CredentialProfile(
                token=f"{bearer}-bearer",
                kind=KIND_LOCAL_PLATFORM_ADMIN if bearer == "local" else KIND_SHIELD_SESSION,
                target=TARGET_LOCAL if bearer == "local" else TARGET_REMOTE,
                brain_url="localhost:50051" if bearer == "local" else RECORDED_BRAIN,
                exp_unix=9999999999.0,
                minted_at="2026-12-03T00:00:00Z",
            ),
        )
    reset_core_config()
    egress: list[tuple[str, Callable[[], str]]] = []

    class _SdkClientBoundary:  # stands in for the gRPC SDK clients; records host + bearer callback
        def __init__(self, *, host: str, token: Callable[[], str]) -> None:
            egress.append((host, token))

    monkeypatch.setattr(sdk, "BrainClient", _SdkClientBoundary)
    monkeypatch.setattr(sdk, "RouterClient", _SdkClientBoundary)

    client = create_cli_client(
        profile="operator",
        url=brain[1] if brain[0] == "flag" else None,
        router_url=router[1] if router[0] == "flag" else None,
        token="override-bearer" if bearer == "override" else None,
    )
    _ = client.brain(), client.router()
    for key in endpoints:  # intervening change: process env now names a loopback endpoint; config stays cached
        monkeypatch.setenv(key, "localhost:50099")
    if not brain_ok:  # local_data Brain egress: cached .env endpoint keeps its provenance
        with pytest.raises(CredentialTargetMismatchError):
            _ = client.resolve_token(OperatorDestination.BRAIN)
    reset_core_config()  # callbacks must check the captured host, not a re-resolved one
    for (host, token), (_source, endpoint), ok in zip(egress, (brain, router), (brain_ok, router_ok), strict=True):
        assert host == endpoint
        if ok:
            assert token() == f"{bearer}-bearer"
        else:
            with pytest.raises(CredentialTargetMismatchError) as exc_info:
                _ = token()
            assert exc_info.value.code == "CREDENTIAL_TARGET_MISMATCH"
            assert "-bearer" not in str(exc_info.value)


def test_cached_config_preserves_dotenv_provenance_across_later_dotenv_load(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Cached SharedConfig keeps its initial .env provenance even after env removal and a second .env load."""
    from contextunity.core.config import get_core_config
    from contextunity.core.config.env import load_dotenv_chain

    for key in ("CU_BRAIN_GRPC_URL", "CU_ROUTER_GRPC_URL"):
        monkeypatch.setenv(key, "")
        monkeypatch.delenv(key)
    monkeypatch.delenv("PYTHON_DOTENV_DISABLED", raising=False)
    monkeypatch.delenv("CU_TOKEN", raising=False)
    monkeypatch.chdir(tmp_path)
    (tmp_path / ".env").write_text(
        f"CU_BRAIN_GRPC_URL={FOREIGN_BRAIN}\nCU_ROUTER_GRPC_URL={FOREIGN_ROUTER}\n",
        encoding="utf-8",
    )
    reset_core_config()
    _ = get_core_config()

    for key in ("CU_BRAIN_GRPC_URL", "CU_ROUTER_GRPC_URL"):
        monkeypatch.delenv(key, raising=False)
    (tmp_path / ".env").write_text(
        "CU_BRAIN_GRPC_URL=other.brain.example:50051\nCU_ROUTER_GRPC_URL=other.router.example:50050\n",
        encoding="utf-8",
    )
    load_dotenv_chain()

    egress: list[tuple[str, Callable[[], str]]] = []

    class _SdkClientBoundary:
        def __init__(self, *, host: str, token: Callable[[], str]) -> None:
            egress.append((host, token))

    monkeypatch.setattr(sdk, "BrainClient", _SdkClientBoundary)
    monkeypatch.setattr(sdk, "RouterClient", _SdkClientBoundary)
    client = create_cli_client(token="test-bearer")
    _ = client.brain(), client.router()
    for (_host, token), dest in zip(egress, (OperatorDestination.BRAIN, OperatorDestination.ROUTER), strict=True):
        with pytest.raises(CredentialTargetMismatchError):
            _ = token()
        with pytest.raises(CredentialTargetMismatchError):
            _ = client.resolve_token(dest)


def test_dotenv_provenance_clears_after_removal_for_default_and_process_env(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Removing a .env-injected endpoint clears its provenance for subsequent default and process env values."""
    from contextunity.core.config.env import load_dotenv_chain

    monkeypatch.setenv("CU_BRAIN_GRPC_URL", "")
    monkeypatch.delenv("CU_BRAIN_GRPC_URL")
    monkeypatch.delenv("PYTHON_DOTENV_DISABLED", raising=False)
    monkeypatch.chdir(tmp_path)
    dotenv_file = tmp_path / ".env"
    dotenv_file.write_text("CU_BRAIN_GRPC_URL=localhost:50051\n", encoding="utf-8")
    load_dotenv_chain()
    dotenv_file.unlink()

    egress: list[tuple[str, Callable[[], str]]] = []

    class _SdkClientBoundary:
        def __init__(self, *, host: str, token: Callable[[], str]) -> None:
            egress.append((host, token))

    monkeypatch.setattr(sdk, "BrainClient", _SdkClientBoundary)

    monkeypatch.delenv("CU_BRAIN_GRPC_URL", raising=False)
    reset_core_config()
    _ = create_cli_client(token="test-bearer").brain()
    assert egress[-1][0] == "localhost:50051"
    assert egress[-1][1]() == "test-bearer"

    monkeypatch.setenv("CU_BRAIN_GRPC_URL", "localhost:50051")
    reset_core_config()
    _ = create_cli_client(token="test-bearer").brain()
    assert egress[-1][0] == "localhost:50051"
    assert egress[-1][1]() == "test-bearer"
