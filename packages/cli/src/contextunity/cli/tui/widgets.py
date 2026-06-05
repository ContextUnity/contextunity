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

    def iter_buffer_lines(self) -> tuple[str, ...]:
        """Return a snapshot of buffered raw log lines (newest retained)."""
        return tuple(self._buffer)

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
        if isinstance(content, str):
            self._buffer.append(content)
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
        if self._last_width is None:
            self._last_width = new_width
            return
        if new_width == self._last_width or not self._buffer:
            return
        self._last_width = new_width
        _ = self.call_after_refresh(self._reflow)

    def _reflow(self) -> None:
        """Clear and rewrite from buffer at current widget width."""
        if not self._buffer:
            return
        _ = self.clear()
        for line in self._buffer:
            _ = super().write(line)
