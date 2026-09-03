# pyright: reportPrivateUsage=false
"""Durable Code Map request and bounded query ownership."""

from __future__ import annotations

import uuid
from typing import Annotated, Literal

from contextunity.core.types import JsonDict
from pydantic import Field

from contextunity.forge.jobs.contracts import CODE_MAP_REFRESH_KIND, EnqueueResult
from contextunity.forge.jobs.repository import EnqueuePolicy
from contextunity.forge.jobs.runtime import open_job_repository
from contextunity.forge.mcp.write_contract import require_local_mcp_write_contract
from contextunity.forge.workspace.code_map.refresh_job import desired_code_map_revision

from .code_map_query import query_code_map
from .contracts import (
    CodeMapDiscoveryResponse,
    CodeMapQueryResponse,
    CodeMapRefreshRequest,
)
from .identity import LocalWorkspace
from .runtime import _workspace


def _enqueue_code_map_refresh(
    workspace: LocalWorkspace,
    *,
    force: bool = False,
    bypass_debounce: bool = False,
) -> EnqueueResult:
    """Durably coalesce normal refreshes while giving forced rebuilds unique identity."""
    require_local_mcp_write_contract()
    desired_revision = desired_code_map_revision(workspace.root)
    revision = f"{desired_revision}:force:{uuid.uuid4().hex}" if force else desired_revision
    payload: JsonDict = {"force": True, "desired_revision": desired_revision} if force else {}
    from contextunity.forge.config import get_config

    config = get_config()
    return open_job_repository(workspace).enqueue(
        workspace_id=workspace.workspace_id,
        kind=CODE_MAP_REFRESH_KIND,
        resource_key=workspace.workspace_id,
        revision=revision,
        payload=payload,
        policy=EnqueuePolicy(
            quiet_delay_seconds=config.code_map_refresh_quiet_delay_ms / 1000.0,
            max_delay_seconds=config.code_map_refresh_max_delay_ms / 1000.0,
            bypass_debounce=force or bypass_debounce,
        ),
    )


def code_map_build(
    force: Annotated[
        bool, Field(description="Queue a unique rebuild even when the current revision is indexed.")
    ] = False,
) -> CodeMapRefreshRequest:
    """Durably enqueue a Code Map refresh without building on the request path."""
    require_local_mcp_write_contract()
    workspace = _workspace()
    queued = _enqueue_code_map_refresh(workspace, force=force)
    return CodeMapRefreshRequest(
        job_id=queued["job_id"],
        workspace_id=workspace.workspace_id,
        revision=queued["revision"],
        state=queued["state"],
    )


def code_map_query(
    operation: Annotated[
        Literal[
            "analyze",
            "diff-impact",
            "doctor",
            "discover",
            "explain",
            "impact",
            "inspect",
            "neighbors",
            "overview",
            "path",
            "query",
            "slice",
            "unwired",
        ],
        Field(description="Closed graph operation to execute."),
    ],
    selector: Annotated[
        str | None,
        Field(
            max_length=512,
            json_schema_extra={"maxLength": 512},
            description="Node selector such as rpc:Service.Method, module:name, or file:path.",
        ),
    ] = None,
    selector_to: Annotated[
        str | None,
        Field(
            max_length=512,
            json_schema_extra={"maxLength": 512},
            description="Destination selector; valid only for path queries.",
        ),
    ] = None,
    depth: Annotated[
        int | None, Field(ge=1, le=8, description="Traversal depth from 1 to 8.")
    ] = None,
    limit: Annotated[
        int, Field(ge=1, le=100, description="Maximum coherent graph items; default 80.")
    ] = 80,
    direction: Annotated[
        Literal["both", "in", "out"] | None,
        Field(description="Edge direction; accepted only for neighbors."),
    ] = None,
    view: Annotated[
        Literal["full", "paths-only", "summary"] | None,
        Field(description="Impact response detail; accepted only for impact."),
    ] = None,
    profile: Annotated[
        Literal["runtime", "contract", "security", "config", "tests", "release"] | None,
        Field(
            description="Deterministic risk/ranking lens for diff-impact, explain, impact, or path."
        ),
    ] = None,
    with_rationale: Annotated[
        bool | None,
        Field(description="Add a MemPalace rationale-query hint; accepted only for query."),
    ] = None,
    query_text: Annotated[
        str | None,
        Field(
            min_length=1,
            max_length=512,
            json_schema_extra={"minLength": 1, "maxLength": 512},
            description="Discover query prose.",
        ),
    ] = None,
    match_mode: Annotated[Literal["all", "any"], Field(description="Discover term mode.")] = "all",
    component: Annotated[
        str | None,
        Field(
            min_length=1,
            max_length=256,
            json_schema_extra={"minLength": 1, "maxLength": 256},
            description="Component path filter.",
        ),
    ] = None,
    path_prefix: Annotated[
        str | None,
        Field(
            min_length=1,
            max_length=512,
            json_schema_extra={"minLength": 1, "maxLength": 512},
            description="Source path prefix filter.",
        ),
    ] = None,
    source_class: Annotated[
        Literal["any", "production", "test"] | None,
        Field(description="Discover production/test filter."),
    ] = None,
    cursor: Annotated[
        str | None,
        Field(
            min_length=1,
            max_length=2048,
            json_schema_extra={"maxLength": 2048},
            description="Discover continuation cursor.",
        ),
    ] = None,
    analysis_sql: Annotated[
        str | None,
        Field(
            min_length=1,
            max_length=4096,
            json_schema_extra={"minLength": 1, "maxLength": 4096},
            description="Sandboxed SELECT/WITH query; valid only for analyze.",
        ),
    ] = None,
    mode: Annotated[
        Literal["summary", "candidates", "audit"] | None,
        Field(description="Doctor diagnostic mode; valid only for doctor and defaults to summary."),
    ] = None,
    refresh: Annotated[
        Literal["auto", "force", "never"],
        Field(
            description=(
                "Reuse/rebuild policy. Stale auto/force returns status=pending with a durable "
                "job receipt; never reads the persisted snapshot without enqueueing and may "
                "return stale evidence; doctor never checks source currentness and returns "
                "ready/unchecked when the cache is valid."
            )
        ),
    ] = "auto",
) -> CodeMapQueryResponse:
    """Query the local Code Map through a closed operation contract."""
    response = query_code_map(
        _workspace(),
        operation=operation,
        selector=selector,
        selector_to=selector_to,
        depth=depth,
        limit=limit,
        direction=direction,
        view=view,
        profile=profile,
        with_rationale=with_rationale,
        query_text=query_text,
        match_mode=match_mode,
        component=component,
        path_prefix=path_prefix,
        source_class=source_class,
        cursor=cursor,
        analysis_sql=analysis_sql,
        mode=mode,
        refresh=refresh,
        enqueue_refresh=_enqueue_code_map_refresh,
    )
    if operation == "discover" and response.result_available:
        closed = CodeMapDiscoveryResponse.model_validate(response.result)
        return response.model_copy(update={"result": closed.model_dump(mode="json")})
    return response
