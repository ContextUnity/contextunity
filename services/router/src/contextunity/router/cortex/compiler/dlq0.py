"""Router DLQ-0 helpers."""

from __future__ import annotations

from contextunity.core import get_contextunit_logger
from contextunity.core.dlq import LocalFileDlqWriter
from contextunity.core.types import JsonDict

from contextunity.router.core.config.main import get_core_config

logger = get_contextunit_logger(__name__)


async def write_router_dlq_event(event: JsonDict) -> None:
    """Write a replayable router diagnostic event without masking caller failures.

    Parent dirs are created by :class:`LocalFileDlqWriter`. Failures are logged
    with path + reason (permission/disk) — never silent.
    """
    path = get_core_config().memory.dlq0_path
    try:
        await LocalFileDlqWriter(path).write(event)
    except Exception as exc:
        logger.error(
            "Router DLQ-0 write failed: path=%s error=%s: %s",
            path,
            exc.__class__.__name__,
            exc,
        )


__all__ = ["write_router_dlq_event"]
