"""Ansible service credential and retired-unit operational contracts."""

from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path

import pytest

REPOSITORY_ROOT = Path(__file__).resolve().parents[3]


def write_executable(path: Path, source: str) -> None:
    path.write_text(source, encoding="utf-8")
    path.chmod(0o755)


def test_ansible_role_composition_renders_shared_credential_without_verbose_secret(
    tmp_path: Path,
) -> None:
    secret = "credential-fixture-must-not-appear-in-verbose-ansible-output"
    role = tmp_path / "roles" / "cu_service"
    unit_dir = tmp_path / "units"
    fake_systemd_creds = tmp_path / "systemd-creds"
    fake_systemctl = tmp_path / "systemctl"
    shutil.copytree(REPOSITORY_ROOT / "infrastructure/ansible/roles/cu_service", role)
    deploy_one = role / "tasks" / "deploy_one.yml"
    deploy_one.write_text(
        deploy_one.read_text(encoding="utf-8")
        .replace(
            'dest: "/etc/systemd/system/contextunity-{{ svc }}.service"',
            'dest: "{{ cu_test_systemd_unit_dir }}/contextunity-{{ svc }}.service"',
        )
        .replace("owner: contextunity", 'owner: "{{ cu_test_owner }}"')
        .replace("group: contextunity", 'group: "{{ cu_test_group }}"'),
        encoding="utf-8",
    )
    write_executable(
        fake_systemd_creds,
        "#!/bin/sh\n"
        "set -eu\n"
        'if [ "$1" = decrypt ]; then cat "$2"; exit 0; fi\n'
        'if [ "$1" = encrypt ]; then cp "$3" "$4"; exit 0; fi\n'
        "exit 2\n",
    )
    write_executable(fake_systemctl, "#!/bin/sh\nexit 0\n")

    def run_role(role_path: Path, target_unit_dir: Path) -> subprocess.CompletedProcess[str]:
        target_unit_dir.mkdir()
        (tmp_path / "install" / "brain").mkdir(parents=True, exist_ok=True)
        playbook = target_unit_dir.parent / "role-composition.yml"
        playbook.write_text(
            f"""---
- hosts: localhost
  connection: local
  gather_facts: false
  environment:
    PATH: "{tmp_path}:{{{{ lookup('env', 'PATH') }}}}"
  tasks:
    - ansible.builtin.include_role:
        name: "{role_path}"
  vars:
    cu_app_services: [brain]
    cu_service_config:
      brain:
        description: "credential composition contract"
        exec: "contextbrain"
        env_template: "brain.env.j2"
        port: 50051
        credentials: []
    cu_shared_credentials:
      - {{name: cu_project_secret, value: "{secret}"}}
    cu_install_prefix: "{tmp_path}/install/"
    cu_credential_store_dir: "{tmp_path}/credentials"
    cu_credential_store_owner: "{os.getuid()}"
    cu_credential_store_group: "{os.getgid()}"
    cu_test_owner: "{os.getuid()}"
    cu_test_group: "{os.getgid()}"
    cu_credential_plaintext_tmp_dir: "{tmp_path}"
    cu_systemd_creds_executable: "{fake_systemd_creds}"
    cu_service_start_enabled: false
    cu_service_restart_enabled: false
    cu_service_verify_enabled: false
    cu_test_systemd_unit_dir: "{target_unit_dir}"
""",
            encoding="utf-8",
        )
        return subprocess.run(
            ["ansible-playbook", "-vv", "-i", "localhost,", str(playbook)],
            cwd=REPOSITORY_ROOT,
            capture_output=True,
            check=False,
            text=True,
        )

    result = run_role(role, unit_dir)
    output = result.stdout + result.stderr
    rendered_unit = unit_dir / "contextunity-brain.service"
    assert result.returncode == 0, output
    assert "LoadCredentialEncrypted=cu_project_secret:" in rendered_unit.read_text(encoding="utf-8")
    assert secret not in output

    mutated_role = tmp_path / "mutated-role"
    shutil.copytree(role, mutated_role)
    mutated_deploy_one = mutated_role / "tasks" / "deploy_one.yml"
    mutated_deploy_one.write_text(
        mutated_deploy_one.read_text(encoding="utf-8").replace(
            "(cu_shared_credentials | default([])) + (svc_cfg.credentials | default([]))",
            "(svc_cfg.credentials | default([]))",
        ),
        encoding="utf-8",
    )
    mutated_result = run_role(mutated_role, tmp_path / "mutated-units")
    assert mutated_result.returncode == 0, mutated_result.stdout + mutated_result.stderr
    assert "LoadCredentialEncrypted=cu_project_secret:" not in (
        tmp_path / "mutated-units" / "contextunity-brain.service"
    ).read_text(encoding="utf-8")


def test_ansible_credential_rotation_restarts_all_declared_running_consumers(
    tmp_path: Path,
) -> None:
    role = REPOSITORY_ROOT / "infrastructure/ansible/roles/cu_service"
    credential_store = tmp_path / "credentials"
    fake_systemd_creds = tmp_path / "systemd-creds"
    fake_systemctl = tmp_path / "systemctl"
    restart_log = tmp_path / "systemctl.log"
    credentials_log = tmp_path / "systemd-creds.log"
    playbook = tmp_path / "credential-rotation.yml"

    write_executable(
        fake_systemd_creds,
        "#!/bin/sh\n"
        "set -eu\n"
        'if [ "$1" = decrypt ]; then cat "$2"; exit 0; fi\n'
        'if [ "$1" = encrypt ]; then printf "%s\\n" "$2" >> "$SYSTEMD_CREDS_LOG"; cp "$3" "$4"; exit 0; fi\n'
        "exit 2\n",
    )
    write_executable(fake_systemctl, '#!/bin/sh\nprintf "%s\\n" "$*" >> "$SYSTEMCTL_LOG"\n')

    def run_rotation(bearer: str, *, restart_enabled: bool = True) -> subprocess.CompletedProcess[str]:
        playbook.write_text(
            f"""---
- hosts: localhost
  connection: local
  gather_facts: false
  environment:
    PATH: "{tmp_path}:{{{{ lookup('env', 'PATH') }}}}"
    SYSTEMCTL_LOG: "{restart_log}"
    SYSTEMD_CREDS_LOG: "{credentials_log}"
  tasks:
    - ansible.builtin.include_role:
        name: "{role}"
        tasks_from: provision_credentials
  vars:
    cu_app_services: [brain, forge]
    cu_shared_credentials:
      - {{name: cu_project_secret, value: shared-secret}}
    cu_service_config:
      brain:
        credentials: []
      forge:
        credentials:
          - {{name: forge_docs_service_bearer, value: "{bearer}", primary: false}}
        extra_units:
          - {{name: contextunity-forge-jobs}}
    cu_credential_store_dir: "{credential_store}"
    cu_credential_store_owner: "{os.getuid()}"
    cu_credential_store_group: "{os.getgid()}"
    cu_credential_plaintext_tmp_dir: "{tmp_path}"
    cu_systemd_creds_executable: "{fake_systemd_creds}"
    cu_service_restart_enabled: "{str(restart_enabled).lower()}"
""",
            encoding="utf-8",
        )
        return subprocess.run(
            ["ansible-playbook", "-i", "localhost,", str(playbook)],
            cwd=REPOSITORY_ROOT,
            capture_output=True,
            check=False,
            text=True,
        )

    initial = run_rotation("bearer-a")
    assert initial.returncode == 0, initial.stdout + initial.stderr
    assert credentials_log.read_text(encoding="utf-8").splitlines() == [
        "--name=cu_project_secret",
        "--name=forge_docs_service_bearer",
    ]
    initial_restarts = set(restart_log.read_text(encoding="utf-8").splitlines())
    assert initial_restarts == {
        "try-restart contextunity-brain",
        "try-restart contextunity-forge",
        "try-restart contextunity-forge-jobs",
    }
    restart_log.write_text("", encoding="utf-8")
    credentials_log.write_text("", encoding="utf-8")
    rotated = run_rotation("bearer-b")
    assert rotated.returncode == 0, rotated.stdout + rotated.stderr

    restarts = set(restart_log.read_text(encoding="utf-8").splitlines())
    assert restarts == {"try-restart contextunity-forge-jobs"}
    assert credentials_log.read_text(encoding="utf-8").splitlines() == ["--name=forge_docs_service_bearer"]

    restart_log.write_text("", encoding="utf-8")
    credentials_log.write_text("", encoding="utf-8")
    disabled = run_rotation("bearer-c", restart_enabled=False)

    assert disabled.returncode == 0, disabled.stdout + disabled.stderr
    assert restart_log.read_text(encoding="utf-8") == ""
    assert credentials_log.read_text(encoding="utf-8").splitlines() == ["--name=forge_docs_service_bearer"]


def test_ansible_rejects_conflicting_credential_values_before_provisioning(
    tmp_path: Path,
) -> None:
    role = REPOSITORY_ROOT / "infrastructure/ansible/roles/cu_service"
    credential_store = tmp_path / "credentials"
    fake_systemd_creds = tmp_path / "systemd-creds"
    fake_systemctl = tmp_path / "systemctl"
    restart_log = tmp_path / "systemctl.log"
    playbook = tmp_path / "credential-conflict.yml"

    write_executable(
        fake_systemd_creds,
        "#!/bin/sh\n"
        "set -eu\n"
        'if [ "$1" = decrypt ]; then cat "$2"; exit 0; fi\n'
        'if [ "$1" = encrypt ]; then cp "$3" "$4"; exit 0; fi\n'
        "exit 2\n",
    )
    write_executable(fake_systemctl, '#!/bin/sh\nprintf "%s\\n" "$*" >> "$SYSTEMCTL_LOG"\n')
    playbook.write_text(
        f"""---
- hosts: localhost
  connection: local
  gather_facts: false
  environment:
    PATH: "{tmp_path}:{{{{ lookup('env', 'PATH') }}}}"
    SYSTEMCTL_LOG: "{restart_log}"
  tasks:
    - ansible.builtin.include_role:
        name: "{role}"
        tasks_from: provision_credentials
  vars:
    cu_app_services: [brain, forge]
    cu_shared_credentials:
      - {{name: cu_project_secret, value: shared-secret}}
    cu_service_config:
      brain:
        credentials: []
      forge:
        credentials:
          - {{name: cu_project_secret, value: conflicting-secret}}
    cu_credential_store_dir: "{credential_store}"
    cu_credential_store_owner: "{os.getuid()}"
    cu_credential_store_group: "{os.getgid()}"
    cu_credential_plaintext_tmp_dir: "{tmp_path}"
    cu_systemd_creds_executable: "{fake_systemd_creds}"
""",
        encoding="utf-8",
    )

    failed = subprocess.run(
        ["ansible-playbook", "-i", "localhost,", str(playbook)],
        cwd=REPOSITORY_ROOT,
        capture_output=True,
        check=False,
        text=True,
    )

    assert failed.returncode != 0
    assert not credential_store.exists()
    assert not restart_log.exists()
    assert "shared-secret" not in failed.stdout + failed.stderr
    assert "conflicting-secret" not in failed.stdout + failed.stderr


@pytest.mark.parametrize(
    ("case", "active_state", "load_state", "unit_file_state", "unit_file_present"),
    [
        ("installed", "inactive", "loaded", "static", True),
        ("enabled", "inactive", "loaded", "enabled", True),
        ("running", "active", "loaded", "enabled", True),
        ("disabled", "inactive", "loaded", "disabled", True),
        ("absent", "unknown", "not-found", "not-found", False),
        ("loaded-but-unlinked", "active", "loaded", "not-found", False),
        ("masked", "inactive", "masked", "masked", True),
    ],
)
def test_ansible_retired_forge_mcp_unit_state_machine_converges(
    tmp_path: Path,
    case: str,
    active_state: str,
    load_state: str,
    unit_file_state: str,
    unit_file_present: bool,
) -> None:
    role = REPOSITORY_ROOT / "infrastructure/ansible/roles/cu_service"
    state_dir = tmp_path / "state"
    state_dir.mkdir()
    unit_file = tmp_path / "contextunity-forge-mcp.service"
    command_log = tmp_path / "systemctl.log"
    fake_systemctl = tmp_path / "systemctl"
    playbook = tmp_path / f"retire-{case}.yml"
    (state_dir / "active").write_text(active_state, encoding="utf-8")
    (state_dir / "load").write_text(load_state, encoding="utf-8")
    (state_dir / "unit-file").write_text(unit_file_state, encoding="utf-8")
    if unit_file_state == "masked":
        unit_file.symlink_to("/dev/null")
    elif unit_file_present:
        unit_file.write_text("retired", encoding="utf-8")

    write_executable(
        fake_systemctl,
        "#!/bin/sh\n"
        "set -eu\n"
        'printf \'%s\\n\' "$*" >> "$SYSTEMCTL_LOG"\n'
        'case "$1" in\n'
        "  show)\n"
        '    case "$3" in\n'
        '      --property=ActiveState) cat "$SYSTEMD_STATE/active" ;;\n'
        '      --property=LoadState) cat "$SYSTEMD_STATE/load" ;;\n'
        '      --property=UnitFileState) cat "$SYSTEMD_STATE/unit-file" ;;\n'
        "    esac ;;\n"
        '  stop) printf inactive > "$SYSTEMD_STATE/active" ;;\n'
        '  disable) printf disabled > "$SYSTEMD_STATE/unit-file" ;;\n'
        "  mask)\n"
        '    if [ "$(cat "$SYSTEMD_STATE/unit-file")" = enabled ]; then exit 20; fi\n'
        '    if [ -e "$SYSTEMD_UNIT_FILE" ] || [ -L "$SYSTEMD_UNIT_FILE" ]; then exit 21; fi\n'
        '    ln -sf /dev/null "$SYSTEMD_UNIT_FILE"\n'
        '    printf masked > "$SYSTEMD_STATE/load"\n'
        '    printf masked > "$SYSTEMD_STATE/unit-file" ;;\n'
        "  daemon-reload)\n"
        '    if [ ! -e "$SYSTEMD_UNIT_FILE" ] && [ ! -L "$SYSTEMD_UNIT_FILE" ]; then\n'
        '      printf not-found > "$SYSTEMD_STATE/load"\n'
        '      printf not-found > "$SYSTEMD_STATE/unit-file"\n'
        "    fi ;;\n"
        "esac\n",
    )
    playbook.write_text(
        f"""---
- hosts: localhost
  connection: local
  gather_facts: false
  environment:
    PATH: "{tmp_path}:{{{{ lookup('env', 'PATH') }}}}"
    SYSTEMCTL_LOG: "{command_log}"
    SYSTEMD_STATE: "{state_dir}"
    SYSTEMD_UNIT_FILE: "{unit_file}"
  tasks:
    - ansible.builtin.include_role:
        name: "{role}"
        tasks_from: retire_forge_mcp
  vars:
    cu_retired_forge_mcp_unit_path: "{unit_file}"
""",
        encoding="utf-8",
    )

    result = subprocess.run(
        ["ansible-playbook", "-i", "localhost,", str(playbook)],
        cwd=REPOSITORY_ROOT,
        capture_output=True,
        check=False,
        text=True,
    )

    assert result.returncode == 0, result.stdout + result.stderr
    assert (state_dir / "active").read_text(encoding="utf-8") in {"inactive", "unknown"}
    assert (state_dir / "load").read_text(encoding="utf-8") == "masked"
    assert (state_dir / "unit-file").read_text(encoding="utf-8") == "masked"
    assert unit_file.is_symlink()
    assert unit_file.readlink() == Path("/dev/null")
    commands = command_log.read_text(encoding="utf-8").splitlines()
    assert "daemon-reload" in commands
    if active_state in {"active", "failed"}:
        assert "stop contextunity-forge-mcp.service" in commands
    if unit_file_state == "enabled":
        assert "disable contextunity-forge-mcp.service" in commands
        assert commands.index("disable contextunity-forge-mcp.service") < commands.index(
            "mask contextunity-forge-mcp.service"
        )
    if unit_file_state != "masked":
        assert "mask contextunity-forge-mcp.service" in commands

    command_log.write_text("", encoding="utf-8")
    second = subprocess.run(
        ["ansible-playbook", "-i", "localhost,", str(playbook)],
        cwd=REPOSITORY_ROOT,
        capture_output=True,
        check=False,
        text=True,
    )
    assert second.returncode == 0, second.stdout + second.stderr
    assert "changed=0" in second.stdout
    second_commands = command_log.read_text(encoding="utf-8").splitlines()
    assert not {
        "stop contextunity-forge-mcp.service",
        "disable contextunity-forge-mcp.service",
        "mask contextunity-forge-mcp.service",
    }.intersection(second_commands)
