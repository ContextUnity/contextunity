"""Tests for TUI / supervisor file-watcher restart target resolution."""

from __future__ import annotations

from contextunity.cli.local.env import restart_targets_for_change


def test_restart_targets_core_restarts_all_managed() -> None:
    managed = ("router", "brain", "worker")
    assert restart_targets_for_change("core", managed) == managed


def test_restart_targets_single_service() -> None:
    managed = ("router", "brain", "worker", "forge")
    assert restart_targets_for_change("brain", managed) == ("brain",)


def test_restart_targets_unknown_service_is_noop() -> None:
    managed = ("router", "brain", "worker")
    assert restart_targets_for_change("shield", managed) == ()


def test_restart_targets_forge_when_managed() -> None:
    managed = ("router", "brain", "worker", "forge")
    assert restart_targets_for_change("forge", managed) == ("forge",)
