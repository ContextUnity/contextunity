"""SQL syntax validation platform tool."""

from __future__ import annotations

from typing import ClassVar

from pydantic import BaseModel, ConfigDict

from contextunity.router.cortex.compiler.platform_tools.helpers.sql import validate_sql_syntax
from contextunity.router.cortex.compiler.state_routing import read_state_str
from contextunity.router.cortex.types import GraphState, StateUpdate


class SqlValidateConfig(BaseModel, frozen=True):
    """Platform tool config for registry validation."""

    model_config: ClassVar[ConfigDict] = ConfigDict(extra="forbid")


async def validate_sql(state: GraphState) -> StateUpdate:
    """Validate SQL syntax without executing it."""
    sql = read_state_str(state, "sql", default="") or ""
    if not sql.strip():
        return {"valid": False, "error": "No SQL to validate"}

    error = validate_sql_syntax(sql)
    if error:
        return {"valid": False, "error": error}
    return {"valid": True, "error": ""}


__all__ = ["SqlValidateConfig", "validate_sql"]
