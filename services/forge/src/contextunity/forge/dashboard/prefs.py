"""Grid column-preset persistence for Forge (Starlette POST)."""

from __future__ import annotations

import json
from typing import TypedDict

from contextunity.core.types import is_object_list
from grid_view_spec.types.host import GridPrefs
from grid_view_spec.types.json import JsonObject
from grid_view_spec.types.wire import is_wire_mapping
from starlette.requests import Request
from starlette.responses import JSONResponse

from contextunity.forge.dashboard.host import ForgeGridViewHost
from contextunity.forge.dashboard.jinja_env import make_jinja_env
from contextunity.forge.dashboard.json_convert import to_json_value


class _GridSettingsPayload(TypedDict, total=False):
    grid_id: str
    colPresets: JsonObject
    searches: list[str | int | float | bool | None]


def _parse_prefs_payload(body: bytes) -> _GridSettingsPayload | None:
    try:
        raw = json.loads(body)
    except json.JSONDecodeError:
        return None
    if not is_wire_mapping(raw):
        return None
    payload: _GridSettingsPayload = {}
    grid_id = raw.get("grid_id")
    if isinstance(grid_id, str):
        payload["grid_id"] = grid_id
    if "colPresets" in raw:
        col_presets = raw["colPresets"]
        if not is_wire_mapping(col_presets):
            return None
        payload["colPresets"] = {str(k): to_json_value(v) for k, v in col_presets.items()}
    if "searches" in raw:
        searches = raw["searches"]
        if not is_object_list(searches):
            return None
        typed_searches: list[str | int | float | bool | None] = []
        for entry in searches:
            if not isinstance(entry, (str, int, float, bool)) and entry is not None:
                return None
            typed_searches.append(entry)
        payload["searches"] = typed_searches
    return payload


def _prefs_from_payload(data: _GridSettingsPayload) -> GridPrefs:
    col_presets: JsonObject = dict(data.get("colPresets") or {})
    searches_raw = data.get("searches") or []
    searches = tuple(searches_raw)
    return GridPrefs(col_presets=col_presets, searches=searches)


async def save_grid_prefs(request: Request) -> JSONResponse:
    """POST /grid/preferences/ — persist named column presets (SqlitePrefs)."""
    data = _parse_prefs_payload(await request.body())
    if data is None:
        return JSONResponse({"status": "error", "message": "Invalid JSON"}, status_code=400)
    grid_id = data.get("grid_id")
    if not grid_id:
        return JSONResponse(
            {"status": "error", "message": "Missing grid_id parameter"},
            status_code=400,
        )
    host = ForgeGridViewHost(request, jinja_env=make_jinja_env())
    subject_id = host.current_subject_id()
    if subject_id is None:
        return JSONResponse({"status": "error", "message": "Unauthorized"}, status_code=401)
    host.save_grid_prefs(subject_id, grid_id, _prefs_from_payload(data))
    return JSONResponse({"status": "ok"})


__all__ = ["save_grid_prefs"]
