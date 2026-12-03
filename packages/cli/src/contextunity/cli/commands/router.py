"""Router planning and manifest validation commands."""

from __future__ import annotations

from pathlib import Path
from typing import Annotated

import typer
from contextunity.core.manifest.models import ContextUnityProject
from contextunity.core.parsing import json_dumps, yaml_load
from contextunity.router.conductor import load_model_catalog
from rich.console import Console

router_app = typer.Typer(name="router", help="Validate Router configuration and model policy.", no_args_is_help=True)
model_pool_app = typer.Typer(name="model-pool", help="Inspect the operator model catalog.", no_args_is_help=True)
router_app.add_typer(model_pool_app, name="model-pool")
console = Console()


@router_app.command("validate")
def validate(
    manifest: Annotated[Path, typer.Option("--manifest", exists=True, dir_okay=False)],
    as_json: Annotated[bool, typer.Option("--json")] = False,
) -> None:
    """Validate a project manifest against the current v1alpha10 contract (v1alpha8 is still accepted)."""
    try:
        with manifest.open("r", encoding="utf-8") as handle:
            raw = yaml_load(handle)
        project = ContextUnityProject.model_validate(raw)
    except Exception as exc:
        payload = {"valid": False, "manifest": str(manifest), "error": str(exc)}
        if as_json:
            console.print(json_dumps(payload, indent=2))
        else:
            console.print(f"Manifest invalid: {exc}")
        raise typer.Exit(1) from exc
    payload = {"valid": True, "manifest": str(manifest), "project_id": project.project.id}
    console.print(json_dumps(payload, indent=2) if as_json else f"Manifest valid: {project.project.id}")


@model_pool_app.command("list")
def list_models(
    catalog: Annotated[Path, typer.Option("--catalog", exists=True, dir_okay=False)],
    as_json: Annotated[bool, typer.Option("--json")] = False,
) -> None:
    """List the bounded, operator-approved model catalog."""
    try:
        entries = load_model_catalog(catalog, use_cache=False)
    except Exception as exc:
        console.print(f"Model catalog invalid: {exc}")
        raise typer.Exit(1) from exc
    rows = [
        {
            "model_id": entry.model_id,
            "provider": entry.provider,
            "latency_class": entry.latency_class,
            "quality_floor": entry.quality_floor,
            "allowed_tenants": sorted(entry.allowed_tenants),
        }
        for entry in entries
    ]
    if as_json:
        console.print(json_dumps({"count": len(rows), "models": rows}, indent=2))
    else:
        for row in rows:
            console.print(f"{row['model_id']}\t{row['provider']}\t{row['latency_class']}")


__all__ = ["router_app"]
