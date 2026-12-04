"""Local operator authorization profile and atomic credential storage tests."""

from __future__ import annotations

import os
import stat
import tempfile
from pathlib import Path
from types import TracebackType

import pytest
from contextunity.core import atomic_io
from contextunity.core.authz import authorize
from contextunity.core.authz.context import VerifiedAuthContext
from contextunity.core.exceptions import ConfigurationError
from contextunity.core.operator_auth import mint_local_operator_token
from contextunity.core.operator_credentials import (
    KIND_LOCAL_PLATFORM_ADMIN,
    CredentialProfile,
    clear_profile,
    load_profile,
    save_profile,
)
from contextunity.core.permissions import Permissions
from contextunity.core.permissions.access import has_introspection_access
from contextunity.core.tokens import PlatformBound


def test_tenant_scoped_operator_can_read_protected_trace_detail() -> None:
    bearer, token, _expires_at = mint_local_operator_token(
        platform_secret="test-platform-secret",
        allowed_tenants=("tenant-a",),
    )
    auth = VerifiedAuthContext.from_token(token, bearer)

    allowed = authorize(auth, tenant_id="tenant-a", permission=Permissions.TRACE_READ)
    other_tenant = authorize(auth, tenant_id="tenant-b", permission=Permissions.TRACE_READ)
    lifecycle = authorize(
        auth,
        tenant_id="tenant-a",
        permission=Permissions.TRACE_ARTIFACT_LIFECYCLE,
    )

    assert token.project_binding == PlatformBound()
    assert token.allowed_tenants == ("tenant-a",)
    assert allowed.allowed
    assert other_tenant.denied
    assert lifecycle.denied
    assert not has_introspection_access(token.permissions, "sample_project")


def test_platform_operator_can_introspect_router_registrations() -> None:
    bearer, token, _expires_at = mint_local_operator_token(
        platform_secret="test-platform-secret",
    )
    auth = VerifiedAuthContext.from_token(token, bearer)
    decision = authorize(
        auth,
        tenant_id="tenant-a",
        permission=Permissions.ROUTER_INTROSPECT,
    )

    assert token.project_binding == PlatformBound()
    assert token.allowed_tenants == ()
    assert decision.allowed
    assert has_introspection_access(token.permissions, "sample_project")


@pytest.mark.parametrize(
    ("allowed_tenants", "permissions"),
    [
        pytest.param(
            None,
            {
                "admin:all",
                "admin:read",
                "brain:read",
                "brain:write",
                "brain:embed",
                "docs:read",
                "docs:write",
                "trace:read",
                "trace:artifacts:read",
                "memory:read",
                "router:introspect",
            },
            id="platform-admin",
        ),
        pytest.param(
            ("tenant-a",),
            {"admin:read", "brain:read", "trace:read", "trace:artifacts:read", "memory:read"},
            id="tenant-scoped",
        ),
    ],
)
def test_local_operator_mint_grants_exactly_the_documented_permissions(
    allowed_tenants: tuple[str, ...] | None,
    permissions: set[str],
) -> None:
    """Neither local profile carries Router execution authority: it is project-bound (ADR-0017)."""
    _bearer, token, _expires_at = mint_local_operator_token(
        platform_secret="test-platform-secret",
        allowed_tenants=allowed_tenants,
    )

    assert set(token.permissions) == permissions
    assert token.project_binding == PlatformBound()
    assert not token.has_permission(Permissions.ROUTER_EXECUTE)
    assert not token.has_permission(Permissions.ROUTER_EXECUTE_TOOL)


def _sample_profile(token: str) -> CredentialProfile:
    return CredentialProfile(
        token=token,
        kind=KIND_LOCAL_PLATFORM_ADMIN,
        brain_url="http://127.0.0.1:50051",
        minted_at="2026-01-01T00:00:00Z",
        exp_unix=1800000000.0,
    )


def test_atomic_writer_sets_owner_only_mode_before_writing_and_refuses_symlinks(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    events: list[str] = []
    real_chmod = os.chmod
    real_ntf = tempfile.NamedTemporaryFile

    def recording_chmod(path: str | os.PathLike[str], mode: int) -> None:
        events.append(f"chmod:{oct(mode)}")
        real_chmod(path, mode)

    class _WrappedTemp:
        def __init__(
            self,
            *,
            mode: str = "wb",
            dir: Path | str | None = None,
            prefix: str | None = None,
            delete: bool = False,
        ) -> None:
            del mode
            self._inner = real_ntf(mode="wb", dir=dir, prefix=prefix, delete=delete)

        def __enter__(self) -> _WrappedTemp:
            self._inner.__enter__()
            return self

        def __exit__(
            self,
            exc_type: type[BaseException] | None,
            exc_val: BaseException | None,
            exc_tb: TracebackType | None,
        ) -> None:
            self._inner.__exit__(exc_type, exc_val, exc_tb)

        @property
        def name(self) -> str:
            return str(self._inner.name)

        def fileno(self) -> int:
            return self._inner.fileno()

        def write(self, data: bytes) -> int:
            events.append("write")
            return self._inner.write(data)

        def flush(self) -> None:
            self._inner.flush()

    monkeypatch.setattr(atomic_io.os, "chmod", recording_chmod)
    monkeypatch.setattr(atomic_io.tempfile, "NamedTemporaryFile", _WrappedTemp)

    target = tmp_path / "secret.json"
    atomic_io.write_atomic_text(target, '{"ok": true}\n')

    assert events == ["chmod:0o600", "write"]
    assert stat.S_IMODE(target.stat().st_mode) == 0o600
    assert [p.name for p in tmp_path.iterdir()] == ["secret.json"]

    symlink_target = tmp_path / "link.json"
    symlink_target.symlink_to(target)
    with pytest.raises(ConfigurationError, match="symlink"):
        atomic_io.write_atomic_text(symlink_target, "bad")


def test_save_and_clear_profile_write_atomically_with_mode_0600(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    creds_path = tmp_path / "credentials.json"
    monkeypatch.setenv("CU_OPERATOR_CREDENTIALS", str(creds_path))

    save_profile("local", _sample_profile("tok-local"))
    save_profile("remote", _sample_profile("tok-remote"))

    assert stat.S_IMODE(creds_path.stat().st_mode) == 0o600
    assert [p.name for p in tmp_path.iterdir()] == ["credentials.json"]
    original_bytes = creds_path.read_bytes()

    def failing_replace(_src: Path, _dst: Path) -> None:
        raise OSError("simulated crash during os.replace")

    monkeypatch.setattr(atomic_io.os, "replace", failing_replace)
    with pytest.raises(OSError, match="simulated crash"):
        save_profile("local", _sample_profile("tok-new"))

    assert creds_path.read_bytes() == original_bytes
    assert [p.name for p in tmp_path.iterdir()] == ["credentials.json"]

    monkeypatch.undo()
    monkeypatch.setenv("CU_OPERATOR_CREDENTIALS", str(creds_path))
    assert clear_profile("remote") is True
    assert stat.S_IMODE(creds_path.stat().st_mode) == 0o600
    assert load_profile("local") is not None
    assert load_profile("remote") is None
    assert [p.name for p in tmp_path.iterdir()] == ["credentials.json"]
