"""Late-bound compatibility dependencies for dispatcher runtime methods."""

from __future__ import annotations

from typing import TypeGuard

from contextunity.core.types import is_object_list as _is_object_list

from contextunity.router.cortex.dispatcher_agent.types import (
    DispatcherState,
)
from contextunity.router.cortex.dispatcher_agent.types import (
    is_dispatcher_state as _is_dispatcher_state,
)
from contextunity.router.cortex.dispatcher_agent.types import (
    validated_dispatcher_stream_event as _validated_dispatcher_stream_event,
)
from contextunity.router.cortex.types import (
    StateUpdate,
)
from contextunity.router.cortex.types import (
    extract_message_content as _extract_message_content,
)


class _FacadeLogger:
    """Forward runtime logs through the legacy dispatcher's live logger."""

    def warning(self, event: str, *args: object) -> None:
        from contextunity.router.cortex.services import dispatcher

        dispatcher.logger.warning(event, *args)

    def debug(self, event: str, *args: object) -> None:
        from contextunity.router.cortex.services import dispatcher

        dispatcher.logger.debug(event, *args)


def ConfigurationError(*, message: str) -> Exception:
    """Build the exception selected through the legacy dispatcher facade."""
    from contextunity.router.cortex.services import dispatcher

    return dispatcher.ConfigurationError(message=message)


def is_object_list(value: object) -> TypeGuard[list[object]]:
    """Narrow through the legacy dispatcher's live list guard seam."""
    from contextunity.router.cortex.services import dispatcher

    guard = dispatcher.is_object_list
    if guard is is_object_list:
        guard = _is_object_list
    return guard(value)


def extract_message_content(message: object) -> str:
    """Extract content through the legacy dispatcher's live helper seam."""
    from contextunity.router.cortex.services import dispatcher

    extractor = dispatcher.extract_message_content
    if extractor is extract_message_content:
        extractor = _extract_message_content
    return extractor(message)


def is_dispatcher_state(value: object) -> TypeGuard[DispatcherState]:
    """Validate state through the legacy dispatcher's live guard seam."""
    from contextunity.router.cortex.services import dispatcher

    guard = dispatcher.is_dispatcher_state
    if guard is is_dispatcher_state:
        guard = _is_dispatcher_state
    return guard(value)


def validated_dispatcher_stream_event(event: object) -> StateUpdate:
    """Validate a stream event through the legacy dispatcher facade."""
    from contextunity.router.cortex.services import dispatcher

    validator = dispatcher.validated_dispatcher_stream_event
    if validator is validated_dispatcher_stream_event:
        validator = _validated_dispatcher_stream_event
    return validator(event)


logger = _FacadeLogger()


__all__ = [
    "ConfigurationError",
    "extract_message_content",
    "is_dispatcher_state",
    "is_object_list",
    "logger",
    "validated_dispatcher_stream_event",
]
