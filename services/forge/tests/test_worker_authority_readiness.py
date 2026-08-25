"""Readiness-pipe regressions for the real worker authority harness."""

from __future__ import annotations

import fcntl
import os

from support.worker_authority_harness import read_worker_readiness


def test_readiness_accepts_a_descriptor_above_select_fd_limit() -> None:
    """The harness must observe inherited readiness pipes above FD_SETSIZE."""
    read_fd, write_fd = os.pipe()
    high_fd = fcntl.fcntl(read_fd, fcntl.F_DUPFD, 2048)
    os.close(read_fd)
    try:
        os.write(write_fd, b'{"schema": 1, "state": "standby"}')
        assert read_worker_readiness(high_fd) == {"schema": 1, "state": "standby"}
    finally:
        os.close(high_fd)
        os.close(write_fd)
