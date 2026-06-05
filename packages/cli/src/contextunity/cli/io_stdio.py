"""Binary stdio helpers for subprocess log streaming."""

from __future__ import annotations

import os
from typing import IO


def read_binary_line(stream: IO[bytes]) -> bytes:
    """Read a single line from a binary stdout stream."""
    fd = stream.fileno()
    data = bytearray()
    while True:
        byte = os.read(fd, 1)
        if not byte:
            break
        data.extend(byte)
        if byte == b"\n":
            break
    return bytes(data)
