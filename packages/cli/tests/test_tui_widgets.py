"""Bounded, display-only local TUI log filtering contracts."""

from collections.abc import Callable

from contextunity.cli.tui.widgets import BufferedRichLog
from pytest import MonkeyPatch
from textual.events import Resize
from textual.geometry import Size


def _deferred_callbacks(monkeypatch: MonkeyPatch, log: BufferedRichLog) -> list[Callable[[], None]]:
    callbacks: list[Callable[[], None]] = []

    def defer(callback: Callable[[], None], *args: object, **kwargs: object) -> None:
        callbacks.append(callback)

    monkeypatch.setattr(log, "call_after_refresh", defer)
    return callbacks


def test_literal_filter_preserves_source_ring() -> None:
    log = BufferedRichLog(max_buffer=3)
    log.write("safe [brackets]")
    log.write("needle.* is literal")
    log.write("another line")

    assert log.filtered_source_lines("needle.*") == ("needle.* is literal",)
    assert log.filtered_source_lines("[") == ("safe [brackets]",)
    assert log.iter_buffer_lines() == ("safe [brackets]", "needle.* is literal", "another line")


def test_repeated_pre_layout_writes_are_retained_and_coalesce_reflow(monkeypatch: MonkeyPatch) -> None:
    log = BufferedRichLog(max_buffer=5)
    callbacks = _deferred_callbacks(monkeypatch, log)

    log.write("same")
    log.write("same")

    assert log.iter_buffer_lines() == ("same", "same")
    assert len(callbacks) == 1


def test_active_literal_filter_survives_reflow_and_source_replacement(monkeypatch: MonkeyPatch) -> None:
    log = BufferedRichLog(max_buffer=5)
    callbacks = _deferred_callbacks(monkeypatch, log)
    rendered: list[tuple[str, ...]] = []

    def record_render(lines: tuple[str, ...]) -> None:
        rendered.append(lines)

    monkeypatch.setattr(log, "render_source_lines", record_render)
    log.write("needle old")
    log.write("other old")
    assert log.set_filter("needle") == ("needle old",)
    log.clear_source()
    log.write("needle new")
    log.write("other new")
    log.on_resize(Resize(Size(90, 20), Size(90, 20)))

    callbacks[0]()

    assert rendered == [("needle new",)]
    assert log.iter_buffer_lines() == ("needle new", "other new")


def test_empty_resize_establishes_layout_before_width_reflows(monkeypatch: MonkeyPatch) -> None:
    log = BufferedRichLog(max_buffer=5)
    callbacks = _deferred_callbacks(monkeypatch, log)

    log.on_resize(Resize(Size(90, 20), Size(90, 20)))
    log.write("new line")
    log.on_resize(Resize(Size(78, 20), Size(78, 20)))
    log.on_resize(Resize(Size(90, 20), Size(90, 20)))

    assert log.iter_buffer_lines() == ("new line",)
    assert len(callbacks) == 1
