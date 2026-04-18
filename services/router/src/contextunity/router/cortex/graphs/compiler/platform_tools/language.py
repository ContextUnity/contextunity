"""Language Tool — local text quality tools for compiled graph nodes.

Registers language_tool into PlatformToolRegistry.
No gRPC, no token scope — this is a local utility tool.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any, Literal

if TYPE_CHECKING:
    from contextunity.router.cortex.graphs.compiler.platform_registry import (
        PlatformToolRegistry,
    )

from contextunity.core import get_contextunit_logger
from contextunity.core.exceptions import PlatformServiceError
from pydantic import BaseModel, Field

logger = get_contextunit_logger(__name__)


# ── Config Schema ───────────────────────────────────────────────────


class LanguageToolConfig(BaseModel, frozen=True):
    """Config for language_tool."""

    model_config = {"extra": "forbid"}

    language: Literal["uk", "en", "de", "fr", "es", "pl", "pt", "it", "nl"] = "uk"
    categories: list[str] = Field(default_factory=lambda: ["grammar", "spelling", "typography"])
    max_suggestions: int = Field(default=5, ge=1, le=20)


# ── Executor ────────────────────────────────────────────────────────


async def _language_tool_executor(
    state: dict[str, Any], config: LanguageToolConfig
) -> dict[str, Any]:
    """Check text for grammar, spelling, typography errors.

    Uses LanguageTool API (local or remote). Falls back to
    a no-op result if LanguageTool is unavailable.
    """
    content = state.get("final_output", "")
    if isinstance(content, dict):
        content = str(content)

    try:
        import language_tool_python

        tool = language_tool_python.LanguageToolPublicAPI(config.language)
        matches = tool.check(str(content))

        suggestions = []
        for match in matches[: config.max_suggestions]:
            suggestions.append(
                {
                    "message": match.message,
                    "offset": match.offset,
                    "length": match.errorLength,
                    "replacements": match.replacements[:3],
                    "category": match.category,
                    "rule_id": match.ruleId,
                }
            )
        return {"suggestions": suggestions, "error_count": len(matches)}

    except ImportError:
        logger.warning("language-tool-python not installed; returning empty suggestions")
        return {"suggestions": [], "error_count": 0, "warning": "LanguageTool not available"}
    except Exception:
        logger.warning("LanguageTool check failed on node execution", exc_info=True)
        raise PlatformServiceError(
            message="LanguageTool check unavailable",
            tool_binding="language_tool",
        )


# ── Registration ────────────────────────────────────────────────────


def register_language_tools(registry: "PlatformToolRegistry") -> None:
    """Register language tool into a PlatformToolRegistry."""
    registry.register(
        "language_tool",
        _language_tool_executor,
        LanguageToolConfig,
        ["router:execute"],  # Self-hosted but still requires scope enforcement
    )


__all__ = ["register_language_tools", "LanguageToolConfig"]
