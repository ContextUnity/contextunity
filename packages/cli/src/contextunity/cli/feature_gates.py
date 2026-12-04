"""Operator-facing remedy for Brain features that ship disabled."""

from __future__ import annotations

from typing import override

import click
import typer
from contextunity.core.exceptions import PlatformServiceError
from rich.console import Console
from typer.core import TyperGroup

console = Console()

# Brain error code -> (feature, brain.yml key, environment variable). Both sources
# are read by ``contextunity.brain.core.config.main.load_config``.
BRAIN_FEATURE_GATES: dict[str, tuple[str, str, str]] = {
    "BRAIN_SYNAPSES_DISABLED": ("BrainSynapse memory", "synapses.enabled", "CU_BRAIN_SYNAPSES_ENABLED"),
    "BRAIN_UDB_DISABLED": ("UniversalDebugBus", "udb.enabled", "CU_BRAIN_UDB_ENABLED"),
}


class FeatureGateGroup(TyperGroup):
    """Command group that turns a disabled Brain feature into a remedy and exit code 1.

    Only a ``PlatformServiceError`` whose upstream code names a known Brain
    feature gate is rendered; every other failure propagates unchanged.
    """

    @override
    def invoke(self, ctx: click.Context) -> object:
        try:
            return super().invoke(ctx)
        except PlatformServiceError as exc:
            gate = BRAIN_FEATURE_GATES.get(str(exc.details.get("upstream_error_code") or ""))
            if gate is None:
                raise
            feature, yaml_key, env_var = gate
            console.print(f"[red]✗ {feature} is disabled on this Brain (off by default).[/red]", soft_wrap=True)
            console.print(
                f"  Set `{yaml_key}: true` in brain.yml under CU_CONFIG_DIR, or export {env_var}=true, "
                + "then restart Brain (`contextunity local up`).",
                soft_wrap=True,
            )
            raise typer.Exit(1) from exc


__all__ = ["BRAIN_FEATURE_GATES", "FeatureGateGroup"]
