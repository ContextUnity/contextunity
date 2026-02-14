"""Custom template filters for Brain data display."""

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
