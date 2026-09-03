from __future__ import annotations

import asyncio
import json
import os
import subprocess
import sys
from pathlib import Path
from typing import Awaitable, Callable

from contextunity.core.types import JsonObject, is_json_dict

from contextunity.forge.jobs.contracts import ClaimedJob
from contextunity.forge.workspace.code_map import code_map_publication
from contextunity.forge.workspace.identity import LocalWorkspace


def _required_string(request: JsonObject, field: str) -> str:
    value = request.get(field)
    if not isinstance(value, str):
        raise ValueError(f"crash scenario request field {field} must be a string")
    return value


def _required_int(request: JsonObject, field: str) -> int:
    value = request.get(field)
    if not isinstance(value, int) or isinstance(value, bool):
        raise ValueError(f"crash scenario request field {field} must be an integer")
    return value


def _claimed_job(value: JsonObject) -> ClaimedJob:
    payload = value.get("payload")
    if not is_json_dict(payload):
        raise ValueError("crash scenario claim payload must be a JSON object")
    plan_digest = value.get("plan_digest")
    if plan_digest is not None and not isinstance(plan_digest, str):
        raise ValueError("crash scenario claim plan_digest must be a string or null")
    return {
        "job_id": _required_string(value, "job_id"),
        "workspace_id": _required_string(value, "workspace_id"),
        "kind": _required_string(value, "kind"),
        "resource_key": _required_string(value, "resource_key"),
        "revision": _required_string(value, "revision"),
        "sequence": _required_int(value, "sequence"),
        "payload": payload,
        "attempt": _required_int(value, "attempt"),
        "max_attempts": _required_int(value, "max_attempts"),
        "plan_digest": plan_digest,
        "items_total": _required_int(value, "items_total"),
        "items_completed": _required_int(value, "items_completed"),
        "items_failed": _required_int(value, "items_failed"),
        "lease_epoch": _required_int(value, "lease_epoch"),
        "lease_owner": _required_string(value, "lease_owner"),
    }


async def run_code_map_handler(
    handler: Callable[[ClaimedJob], Awaitable[None]], claim: ClaimedJob
) -> None:
    await handler(claim)


def run_code_map_crash_scenario(request_path: Path) -> None:
    """Run a real publication crash from a fresh interpreter."""
    request = json.loads(request_path.read_text(encoding="utf-8"))
    if not is_json_dict(request):
        raise ValueError("crash scenario request must be a JSON object")
    database = Path(_required_string(request, "database"))
    claim_value = request.get("claim")
    if not is_json_dict(claim_value):
        raise ValueError("crash scenario request claim must be a JSON object")
    claim = _claimed_job(claim_value)
    mode = _required_string(request, "mode")

    from contextunity.forge.jobs.contracts import CODE_MAP_REFRESH_KIND
    from contextunity.forge.jobs.registry import ForgeJobRegistry
    from contextunity.forge.jobs.repository import ForgeJobRepository
    from contextunity.forge.workspace.code_map import refresh_job

    if mode == "after-replace":
        source = Path(_required_string(request, "source"))
        target = Path(_required_string(request, "target"))
        repository = ForgeJobRepository(database)

        def effect() -> None:
            source.replace(target)
            os._exit(91)

        repository.complete_with_fenced_effect(
            claim,
            result_code="rebuilt",
            effect=effect,
            rollback=lambda: None,
        )
        raise AssertionError("crash scenario unexpectedly completed")

    root = Path(_required_string(request, "root"))
    cache = Path(_required_string(request, "cache"))
    published_target = Path(_required_string(request, "target"))
    workspace_id = _required_string(request, "workspace_id")
    repository = ForgeJobRepository(database)
    workspace = LocalWorkspace(root, root, cache, workspace_id)
    refresh_job.require_local_mcp_write_contract = lambda: None
    registry = ForgeJobRegistry()

    if mode == "before-replace":
        import signal

        original_replace = Path.replace

        def kill_before_replace(self: Path, target: str | os.PathLike[str]) -> Path:
            if self.name.startswith(".code-map.") and Path(target) == published_target:
                os.kill(os.getpid(), signal.SIGKILL)
            return original_replace(self, target)

        Path.replace = kill_before_replace
    elif mode == "after-publish-directory-sync":
        original_sync_directory = code_map_publication.fsync_directory
        sync_count = 0

        def exit_after_published_namespace(path: Path) -> None:
            nonlocal sync_count
            original_sync_directory(path)
            sync_count += 1
            if sync_count == 2:
                os._exit(92)

        code_map_publication.fsync_directory = exit_after_published_namespace
    else:
        raise ValueError(f"unknown crash scenario: {mode}")

    refresh_job.register_code_map_refresh_job(registry, repository, workspace)
    handler = registry.resolve(CODE_MAP_REFRESH_KIND)
    assert handler is not None
    asyncio.run(run_code_map_handler(handler, claim))
    raise AssertionError("crash scenario unexpectedly completed")


def run_code_map_crash_subprocess(request_path: Path) -> subprocess.CompletedProcess[str]:
    """Dispatch an isolated crash scenario without inheriting pytest threads."""
    return subprocess.run(
        [sys.executable, __file__, "--code-map-crash-scenario", str(request_path)],
        check=False,
        capture_output=True,
        text=True,
        timeout=10,
    )


if __name__ == "__main__":
    if len(sys.argv) == 3 and sys.argv[1] == "--code-map-crash-scenario":
        run_code_map_crash_scenario(Path(sys.argv[2]))
    raise SystemExit("expected --code-map-crash-scenario REQUEST_PATH")
