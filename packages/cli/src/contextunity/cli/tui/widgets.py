"""BufferedRichLog — RichLog with ring buffer and automatic reflow on resize."""

from __future__ import annotations

from collections import deque
from typing import Self, override

from textual.events import Resize
from textual.widgets import RichLog


class BufferedRichLog(RichLog):
    """RichLog that stores raw lines and re-renders on terminal resize.

    Standard RichLog renders lines once at the current width and never
    re-wraps them.  This subclass keeps a bounded ring buffer of raw
    text and clears + rewrites when the widget width changes.

    Lifecycle:
        1. First ``on_resize`` records the baseline width (no reflow).
        2. Subsequent width changes trigger ``clear()`` + rewrite from buffer.
    """

    def __init__(
        self,
        *,
        max_buffer: int = 1000,
        max_lines: int | None = None,
        min_width: int = 78,
        wrap: bool = False,
        highlight: bool = False,
        markup: bool = False,
        auto_scroll: bool = True,
        name: str | None = None,
        id: str | None = None,
        classes: str | None = None,
        disabled: bool = False,
    ) -> None:
        super().__init__(
            max_lines=max_lines,
            min_width=min_width,
            wrap=wrap,
            highlight=highlight,
            markup=markup,
            auto_scroll=auto_scroll,
            name=name,
            id=id,
            classes=classes,
            disabled=disabled,
        )
        self._buffer: deque[str] = deque(maxlen=max_buffer)
        self._last_width: int | None = None
        self._rendering_source_projection = False
        self._active_filter = ""
        self._reflow_pending = False
        self._layout_ready = False

    def iter_buffer_lines(self) -> tuple[str, ...]:
        """Return a snapshot of the sanitized source ring (newest retained)."""
        return tuple(self._buffer)

    def filtered_source_lines(self, query: str) -> tuple[str, ...]:
        """Return literal matches without mutating the source ring or display."""
        if len(query) > 256:
            raise ValueError("Log filter must be at most 256 characters.")
        return tuple(line for line in self._buffer if query in line)

    def set_filter(self, query: str) -> tuple[str, ...]:
        """Set the active literal projection used by submission and resize."""
        lines = self.filtered_source_lines(query)
        self._active_filter = query
        return lines

    def render_source_lines(self, lines: tuple[str, ...]) -> None:
        """Replace only the display; never append, clear, or alter the source ring."""
        if not self._layout_ready:
            self._schedule_reflow()
            return
        self._rendering_source_projection = True
        try:
            _ = super().clear()
            for line in lines:
                _ = super().write(line)
        finally:
            self._rendering_source_projection = False

    def clear_source(self) -> None:
        """Clear retained journal data only when a new journal read replaces it."""
        self._buffer.clear()
        _ = super().clear()

    @override
    def write(
        self,
        content: object,
        width: int | None = None,
        expand: bool = False,
        shrink: bool = True,
        scroll_end: bool | None = None,
        animate: bool = False,
    ) -> Self:
        """Write content and store raw text in ring buffer."""
        if isinstance(content, str) and not self._rendering_source_projection:
            self._buffer.append(content)
        if not self._layout_ready:
            self._schedule_reflow()
            return self
        return super().write(
            content,
            width=width,
            expand=expand,
            shrink=shrink,
            scroll_end=scroll_end,
            animate=animate,
        )

    @override
    def on_resize(self, event: Resize) -> None:
        """Reflow content when widget width changes.

        The first resize establishes the baseline width (initial layout).
        Only subsequent width changes trigger a reflow.
        """
        new_width = event.size.width
        previous_width = self._last_width
        self._last_width = new_width
        self._layout_ready = True
        if previous_width is None or new_width == previous_width or not self._buffer:
            return
        self._schedule_reflow()

    def _schedule_reflow(self) -> None:
        if self._reflow_pending:
            return
        self._reflow_pending = True
        _ = self.call_after_refresh(self._reflow)

    def _reflow(self) -> None:
        """Clear and rewrite the display from the source ring at current width."""
        self._reflow_pending = False
        if not self._buffer:
            return
        lines = self.filtered_source_lines(self._active_filter) if self._active_filter else tuple(self._buffer)
        self.render_source_lines(lines)
