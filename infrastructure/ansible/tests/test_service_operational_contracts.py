"""Ansible service credential and retired-unit operational contracts."""

from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path

import pytest
import yaml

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
    ansible_become: false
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
    ansible_become: false
    cu_app_services: [brain, router]
    cu_shared_credentials:
      - {{name: cu_project_secret, value: shared-secret}}
    cu_service_config:
      brain:
        credentials: []
      router:
        credentials:
          - {{name: openai_api_key, value: "{bearer}"}}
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
        "--name=openai_api_key",
    ]
    initial_restarts = set(restart_log.read_text(encoding="utf-8").splitlines())
    assert initial_restarts == {
        "try-restart contextunity-brain",
        "try-restart contextunity-router",
    }
    restart_log.write_text("", encoding="utf-8")
    credentials_log.write_text("", encoding="utf-8")
    rotated = run_rotation("bearer-b")
    assert rotated.returncode == 0, rotated.stdout + rotated.stderr

    restarts = set(restart_log.read_text(encoding="utf-8").splitlines())
    assert restarts == {"try-restart contextunity-router"}
    assert credentials_log.read_text(encoding="utf-8").splitlines() == ["--name=openai_api_key"]

    restart_log.write_text("", encoding="utf-8")
    credentials_log.write_text("", encoding="utf-8")
    disabled = run_rotation("bearer-c", restart_enabled=False)

    assert disabled.returncode == 0, disabled.stdout + disabled.stderr
    assert restart_log.read_text(encoding="utf-8") == ""
    assert credentials_log.read_text(encoding="utf-8").splitlines() == ["--name=openai_api_key"]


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
    ansible_become: false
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
    ("tasks_file", "task_name", "variables"),
    [
        ("cu_service", "{{ svc }} - Deploy environment file", {"svc_cfg": {"env_template": "forge.env.j2"}}),
        ("temporal", "Deploy Temporal environment file", {"temporal_bind_ip": "127.0.0.1"}),
    ],
)
def test_secret_env_templates_stay_out_of_verbose_diff_output(
    tmp_path: Path, tasks_file: str, task_name: str, variables: dict[str, object]
) -> None:
    role = REPOSITORY_ROOT / "infrastructure/ansible/roles" / tasks_file
    tasks_path = role / "tasks" / ("deploy_one.yml" if tasks_file == "cu_service" else "main.yml")
    task = next(task for task in yaml.safe_load(tasks_path.read_text(encoding="utf-8")) if task["name"] == task_name)
    # The fixture host has no service accounts or handlers; ownership and restarts are not under test.
    task.pop("notify")
    template = task["template"]
    template.update(src=str(role / "templates" / template["src"]), dest=str(tmp_path / "rendered.env"))
    for key in ("owner", "group"):
        template.pop(key)
    secrets = {"vault_forge_session_secret": "diff-leak-probe", "vault_temporal_db_password": "diff-leak-probe"}
    play_vars = {**variables, **secrets, "svc": "forge", "svc_install_dir": str(tmp_path), "ansible_become": False}
    playbook = tmp_path / "secret-template.yml"
    playbook.write_text(
        yaml.safe_dump(
            [{"hosts": "localhost", "connection": "local", "gather_facts": False, "vars": play_vars, "tasks": [task]}]
        ),
        encoding="utf-8",
    )

    run = subprocess.run(
        ["ansible-playbook", "-vvv", "--diff", "-i", "localhost,", str(playbook)],
        cwd=REPOSITORY_ROOT,
        capture_output=True,
        check=False,
        text=True,
    )

    assert run.returncode == 0, run.stdout + run.stderr
    assert "diff-leak-probe" in (tmp_path / "rendered.env").read_text(encoding="utf-8")
    assert "diff-leak-probe" not in run.stdout + run.stderr
