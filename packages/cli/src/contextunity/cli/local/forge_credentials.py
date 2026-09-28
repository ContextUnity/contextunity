"""Forge dashboard child-environment composition."""

from __future__ import annotations

import os


def build_forge_env(*, mode: str, env_overrides: dict[str, str]) -> dict[str, str]:
    """Build the local dashboard environment with the stored operator token."""
    env = os.environ.copy()
    env.update(env_overrides)

    from contextunity.core.operator_credentials import load_profile_token

    if bearer := (load_profile_token() or "").strip():
        env["CU_FORGE_BOOTSTRAP_BEARER"] = bearer
    env["CU_EMBEDDED"] = "0" if mode == "subprocess" else "1"
    return env


def build_forge_subprocess_env() -> dict[str, str]:
    """Build the restart environment for the local Forge dashboard."""
    from contextunity.cli.local.runtime_env import build_runtime_env_overrides

    return build_forge_env(mode="subprocess", env_overrides=build_runtime_env_overrides())
