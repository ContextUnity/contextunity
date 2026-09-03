"""Typed construction data for documentation-job composition tests."""

from pathlib import Path

from contextunity.core.types import JsonDict, JsonValue

from contextunity.forge.config import ForgeConfig
from contextunity.forge.documentation.sources import DiscoveredDoc
from contextunity.forge.workspace.identity import LocalWorkspace


def documentation_workspace(tmp_path: Path) -> LocalWorkspace:
    """Create an admitted local workspace with a private cache directory."""
    cache = tmp_path / "workspace-1"
    cache.mkdir()
    cache.chmod(0o700)
    marker = cache / ".workspace-instance"
    marker.write_text("fixture-instance", encoding="utf-8")
    marker.chmod(0o600)
    return LocalWorkspace(
        root=tmp_path,
        workspace_root=tmp_path,
        cache_dir=cache,
        workspace_id="workspace-1",
        instance_token="fixture-instance",
    )


def documentation_config(workspace_root: Path, *, brain_tenant: str = "_doc") -> ForgeConfig:
    """Build the real typed config shape consumed by documentation jobs."""
    return ForgeConfig(
        monorepo_root=str(workspace_root),
        brain_tenant=brain_tenant,
        librarian_max_file_bytes=1024,
    )


def documentation_source(
    *,
    rel_path: str,
    path: Path,
    service: str,
    source_group: str | None = None,
) -> DiscoveredDoc:
    """Build one complete source-discovery record."""
    return {
        "rel_path": rel_path,
        "path": str(path),
        "service": service,
        "source_group": source_group or service,
    }


def documentation_refresh_payload(
    *,
    service: str | None,
    force: bool,
    paths: list[str] | None,
    deleted_source_paths: list[str],
) -> JsonDict:
    """Build an L2 JSON payload without invariant list widening."""
    json_paths: list[JsonValue] | None = None
    if paths is not None:
        json_paths = [path for path in paths]
    json_deleted_source_paths: list[JsonValue] = [path for path in deleted_source_paths]
    return {
        "service": service,
        "force": force,
        "paths": json_paths,
        "deleted_source_paths": json_deleted_source_paths,
    }
