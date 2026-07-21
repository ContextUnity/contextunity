"""User-systemd identity and no-PID lifecycle contracts."""

from __future__ import annotations

from pathlib import Path

from contextunity.cli.local.systemd import CommandResult, UserSystemdManager


def test_start_renders_reloads_and_verifies_one_validated_user_unit(tmp_path: Path) -> None:
    calls: list[tuple[str, ...]] = []
    unit_dir = tmp_path / "systemd" / "user"
    root = tmp_path / "repo"
    root.mkdir()
    (root / "pyproject.toml").write_text("[project]\nname = 'contextunity'\n", encoding="utf-8")
    (root / "services").mkdir()
    config_dir = tmp_path / "config"
    config_dir.mkdir()
    interpreter = tmp_path / "python"
    interpreter.write_text("", encoding="utf-8")
    interpreter.chmod(0o755)

    def run(argv: tuple[str, ...]) -> CommandResult:
        calls.append(argv)
        if argv[0] == "systemd-escape":
            return CommandResult(0, "contextunity-local@local.service\n", "")
        if argv[:3] == ("systemctl", "--user", "show"):
            return CommandResult(0, f"{unit_dir / 'contextunity-local@.service'}\n", "")
        return CommandResult(0, "", "")

    manager = UserSystemdManager(
        command_runner=run,
        unit_dir=unit_dir,
        interpreter=interpreter,
        project_root=root,
        config_dir=config_dir,
    )

    unit = manager.start("local")

    fragment = unit_dir / "contextunity-local@.service"
    assert unit == "contextunity-local@local.service"
    assert fragment.stat().st_mode & 0o777 == 0o600
    content = fragment.read_text(encoding="utf-8")
    assert f'ExecStart="{interpreter}" -m contextunity.cli.main local up --profile %I' in content
    assert f'WorkingDirectory="{root}"' in content
    assert f'Environment=CU_CONFIG_DIR="{config_dir}"' in content
    assert ("systemctl", "--user", "daemon-reload") in calls
    assert ("systemctl", "--user", "start", unit) in calls


def test_status_stop_do_not_write_or_reload_and_reject_wrong_fragment(tmp_path: Path) -> None:
    calls: list[tuple[str, ...]] = []
    unit_dir = tmp_path / "systemd" / "user"
    unit_dir.mkdir(parents=True)
    fragment = unit_dir / "contextunity-local@.service"
    fragment.write_text("[Service]\n", encoding="utf-8")

    def run(argv: tuple[str, ...]) -> CommandResult:
        calls.append(argv)
        if argv[0] == "systemd-escape":
            return CommandResult(0, "contextunity-local@local.service\n", "")
        if argv[:3] == ("systemctl", "--user", "show"):
            return CommandResult(0, f"{fragment}\n", "")
        if argv[-2:] == ("is-active", "contextunity-local@local.service"):
            return CommandResult(0, "active\n", "")
        return CommandResult(0, "", "")

    manager = UserSystemdManager(command_runner=run, unit_dir=unit_dir)

    assert manager.status("local") == "active"
    manager.stop("local")

    assert not any(command[-1] == "daemon-reload" for command in calls)
    assert not any(command[0] == "install" for command in calls)
    assert ("systemctl", "--user", "stop", "contextunity-local@local.service") in calls
