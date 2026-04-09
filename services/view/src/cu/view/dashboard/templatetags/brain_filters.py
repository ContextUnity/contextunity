"""Custom template filters for Brain data display."""

from datetime import datetime

from django import template

register = template.Library()


@register.filter
def truncate_id(value, length=12):
    """Truncate a string (typically a UUID) to ``length`` chars + ellipsis."""
    s = str(value)
    if len(s) > length:
        return s[:length] + "…"
    return s


@register.filter
def tool_count(tool_calls):
    """Return the count of tool_calls (list or None)."""
    if isinstance(tool_calls, list):
        return len(tool_calls)
    return 0


@register.filter
def human_date(value):
    """Format ISO date as human-readable: '14 Feb 2026, 17:59:01.945'.

    Handles both ISO strings and datetime objects.
    """
    if not value:
        return "—"

    if isinstance(value, str):
        # Parse ISO format: "2026-02-14T17:59:01.945976+00:00"
        try:
            dt = datetime.fromisoformat(value)
        except (ValueError, TypeError):
            return value
    elif isinstance(value, datetime):
        dt = value
    else:
        return str(value)

    # Format: 14 Feb 2026, 17:59:01.945
    ms = dt.microsecond // 1000
    return dt.strftime(f"%d %b %Y, %H:%M:%S.{ms:03d}")


@register.filter
def format_ms(value):
    """Format milliseconds as human-readable duration.

    Examples:
        42616 → '42.6s'
        7 → '7ms'
        2102485 → '35m 2.5s'
        0 → '—'
    """
    if not value:
        return "—"
    ms = int(value)
    if ms < 1000:
        return f"{ms}ms"
    if ms < 60000:
        return f"{ms / 1000:.1f}s"
    minutes = ms // 60000
    seconds = (ms % 60000) / 1000
    return f"{minutes}m {seconds:.1f}s"


@register.filter
def eq(value, arg):
    """Safe comparison for templates where formatters remove spaces around ==."""
    return str(value) == str(arg)


@register.filter
def pprint_json(value):
    """Format dictionary or list as JSON string with indentation."""
    import json

    if isinstance(value, (dict, list)):
        try:
            return json.dumps(value, indent=2, ensure_ascii=False)
        except Exception:
            pass
    return str(value)
