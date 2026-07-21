"""Bounded, display-only local TUI log filtering contracts."""

from contextunity.cli.tui.widgets import BufferedRichLog
from textual.events import Resize
from textual.geometry import Size


def test_literal_filter_preserves_the_sanitized_source_ring() -> None:
    log = BufferedRichLog(max_buffer=3)
    log._buffer.extend(("safe [brackets]", "needle.* is literal", "another line"))

    assert log.filtered_source_lines("needle.*") == ("needle.* is literal",)
    assert log.filtered_source_lines("[") == ("safe [brackets]",)
    assert log.iter_buffer_lines() == ("safe [brackets]", "needle.* is literal", "another line")


def test_repeated_pre_layout_writes_are_retained_and_reflow_is_coalesced(monkeypatch) -> None:
    log = BufferedRichLog(max_buffer=5)
    callbacks: list[object] = []
    monkeypatch.setattr(log, "call_after_refresh", lambda callback: callbacks.append(callback))

    log.write("same")
    log.write("same")

    assert log.iter_buffer_lines() == ("same", "same")
    assert len(callbacks) == 1


def test_reflow_retains_active_literal_filter(monkeypatch) -> None:
    log = BufferedRichLog(max_buffer=5)
    log._buffer.extend(("keep needle", "drop row"))
    log.set_filter("needle")
    rendered: list[tuple[str, ...]] = []
    monkeypatch.setattr(log, "render_source_lines", lambda lines: rendered.append(lines))

    log._reflow()

    assert rendered == [("keep needle",)]


def test_empty_resize_updates_layout_and_width_baseline(monkeypatch) -> None:
    log = BufferedRichLog(max_buffer=5)
    callbacks: list[object] = []
    monkeypatch.setattr(log, "call_after_refresh", lambda callback: callbacks.append(callback))

    log.on_resize(Resize(Size(90, 20), Size(90, 20)))
    log.write("new line")
    log.on_resize(Resize(Size(78, 20), Size(78, 20)))
    log.on_resize(Resize(Size(90, 20), Size(90, 20)))

    assert log._layout_ready
    assert log._last_width == 90
    assert len(callbacks) == 1


def test_source_replacement_preserves_active_filter() -> None:
    log = BufferedRichLog(max_buffer=5)
    log._buffer.extend(("needle old", "other"))
    log.set_filter("needle")

    log.clear_source()
    log._buffer.extend(("needle new", "other new"))

    assert log.filtered_source_lines(log._active_filter) == ("needle new",)
