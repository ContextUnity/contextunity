"""Framework-neutral project preparation shared by embedded SDK integrations."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from threading import Thread
from typing import Protocol

from contextunity.core.config import get_core_config
from contextunity.core.config.env import get_env
from contextunity.core.exceptions import ConfigurationError
from contextunity.core.manifest import ContextUnityProject
from contextunity.core.sdk.types import PromptMap, ToolHandler

from ..client import ProjectRuntime
from .manifest import load_manifest


@dataclass(frozen=True, slots=True)
class PreparedProject:
    """Validated project identity and transport settings resolved from a manifest."""

    manifest_path: str
    project_id: str
    router_url: str


class _PathResolver(Protocol):
    def __call__(self, hint: str = "") -> str: ...


class _PromptMapBuilder(Protocol):
    def __call__(self, prompts: PromptMap | None, manifest_path: str) -> PromptMap | None: ...


class _RegisterAndStart(Protocol):
    def __call__(
        self,
        *,
        prompt_map: PromptMap | None = None,
        tool_handler: ToolHandler | None = None,
        background: bool = True,
        start_executor: bool = True,
        manifest_path: str = "",
        project_runtime: ProjectRuntime | None = None,
    ) -> Thread | None: ...


class _RuntimeFactory(Protocol):
    def __call__(self, manifest_path: str) -> ProjectRuntime: ...


def resolve_manifest_path(
    *,
    base_dir: str | Path | None,
    manifest_path: str = "",
) -> Path:
    """Resolve an explicit manifest, configured environment path, or host base directory.

    Args:
        base_dir: Host framework project root used when no manifest path is configured.
        manifest_path: Explicit override for callers that already own the path.

    Returns:
        The normalized manifest path.

    Raises:
        ConfigurationError: If neither a manifest path nor a host base directory is available.
    """
    explicit_path = manifest_path.strip()
    environment_path = (get_env("CU_MANIFEST_PATH", "") or "").strip()
    selected_path = explicit_path or environment_path

    if selected_path:
        return Path(selected_path).expanduser().resolve()
    if base_dir is None:
        raise ConfigurationError("A host BASE_DIR or CU_MANIFEST_PATH is required to locate the project manifest")
    return (Path(base_dir).expanduser() / "contextunity.project.yaml").resolve()


def prepare_project(
    *,
    base_dir: str | Path | None,
    manifest_path: str = "",
) -> PreparedProject:
    """Load the manifest and return its canonical project identity and Router endpoint.

    Args:
        base_dir: Host framework project root used when no path is configured.
        manifest_path: Optional explicit manifest path.

    Returns:
        Validated project identity and the configured Router endpoint.

    Raises:
        ConfigurationError: If the manifest cannot be loaded or validated.
    """
    resolved_path = resolve_manifest_path(base_dir=base_dir, manifest_path=manifest_path)
    raw_manifest = load_manifest(str(resolved_path))
    if raw_manifest is None:
        raise ConfigurationError(f"Failed to load manifest at {resolved_path}")

    try:
        project = ContextUnityProject.model_validate(raw_manifest)
    except Exception as exc:
        raise ConfigurationError(f"Invalid ContextUnity manifest at {resolved_path}: {exc}") from exc

    if not project.project.id:
        raise ConfigurationError(f"Manifest at {resolved_path} has no canonical project id")

    return PreparedProject(
        manifest_path=str(resolved_path),
        project_id=project.project.id,
        router_url=get_core_config().router_url,
    )


def bootstrap_django_compat(
    *,
    prompts: PromptMap | None,
    manifest_path: str,
    start_executor: bool,
    background: bool,
    resolve_path: _PathResolver,
    build_prompt_map: _PromptMapBuilder,
    register_and_start: _RegisterAndStart,
    runtime_factory: _RuntimeFactory | None = None,
) -> None:
    """Run the legacy Django registration flow through the shared preparation seam.

    The callbacks keep the compatibility wrapper's public resolution and test seams
    stable while Core owns the framework-neutral bootstrap sequence.
    """
    resolved_path = resolve_path(manifest_path)
    prompt_map = build_prompt_map(prompts, resolved_path)
    factory = runtime_factory
    if factory is None:

        def create_runtime(manifest_path: str) -> ProjectRuntime:
            from contextunity.core.sdk.client import get_project_runtime

            prepared = prepare_project(base_dir=None, manifest_path=manifest_path)
            runtime = get_project_runtime(
                manifest_path=prepared.manifest_path,
                project_id=prepared.project_id,
                router_url=prepared.router_url,
            )
            runtime.initialize()
            return runtime

        factory = create_runtime
    project_runtime = factory(resolved_path)

    from contextunity.core.sdk.tools import ToolRegistry

    tool_handler = ToolRegistry.build_handler() if start_executor else None
    _ = register_and_start(
        manifest_path=resolved_path,
        prompt_map=prompt_map,
        tool_handler=tool_handler,
        background=background,
        start_executor=start_executor,
        project_runtime=project_runtime,
    )


__all__ = ["PreparedProject", "bootstrap_django_compat", "prepare_project", "resolve_manifest_path"]
