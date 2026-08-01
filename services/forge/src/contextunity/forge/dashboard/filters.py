"""Jinja2 template filters for Forge dashboards.

Ported from the Django ``view`` service (``brain_filters.py``) with the Django
dependency removed. Registered on the Jinja2 environment in ``routes.py``.
"""

from __future__ import annotations

import json
from datetime import datetime

from contextunity.core.types import is_json_dict, is_object_list
from markupsafe import Markup, escape


def human_date(value: object) -> str:
    """Format an ISO date/datetime as ``'14 Feb 2026, 17:59:01.945'``."""
    if not value:
        return "—"
    if isinstance(value, str):
        try:
            dt = datetime.fromisoformat(value)
        except (ValueError, TypeError):
            return value
    elif isinstance(value, datetime):
        dt = value
    else:
        return str(value)
    ms = dt.microsecond // 1000
    return dt.strftime(f"%d %b %Y, %H:%M:%S.{ms:03d}")


def eq(value: object, arg: object) -> bool:
    """Safe string equality for templates (Django ``eq`` filter compat)."""
    return str(value) == str(arg)


def truncate_id(value: object, length: int = 12) -> str:
    """Truncate a UUID-like string to ``length`` chars + ellipsis."""
    s = str(value)
    if len(s) > length:
        return s[:length] + "…"
    return s


def floatformat(value: object, digits: int = 2) -> str:
    """Format a number with fixed decimal places (Django ``floatformat`` compat)."""
    if value is None or value is False or value == "":
        return "—"
    if isinstance(value, bool):
        return str(value)
    if isinstance(value, (int, float)):
        return f"{float(value):.{digits}f}"
    if isinstance(value, str):
        try:
            return f"{float(value):.{digits}f}"
        except ValueError:
            return value
    return str(value)


def format_fixed(value: object, digits: int = 6) -> str:
    """Format a float for cost display (Django ``stringformat:".Nf"`` compat)."""
    return floatformat(value, digits)


def truncatechars(value: object, max_length: int = 300) -> str:
    """Truncate a string to ``max_length`` chars (Django ``truncatechars`` compat)."""
    if value is None:
        return ""
    s = str(value)
    if len(s) <= max_length:
        return s
    return s[: max(0, max_length - 1)] + "…"


def pprint_json(value: object) -> str:
    """Format a dict or list as indented JSON."""
    if is_json_dict(value) or is_object_list(value):
        try:
            return json.dumps(value, indent=2, ensure_ascii=False, default=str)
        except (TypeError, ValueError):
            return str(value)
    return str(value)


def json_script_payload(value: object) -> str:
    """Serialize JSON safely for embedding in a ``<script>`` element."""
    return (
        json.dumps(value, ensure_ascii=False, default=str)
        .replace("&", "\\u0026")
        .replace("<", "\\u003c")
        .replace(">", "\\u003e")
    )


def json_script(value: object, element_id: str) -> Markup:
    """Emit a ``<script type=\"application/json\">`` tag (Django ``json_script`` compat)."""
    safe_id = escape(element_id)
    return Markup(
        f'<script type="application/json" id="{safe_id}">{json_script_payload(value)}</script>'
    )


def format_ms(value: object) -> str:
    """Format milliseconds as a human duration (``42616 → '42.6s'``, ``7 → '7ms'``)."""
    if value is None or value is False or value == "":
        return "—"
    if isinstance(value, bool):
        return "—"
    if isinstance(value, int):
        ms = value
    elif isinstance(value, float):
        ms = int(value)
    elif isinstance(value, str):
        try:
            ms = int(value)
        except ValueError:
            return "—"
    else:
        return "—"
    if ms < 1000:
        return f"{ms}ms"
    if ms < 60000:
        return f"{ms / 1000:.1f}s"
    minutes = ms // 60000
    seconds = (ms % 60000) / 1000
    return f"{minutes}m {seconds:.1f}s"


FILTERS = {
    "eq": eq,
    "human_date": human_date,
    "format_ms": format_ms,
    "truncate_id": truncate_id,
    "floatformat": floatformat,
    "format_fixed": format_fixed,
    "truncatechars": truncatechars,
    "pprint_json": pprint_json,
    "json_script": json_script,
}

__all__ = [
    "FILTERS",
    "eq",
    "human_date",
    "format_ms",
    "truncate_id",
    "floatformat",
    "format_fixed",
    "truncatechars",
    "pprint_json",
    "json_script",
]
