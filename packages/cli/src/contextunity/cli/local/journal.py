"""Bounded, read-only journal access for an exact local user unit."""

from __future__ import annotations

import asyncio
import re

_MAX_LINES = 1000
_MAX_LINE_BYTES = 1024
_MAX_AGGREGATE_BYTES = 1_048_576
_QUERY_TIMEOUT_SECONDS = 2.0
_BEARER_RE = re.compile(r"\bBearer\s+[^\s,;]+", re.IGNORECASE)
_SECRET_VALUE_RE = re.compile(
    r"(?:\b(?:api[-_]?key|credential|hmac|password|secret|token)\s*[:=]\s*[^\s,;]+|"
    r'"(?:api[-_]?key|credential|hmac|password|secret|token)"\s*:\s*"(?:\\.|[^"\\])*")',
    re.IGNORECASE,
)


def sanitize_journal_line(value: str) -> str:
    """Redact credential-like text and neutralize Rich markup before retention."""
    literal = value.replace("[", "［").replace("]", "］")
    literal = _BEARER_RE.sub("Bearer [redacted]", literal)
    return _SECRET_VALUE_RE.sub("[redacted]", literal)


async def read_unit_journal(unit: str) -> tuple[str, ...] | None:
    """Read a bounded exact-unit journal snapshot, reaping every helper path."""
    process: asyncio.subprocess.Process | None = None
    deadline = asyncio.get_running_loop().time() + _QUERY_TIMEOUT_SECONDS

    def remaining_timeout() -> float:
        remaining = deadline - asyncio.get_running_loop().time()
        if remaining <= 0:
            raise TimeoutError
        return remaining

    try:
        process = await asyncio.create_subprocess_exec(
            "journalctl",
            "--user",
            "--unit",
            unit,
            "--lines",
            str(_MAX_LINES),
            "--no-pager",
            "--output=cat",
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.DEVNULL,
        )
        assert process.stdout is not None
        payload = await asyncio.wait_for(
            process.stdout.read(_MAX_AGGREGATE_BYTES + 1),
            timeout=remaining_timeout(),
        )
        if len(payload) > _MAX_AGGREGATE_BYTES:
            return None
        await asyncio.wait_for(process.wait(), timeout=remaining_timeout())
        if process.returncode != 0:
            return None
        lines: list[str] = []
        for raw_line in payload.splitlines()[:_MAX_LINES]:
            bounded = raw_line[:_MAX_LINE_BYTES].decode("utf-8", errors="replace")
            lines.append(sanitize_journal_line(bounded))
        return tuple(lines)
    except (OSError, TimeoutError):
        return None
    finally:
        if process is not None and process.returncode is None:
            process.terminate()
            try:
                await asyncio.wait_for(process.wait(), timeout=1.0)
            except TimeoutError:
                process.kill()
                await process.wait()


__all__ = ["read_unit_journal", "sanitize_journal_line"]
