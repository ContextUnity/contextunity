"""CLI formatting helpers and standalone host CLI wrapper for Django federated tools."""

from __future__ import annotations

import json
import os
import stat
import sys
from collections.abc import Mapping, Sequence
from io import StringIO, TextIOBase
from pathlib import Path
from typing import Protocol, TextIO, runtime_checkable

from contextunity.core.config.env import get_env
from contextunity.core.types import is_object_dict, is_object_iterable

import django
from django.apps import apps as django_apps
from django.core.management import CommandError, call_command

STANDARD_TOOL_SUBCOMMANDS = ("list", "schema", "call", "mcp")
_TABLE_LIST_KEYS = ("rows", "items", "data")
DEFAULT_MAX_ARGUMENTS_BYTES = 1024 * 1024


def _cell_text(value: object) -> str:
    if value is None:
        return ""
    if isinstance(value, str):
        return value
    if isinstance(value, (dict, list)):
        return json.dumps(value, ensure_ascii=False)
    return str(value)


def render_ascii_table(
    rows: Sequence[Mapping[str, object]],
    columns: Sequence[str] | None = None,
) -> str:
    """Render mapping rows as a fixed-width ASCII table, or ``'(no rows)'`` when empty."""
    if not rows:
        return "(no rows)"
    cols = list(columns) if columns is not None else list(dict.fromkeys(k for row in rows for k in row))
    if not cols:
        return "(no rows)"
    matrix = [[_cell_text(row.get(col)) for col in cols] for row in rows]
    widths = [max(len(col), *(len(row[i]) for row in matrix)) for i, col in enumerate(cols)]
    header = " | ".join(col.ljust(widths[i]) for i, col in enumerate(cols))
    divider = "-+-".join("-" * width for width in widths)
    body = [" | ".join(cell.ljust(widths[i]) for i, cell in enumerate(row)) for row in matrix]
    return "\n".join([header, divider, *body])


def format_envelope_table(envelope: Mapping[str, object]) -> str:
    """Format a tool result envelope as a human-readable ASCII table."""
    if envelope.get("ok") is False and "error" in envelope:
        return f"ERROR: {_cell_text(envelope['error'])}"
    for key in _TABLE_LIST_KEYS:
        candidate: object = envelope.get(key)
        if is_object_dict(candidate):
            return render_ascii_table([candidate])
        if is_object_iterable(candidate) and not isinstance(candidate, (str, bytes)):
            items = list(candidate)
            if not items:
                return "(no rows)"
            dict_rows = [item for item in items if is_object_dict(item)]
            if len(dict_rows) == len(items):
                return render_ascii_table(dict_rows)
    return render_ascii_table([envelope])


def _oversized(max_bytes: int) -> ValueError:
    return ValueError(f"Tool arguments exceed {max_bytes} bytes.")


@runtime_checkable
class _BoundedReader(Protocol):
    def read(self, size: int = ..., /) -> bytes | str: ...


def _read_bounded(stream: _BoundedReader, max_bytes: int) -> bytearray:
    """Read ``stream`` to its end as UTF-8 bytes; raise ``ValueError`` as soon as it exceeds ``max_bytes``."""
    raw = bytearray()
    # A character takes up to 4 bytes, so each read asks for a quarter of the remaining budget
    while piece := stream.read(max(1, (max_bytes + 1 - len(raw)) // 4)):
        raw += piece.encode("utf-8") if isinstance(piece, str) else piece
        if len(raw) > max_bytes:
            raise _oversized(max_bytes)
    return raw


def load_json_arguments(
    *,
    json_text: str | None = None,
    file_path: str | None = None,
    stdin: TextIO | None = None,
    max_bytes: int = DEFAULT_MAX_ARGUMENTS_BYTES,
) -> dict[str, object]:
    """Load and validate a JSON object argument payload from inline text, stdin (``-``), or file.

    Raises ``ValueError`` for a payload over ``max_bytes`` of UTF-8 without reading the rest of it.
    """
    if isinstance(max_bytes, bool) or max_bytes < 1:
        raise ValueError("max_bytes must be at least 1.")
    if json_text is not None and file_path is not None:
        raise ValueError("Provide at most one of --json or --file.")
    if json_text == "-":
        stream = sys.stdin if stdin is None else stdin
        buffer: object = getattr(stream, "buffer", None)  # a pure text stream has none
        source = buffer if not isinstance(buffer, TextIOBase) and isinstance(buffer, _BoundedReader) else stream
        raw = _read_bounded(source, max_bytes)
    elif json_text is not None:
        if len(json_text) > max_bytes:  # refused before any copy of the text
            raise _oversized(max_bytes)
        raw = _read_bounded(StringIO(json_text), max_bytes)
    elif file_path is not None:
        with Path(file_path).open("rb") as file:
            info = os.fstat(file.fileno())
            if stat.S_ISREG(info.st_mode) and info.st_size > max_bytes:
                raise _oversized(max_bytes)
            raw = _read_bounded(file, max_bytes)
    else:
        return {}
    parsed: object = json.loads(raw.decode("utf-8"))
    if not is_object_dict(parsed):
        raise ValueError("Tool arguments must be a JSON object.")
    return parsed


def _bootstrap_django(prog: str, stderr: TextIO) -> int | None:
    if django_apps.ready:
        return None
    if not get_env("DJANGO_SETTINGS_MODULE"):
        _ = stderr.write(f"{prog}: DJANGO_SETTINGS_MODULE must be set.\n")
        return 2
    django.setup()
    return None


def run_django_tools_cli(
    argv: Sequence[str] | None = None,
    *,
    prog: str = "cu-tools",
    management_command: str = "cu_tools",
    extra_subcommands: Mapping[str, tuple[str, ...]] | None = None,
    stdout: TextIO | None = None,
    stderr: TextIO | None = None,
) -> int:
    """Run a standalone host CLI delegating standard tool commands and optional host subcommands."""
    out = sys.stdout if stdout is None else stdout
    err = sys.stderr if stderr is None else stderr
    args = list(sys.argv[1:] if argv is None else argv)
    extras = dict(extra_subcommands) if extra_subcommands is not None else {}
    all_commands = (*STANDARD_TOOL_SUBCOMMANDS, *sorted(extras))
    usage = f"usage: {prog} <{'|'.join(all_commands)}> [args...]\n"
    if not args:
        _ = err.write(usage)
        return 2
    subcommand = args[0]
    if subcommand in ("-h", "--help"):
        _ = out.write(usage)
        return 0
    if subcommand in STANDARD_TOOL_SUBCOMMANDS:
        command_name, command_args = management_command, tuple(args)
    elif subcommand in extras:
        target = extras[subcommand]
        if not target:
            _ = err.write(f"{prog}: extra subcommand {subcommand!r} has no target command.\n")
            return 2
        command_name, command_args = target[0], (*target[1:], *args[1:])
    else:
        _ = err.write(f"{prog}: unknown subcommand {subcommand!r}. Expected one of: {', '.join(all_commands)}\n")
        return 2
    bootstrap_err = _bootstrap_django(prog, err)
    if bootstrap_err is not None:
        return bootstrap_err
    try:
        call_command(command_name, *command_args, stdout=out, stderr=err)
    except CommandError as exc:
        _ = err.write(f"{exc}\n")
        return 1
    except SystemExit as exc:
        if isinstance(exc.code, int):
            return exc.code
        return 0 if exc.code is None else 1
    return 0


__all__ = [
    "DEFAULT_MAX_ARGUMENTS_BYTES",
    "STANDARD_TOOL_SUBCOMMANDS",
    "format_envelope_table",
    "load_json_arguments",
    "render_ascii_table",
    "run_django_tools_cli",
]
