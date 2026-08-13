"""Closed ergonomic shorthand compiler for bounded ast-grep searches."""
# pyright: reportPrivateUsage=false

from __future__ import annotations

from .constants import _MAX_SNIPPET_CHARS, _MAX_SNIPPET_LINES
from .exceptions import LocalEvidenceInvalidArgumentError


def _is_identifier_part(value: str) -> bool:
    if not value or not (value[0].isascii() and (value[0].isalpha() or value[0] in "_$")):
        return False
    return all(
        character.isascii() and (character.isalnum() or character in "_$") for character in value
    )


def _is_dotted_identifier(value: str) -> bool:
    return all(_is_identifier_part(part) for part in value.split("."))


def match_text_preview(text: str) -> tuple[str, bool]:
    """Return a bounded preview containing only complete source lines."""
    lines = text.splitlines()
    if len(lines) <= _MAX_SNIPPET_LINES and len(text) <= _MAX_SNIPPET_CHARS:
        return text, False
    budget = _MAX_SNIPPET_CHARS - len("\n…")
    preview_lines: list[str] = []
    consumed = 0
    for line in lines[:_MAX_SNIPPET_LINES]:
        added = len(line) + (1 if preview_lines else 0)
        if consumed + added > budget:
            break
        preview_lines.append(line)
        consumed += added
    preview = "\n".join(preview_lines)
    return f"{preview}\n…" if preview else "…", True


def structural_pattern(
    pattern: str | None,
    language: str,
    construct: str | None,
    name: str | None,
) -> str:
    """Resolve raw pattern or one closed ergonomic construct shorthand."""
    if pattern is not None and construct is not None:
        raise LocalEvidenceInvalidArgumentError("Use either pattern or construct, not both")
    if pattern is not None:
        if name is not None:
            raise LocalEvidenceInvalidArgumentError("name is only valid with construct")
        return pattern
    if construct is None or name is None:
        raise LocalEvidenceInvalidArgumentError(
            "AST search requires pattern or construct with name"
        )
    if not _is_dotted_identifier(name):
        raise LocalEvidenceInvalidArgumentError("construct name must be a dotted identifier")
    if construct == "call":
        return f"{name}($$$ARGS)"
    if construct == "function":
        if "." in name:
            raise LocalEvidenceInvalidArgumentError("function construct requires a simple name")
        return f"def {name}" if language == "python" else f"function {name}"
    if construct == "class":
        if "." in name:
            raise LocalEvidenceInvalidArgumentError("class construct requires a simple name")
        return f"class {name}"
    raise LocalEvidenceInvalidArgumentError("Unsupported AST search construct")


__all__ = ["match_text_preview", "structural_pattern"]
