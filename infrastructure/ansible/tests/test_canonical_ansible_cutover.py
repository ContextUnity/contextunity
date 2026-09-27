"""Ansible-playbook seams for cutover preflight, credentials, and forge-mcp retirement."""

from __future__ import annotations

import os
import subprocess
from pathlib import Path

import pytest
import yaml
from contextunity.core.types import is_object_dict, is_object_list

REPOSITORY_ROOT = Path(__file__).resolve().parents[3]


def repository_text(relative: str) -> str:
    return (REPOSITORY_ROOT / relative).read_text(encoding="utf-8")


def as_mapping(value: object, *, label: str) -> dict[str, object]:
    if not is_object_dict(value):
        raise TypeError(f"{label} must be a mapping")
    return value


def as_sequence(value: object, *, label: str) -> list[object]:
    if not is_object_list(value):
        raise TypeError(f"{label} must be a sequence")
    return value


def mapping_named(items: object, name: str, *, label: str) -> dict[str, object]:
    for item in as_sequence(items, label=label):
        mapping = as_mapping(item, label=f"{label} item")
        if mapping.get("name") == name:
            return mapping
    raise LookupError(f"{label} has no entry named {name!r}")


def playbook_task(document: object, name: str) -> dict[str, object]:
    for play in as_sequence(document, label="playbook"):
        tasks = as_mapping(play, label="play").get("tasks", [])
        try:
            return mapping_named(tasks, name, label="tasks")
        except LookupError:
            continue
    raise LookupError(name)


def write_executable(path: Path, source: str) -> None:
    path.write_text(source, encoding="utf-8")
    path.chmod(0o755)


def test_ansible_cutover_legacy_writer_preflight_accepts_canonical_source_and_rejects_legacy_marker(
    tmp_path: Path,
) -> None:
    release = tmp_path / "release"
    (release / "brain" / "src").mkdir(parents=True)
    (release / "core" / "src").mkdir(parents=True)
    (release / "core" / "src" / "cell_source.py").write_text(
        "class DocumentationPresentation:\n    pass\n",
        encoding="utf-8",
    )
    cutover = yaml.safe_load(repository_text("infrastructure/ansible/playbooks/canonical_document_cutover.yml"))
    legacy_writer_task = playbook_task(cutover, "Reject a release containing a legacy document writer")
    playbook = tmp_path / "legacy-writer-preflight.yml"
    playbook.write_text(
        yaml.safe_dump(
            [
                {
                    "hosts": "localhost",
                    "connection": "local",
                    "gather_facts": False,
                    "vars": {
                        "cu_install_prefix": f"{release}/",
                        "cu_app_services": ["brain"],
                    },
                    "tasks": [legacy_writer_task],
                }
            ],
            sort_keys=False,
        ),
        encoding="utf-8",
    )

    canonical = subprocess.run(
        ["ansible-playbook", "-i", "localhost,", str(playbook)],
        cwd=REPOSITORY_ROOT,
        capture_output=True,
        check=False,
        text=True,
    )
    assert canonical.returncode == 0, canonical.stdout + canonical.stderr

    (release / "brain" / "src" / "legacy_writer.py").write_text(
        "class DeleteDocumentationCells:\n    pass\n",
        encoding="utf-8",
    )
    legacy = subprocess.run(
        ["ansible-playbook", "-i", "localhost,", str(playbook)],
        cwd=REPOSITORY_ROOT,
        capture_output=True,
        check=False,
        text=True,
    )
    assert legacy.returncode != 0


@pytest.mark.parametrize("configured", [False, True], ids=["default", "override"])
def test_ansible_cutover_migration_uses_configured_credential_store(
    tmp_path: Path,
    configured: bool,
) -> None:
    cutover = yaml.safe_load(repository_text("infrastructure/ansible/playbooks/canonical_document_cutover.yml"))
    migration_task = playbook_task(
        cutover,
        "Reject legacy documentation data before canonical schema initialization (Apply migration 0031)",
    )
    credential_store = tmp_path / "custom-credential-store"
    invocation_log = tmp_path / "systemd-run.log"
    fake_systemd_run = tmp_path / "systemd-run"
    playbook = tmp_path / "cutover-migration.yml"

    write_executable(
        fake_systemd_run,
        '#!/bin/sh\nset -eu\nprintf \'%s\\n\' "$*" > "$SYSTEMD_RUN_LOG"\n',
    )
    playbook.write_text(
        yaml.safe_dump(
            [
                {
                    "hosts": "localhost",
                    "connection": "local",
                    "gather_facts": False,
                    "environment": {
                        "PATH": f"{tmp_path}:{{{{ lookup('env', 'PATH') }}}}",
                        "SYSTEMD_RUN_LOG": str(invocation_log),
                    },
                    "vars": ({"cu_credential_store_dir": str(credential_store)} if configured else {}),
                    "tasks": [migration_task],
                }
            ],
            sort_keys=False,
        ),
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
    invocation = invocation_log.read_text(encoding="utf-8")
    expected_store = credential_store if configured else Path("/etc/credstore.encrypted")
    assert f"LoadCredentialEncrypted=postgres_dsn:{expected_store}/postgres_dsn" in invocation


def test_ansible_combined_credentials_fact_redacts_secret_from_verbose_output(
    tmp_path: Path,
) -> None:
    deploy_one = yaml.safe_load(repository_text("infrastructure/ansible/roles/cu_service/tasks/deploy_one.yml"))
    credentials_task = mapping_named(
        as_sequence(deploy_one, label="deploy_one"),
        "{{ svc }} - Build combined credentials list",
        label="deploy_one",
    )
    secret = "credential-fixture-must-not-appear-in-verbose-ansible-output"
    playbook = tmp_path / "combined-credentials.yml"
    playbook.write_text(
        yaml.safe_dump(
            [
                {
                    "hosts": "localhost",
                    "connection": "local",
                    "gather_facts": False,
                    "vars": {
                        "svc": "brain",
                        "svc_cfg": {"credentials": []},
                        "cu_shared_credentials": [{"name": "cu_project_secret", "value": secret}],
                    },
                    "tasks": [credentials_task],
                }
            ],
            sort_keys=False,
        ),
        encoding="utf-8",
    )

    result = subprocess.run(
        ["ansible-playbook", "-vv", "-i", "localhost,", str(playbook)],
        cwd=REPOSITORY_ROOT,
        capture_output=True,
        check=False,
        text=True,
    )

    assert result.returncode == 0, result.stdout + result.stderr
    assert credentials_task["no_log"] is True
    assert secret not in result.stdout + result.stderr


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
def test_ansible_retired_forge_mcp_unit_state_matrix_converges(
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
    assert "mask contextunity-forge-mcp.service" in commands or unit_file_state == "masked"

    second = subprocess.run(
        ["ansible-playbook", "-i", "localhost,", str(playbook)],
        cwd=REPOSITORY_ROOT,
        capture_output=True,
        check=False,
        text=True,
    )
    assert second.returncode == 0, second.stdout + second.stderr
    assert "changed=0" in second.stdout
