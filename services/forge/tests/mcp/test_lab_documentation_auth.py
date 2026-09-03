"""Lab documentation authority contracts."""

from __future__ import annotations

import asyncio
from collections.abc import Callable
from typing import Literal

import pytest
from contextunity.core import ContextToken
from contextunity.core.exceptions import ConfigurationError
from contextunity.core.permissions import Permissions, brain_caller_permissions
from contextunity.core.tokens import PlatformBound, ProjectBound

from contextunity.forge.config import ForgeConfig
from contextunity.forge.documentation import service
from contextunity.forge.lab.brain_client import OperatorBrainClient, require_system_operator


def _worker_config(*, local_mode: bool) -> ForgeConfig:
    return ForgeConfig(
        project_id="contextforge",
        brain_url="localhost:50051",
        local_mode=local_mode,
    )


def _signed_service_bearer(_: str) -> str:
    return "signed-service-bearer"


def _local_service_bearer(_: str) -> str:
    return "local-service-bearer"


def _resolved_token(
    token: ContextToken | None,
) -> Callable[[str, ForgeConfig], ContextToken | None]:
    def resolve_token(_: str, __: ForgeConfig) -> ContextToken | None:
        return token

    return resolve_token


def _parsed_token(token: ContextToken | None) -> Callable[[str], ContextToken | None]:
    def parse_token(_: str) -> ContextToken | None:
        return token

    return parse_token


async def _open_refresh_brain() -> None:
    async with service.open_brain_for_refresh():
        pytest.fail("invalid service authority must not open Brain")


def _documentation_service_token(
    *,
    local_mode: bool,
    profile: str,
    expected_profile: str | None = None,
    violation: Literal[
        "tenant",
        "user",
        "missing-permissions",
        "broad-permissions",
        "wrong-project",
        "wrong-platform",
        "wrong-agent",
    ]
    | None = None,
) -> ContextToken:
    permissions = brain_caller_permissions(profile)
    allowed_tenants = ("_doc",)
    user_id = None
    project_binding = PlatformBound() if local_mode else ProjectBound("contextforge")
    bound_profile = expected_profile or profile
    agent_id = f"local:forge-docs-{'worker' if bound_profile == 'forge_docs_writer' else 'reader'}"

    if violation == "tenant":
        allowed_tenants = ("other",)
    elif violation == "user":
        user_id = "operator"
    elif violation == "missing-permissions":
        permissions = ()
    elif violation == "broad-permissions":
        permissions = (*permissions, Permissions.WORKER_EXECUTE)
    elif violation == "wrong-project":
        project_binding = ProjectBound("other-project")
    elif violation == "wrong-platform":
        project_binding = ProjectBound("contextforge") if local_mode else PlatformBound()
    elif violation == "wrong-agent":
        agent_id = "local:operator"

    return ContextToken(
        token_id=f"{profile}-{violation or 'valid'}",
        project_binding=project_binding,
        permissions=permissions,
        allowed_tenants=allowed_tenants,
        user_id=user_id,
        agent_id=agent_id if local_mode else None,
    )


class TestDiscoverDocs:
    @pytest.mark.parametrize(
        ("profile", "local_mode"),
        [
            pytest.param("forge_docs_writer", False, id="writer-remote"),
            pytest.param("forge_docs_writer", True, id="writer-local"),
            pytest.param("forge_docs_reader", False, id="reader-remote"),
            pytest.param("forge_docs_reader", True, id="reader-local"),
        ],
    )
    def test_document_workers_accept_exact_profile(
        self,
        monkeypatch: pytest.MonkeyPatch,
        profile: str,
        local_mode: bool,
    ) -> None:
        config = _worker_config(local_mode=local_mode)
        token = _documentation_service_token(local_mode=local_mode, profile=profile)
        monkeypatch.setattr(service, "get_config", lambda: config)
        monkeypatch.setattr(
            service,
            "read_credential",
            _local_service_bearer if local_mode else _signed_service_bearer,
        )
        if local_mode:
            monkeypatch.setattr(service, "parse_token_string", _parsed_token(token))
        else:
            monkeypatch.setattr(
                service,
                "resolve_context_token_from_bearer",
                _resolved_token(token),
            )

        async def inspect_token() -> None:
            open_brain = (
                service.open_brain_for_refresh
                if profile == "forge_docs_writer"
                else service.open_brain_for_docs_read
            )
            async with open_brain() as brain:
                assert isinstance(brain.token, ContextToken)
                assert brain.token.allowed_tenants == ("_doc",)
                assert brain.token.permissions == brain_caller_permissions(profile)
                assert brain.token.agent_id == token.agent_id
                assert brain.token.user_id is None

        asyncio.run(inspect_token())

    def test_document_worker_rejects_missing_service_credential(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        config = _worker_config(local_mode=False)

        def no_credential(_: str) -> str:
            return ""

        monkeypatch.setattr(service, "get_config", lambda: config)
        monkeypatch.setattr(service, "read_credential", no_credential)
        with pytest.raises(ConfigurationError, match="requires"):
            asyncio.run(_open_refresh_brain())

    @pytest.mark.parametrize(
        ("profile", "local_mode"),
        [
            pytest.param("forge_docs_writer", False, id="writer-remote"),
            pytest.param("forge_docs_writer", True, id="writer-local"),
            pytest.param("forge_docs_reader", False, id="reader-remote"),
            pytest.param("forge_docs_reader", True, id="reader-local"),
        ],
    )
    def test_document_worker_rejects_unresolved_service_bearer(
        self,
        monkeypatch: pytest.MonkeyPatch,
        profile: str,
        local_mode: bool,
    ) -> None:
        config = _worker_config(local_mode=local_mode)
        monkeypatch.setattr(service, "get_config", lambda: config)
        monkeypatch.setattr(
            service,
            "read_credential",
            _local_service_bearer if local_mode else _signed_service_bearer,
        )
        if local_mode:
            monkeypatch.setattr(service, "parse_token_string", _parsed_token(None))
        else:
            monkeypatch.setattr(
                service,
                "resolve_context_token_from_bearer",
                _resolved_token(None),
            )

        open_brain = (
            service.open_brain_for_refresh
            if profile == "forge_docs_writer"
            else service.open_brain_for_docs_read
        )

        async def assert_rejected() -> None:
            async with open_brain():
                pytest.fail("unresolved service authority must not open Brain")

        with pytest.raises(ConfigurationError, match="invalid or expired"):
            asyncio.run(assert_rejected())

    @pytest.mark.parametrize(
        ("expected_profile", "provided_profile", "local_mode"),
        [
            pytest.param(
                expected_profile,
                provided_profile,
                local_mode,
                id=f"{expected_profile}-rejects-{provided_profile}-{mode}",
            )
            for expected_profile, provided_profile in (
                ("forge_docs_writer", "forge_docs_reader"),
                ("forge_docs_reader", "forge_docs_writer"),
            )
            for local_mode, mode in ((False, "remote"), (True, "local"))
        ],
    )
    def test_document_worker_rejects_cross_profile_service_authority(
        self,
        monkeypatch: pytest.MonkeyPatch,
        expected_profile: str,
        provided_profile: str,
        local_mode: bool,
    ) -> None:
        config = _worker_config(local_mode=local_mode)
        token = _documentation_service_token(
            local_mode=local_mode,
            profile=provided_profile,
            expected_profile=expected_profile,
        )
        monkeypatch.setattr(service, "get_config", lambda: config)
        monkeypatch.setattr(
            service,
            "read_credential",
            _local_service_bearer if local_mode else _signed_service_bearer,
        )
        if local_mode:
            monkeypatch.setattr(service, "parse_token_string", _parsed_token(token))
        else:
            monkeypatch.setattr(
                service,
                "resolve_context_token_from_bearer",
                _resolved_token(token),
            )

        open_brain = (
            service.open_brain_for_refresh
            if expected_profile == "forge_docs_writer"
            else service.open_brain_for_docs_read
        )

        async def assert_rejected() -> None:
            async with open_brain():
                pytest.fail("cross-profile service authority must not open Brain")

        with pytest.raises(ConfigurationError, match="exceeds or misses"):
            asyncio.run(assert_rejected())

    @pytest.mark.parametrize(
        ("profile", "local_mode", "violation"),
        [
            pytest.param(profile, local_mode, violation, id=f"{profile}-{mode}-{violation}")
            for profile in ("forge_docs_writer", "forge_docs_reader")
            for local_mode, mode in ((False, "remote"), (True, "local"))
            for violation in ("tenant", "user", "missing-permissions", "broad-permissions")
        ]
        + [
            pytest.param(profile, False, "wrong-project", id=f"{profile}-remote-wrong-project")
            for profile in ("forge_docs_writer", "forge_docs_reader")
        ]
        + [
            pytest.param(profile, True, violation, id=f"{profile}-local-{violation}")
            for profile in ("forge_docs_writer", "forge_docs_reader")
            for violation in ("wrong-platform", "wrong-agent")
        ],
    )
    def test_document_worker_rejects_out_of_policy_service_authority(
        self,
        monkeypatch: pytest.MonkeyPatch,
        profile: str,
        local_mode: bool,
        violation: Literal[
            "tenant",
            "user",
            "missing-permissions",
            "broad-permissions",
            "wrong-project",
            "wrong-platform",
            "wrong-agent",
        ],
    ) -> None:
        config = _worker_config(local_mode=local_mode)
        token = _documentation_service_token(
            local_mode=local_mode,
            profile=profile,
            violation=violation,
        )
        monkeypatch.setattr(service, "get_config", lambda: config)
        monkeypatch.setattr(
            service,
            "read_credential",
            _local_service_bearer if local_mode else _signed_service_bearer,
        )
        if local_mode:
            monkeypatch.setattr(service, "parse_token_string", _parsed_token(token))
        else:
            monkeypatch.setattr(
                service,
                "resolve_context_token_from_bearer",
                _resolved_token(token),
            )

        open_brain = (
            service.open_brain_for_refresh
            if profile == "forge_docs_writer"
            else service.open_brain_for_docs_read
        )

        async def assert_rejected() -> None:
            async with open_brain():
                pytest.fail("out-of-policy service authority must not open Brain")

        with pytest.raises(ConfigurationError, match="exceeds or misses"):
            asyncio.run(assert_rejected())

    @pytest.mark.asyncio
    async def test_shared_docs_reject_user_bound_operator(self) -> None:
        token = ContextToken(
            token_id="local-operator",
            project_binding=PlatformBound(),
            permissions=(),
            allowed_tenants=(),
            user_id="local-operator",
        )
        brain = OperatorBrainClient(
            host="localhost:50051",
            token=token,
            bearer="operator-bearer",
        )

        with pytest.raises(ConfigurationError, match="without user_id"):
            require_system_operator(brain)
