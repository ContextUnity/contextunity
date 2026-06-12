"""Jinja2 template filters for Forge dashboards.

Ported from the Django ``view`` service (``brain_filters.py``) with the Django
dependency removed. Registered on the Jinja2 environment in ``routes.py``.
"""

from __future__ import annotations

from datetime import datetime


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


FILTERS = {"human_date": human_date, "format_ms": format_ms}

__all__ = ["FILTERS", "human_date", "format_ms"]
