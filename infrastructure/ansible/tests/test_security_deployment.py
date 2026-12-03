"""Hermetic Ansible contracts for Redis exposure and tenant registration output."""

from __future__ import annotations

import json
import os
import pwd
import re
import shutil
import stat
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[3]
ANSIBLE = ROOT / "infrastructure/ansible"


def test_redis_firewall_is_inventory_scoped_and_removes_broad_rule() -> None:
    inventory = yaml.safe_load((ANSIBLE / "inventory/hosts.yml").read_text(encoding="utf-8"))
    hostvars = inventory["all"]["hosts"]
    app_hosts = inventory["all"]["children"]["cu_app"]["hosts"]
    redis_host = hostvars["cu-infra"]
    expected_clients = {hostvars[name]["ansible_host"] for name in app_hosts}
    assert len(expected_clients) == len(app_hosts) == 5
    assert redis_host["ansible_host"] not in expected_clients
    assert hostvars["cu-data"]["ansible_host"] not in expected_clients
    assert hostvars["cu-projects"]["ansible_host"] not in expected_clients

    variables = yaml.safe_load((ANSIBLE / "inventory/group_vars/all/vars.yml").read_text(encoding="utf-8"))
    assert variables["redis_bind"].replace("{{ ansible_host }}", redis_host["ansible_host"]) == (
        "127.0.0.1 192.168.77.121"
    )
    common = yaml.safe_load((ANSIBLE / "roles/common/tasks/main.yml").read_text(encoding="utf-8"))
    assert "ufw allow 6379/tcp" not in str(common)

    redis_tasks = yaml.safe_load((ANSIBLE / "roles/redis/tasks/main.yml").read_text(encoding="utf-8"))
    assert next(task for task in redis_tasks if task["name"] == "Enable Redis protected-mode")["lineinfile"][
        "line"
    ] == ("protected-mode yes")
    firewall = yaml.safe_load((ANSIBLE / "roles/redis/tasks/firewall.yml").read_text(encoding="utf-8"))
    allow = next(task for task in firewall if task["name"] == "Allow Redis from each app host")
    remove = next(task for task in firewall if task["name"] == "Remove unrestricted Redis firewall rule")
    assert firewall.index(allow) < firewall.index(remove)
    assert allow["loop"] == "{{ groups['cu_app'] }}"
    assert allow["community.general.ufw"] == {
        "rule": "allow",
        "proto": "tcp",
        "port": "6379",
        "from_ip": "{{ hostvars[item].ansible_host }}",
    }
    assert remove["community.general.ufw"] == {"rule": "allow", "proto": "tcp", "port": "6379", "delete": True}
    assert all(re.fullmatch(r"(?:\d{1,3}\.){3}\d{1,3}", address) for address in expected_clients)


def test_redis_firewall_converges_from_unrestricted_rule(tmp_path: Path) -> None:
    fake_ufw = tmp_path / "ufw"
    state = tmp_path / "ufw-state"
    state.write_text("any\n", encoding="utf-8")
    fake_ufw.write_text(
        "#!/usr/bin/env python3\n"
        "import os, pathlib, sys\n"
        "state = pathlib.Path(os.environ['FAKE_UFW_STATE'])\n"
        "args = sys.argv[1:]\n"
        "rules = set(state.read_text().splitlines())\n"
        "if args == ['--version']:\n"
        "    print('ufw 0.36.2')\n"
        "elif args[:1] == ['status']:\n"
        "    print('Status: active\\nRules: ' + ','.join(sorted(rules)))\n"
        "else:\n"
        "    source = args[args.index('from') + 1]\n"
        "    if 'delete' in args:\n"
        "        rules.discard(source)\n"
        "    else:\n"
        "        rules.add(source)\n"
        "    state.write_text(''.join(rule + '\\n' for rule in sorted(rules)))\n",
        encoding="utf-8",
    )
    fake_ufw.chmod(0o755)
    inventory = tmp_path / "hosts.yml"
    inventory.write_text(
        "all:\n"
        "  hosts:\n"
        "    cu-infra: {ansible_host: 127.0.0.1}\n"
        "    cu-a: {ansible_host: 192.168.77.123}\n"
        "    cu-b: {ansible_host: 192.168.77.124}\n"
        "  children:\n"
        "    cu_app:\n"
        "      hosts:\n"
        "        cu-a: {}\n"
        "        cu-b: {}\n",
        encoding="utf-8",
    )
    playbook = tmp_path / "firewall.yml"
    playbook.write_text(
        "---\n"
        "- hosts: cu-infra\n"
        "  connection: local\n"
        "  gather_facts: false\n"
        "  become: false\n"
        "  environment:\n"
        f'    PATH: \'{tmp_path}:{{{{ lookup("env", "PATH") }}}}\'\n'
        f"    FAKE_UFW_STATE: '{state}'\n"
        "  tasks:\n"
        f"    - include_tasks: '{ANSIBLE / 'roles/redis/tasks/firewall.yml'}'\n",
        encoding="utf-8",
    )
    for first_run in (True, False):
        run = subprocess.run(
            ["ansible-playbook", "-i", str(inventory), str(playbook)],
            cwd=ANSIBLE,
            capture_output=True,
            check=False,
            text=True,
        )
        assert run.returncode == 0, run.stdout + run.stderr
        assert state.read_text(encoding="utf-8").splitlines() == ["192.168.77.123", "192.168.77.124"]
        if not first_run:
            assert "changed=0" in run.stdout


MASTER_KEY = "fixture-shield-master-key"


def registration_harness(
    tmp_path: Path, contextshield_body: str, *, store_owner: str | None = None
) -> dict[str, object]:
    """Build stub systemd-run, credstore, Shield install, and group_vars inventory; return extra vars."""
    shield = tmp_path / "install/shield"
    executable = shield / ".venv/bin/contextshield"
    executable.parent.mkdir(parents=True)
    executable.write_text(
        f"#!{sys.executable}\n"
        "import os, sys\n"
        "from pathlib import Path\n"
        "assert 'SHIELD_MASTER_KEY' not in os.environ\n"
        "key = Path(os.environ['CREDENTIALS_DIRECTORY'], 'shield_master_key').read_text()\n"
        f"assert key == {MASTER_KEY!r}\n" + contextshield_body,
        encoding="utf-8",
    )
    executable.chmod(0o755)
    credstore = tmp_path / "credstore"
    credstore.mkdir(mode=0o700)
    (credstore / "shield_master_key").write_text(MASTER_KEY, encoding="utf-8")
    (credstore / "shield_master_key").chmod(0o600)
    systemd_run = tmp_path / "systemd-run"
    systemd_run.write_text(
        f"#!{sys.executable}\n"
        "import json, os, shutil, subprocess, sys, tempfile\n"
        "from pathlib import Path\n"
        "args = sys.argv[1:]\n"
        "options, command = args[: args.index('--')], args[args.index('--') + 1 :]\n"
        f"Path({str(tmp_path / 'systemd-run.json')!r}).write_text(\n"
        "    json.dumps({'options': options, 'command': command, 'env': sorted(os.environ)})\n"
        ")\n"
        "prefix = '--property=LoadCredentialEncrypted=shield_master_key:'\n"
        "(source,) = [option[len(prefix) :] for option in options if option.startswith(prefix)]\n"
        "(workdir,) = [option.split('=', 1)[1] for option in options if option.startswith('--working-directory=')]\n"
        "with tempfile.TemporaryDirectory() as credentials:\n"
        "    shutil.copyfile(source, Path(credentials, 'shield_master_key'))\n"
        "    environment = {**os.environ, 'CREDENTIALS_DIRECTORY': credentials}\n"
        "    sys.exit(subprocess.run(command, cwd=workdir, env=environment).returncode)\n",
        encoding="utf-8",
    )
    systemd_run.chmod(0o755)
    group_vars = tmp_path / "inventory/group_vars/all.yml"
    group_vars.parent.mkdir(parents=True)
    group_vars.write_text(
        yaml.safe_dump(
            {
                "cu_credential_store_dir": str(credstore),
                "cu_credential_store_owner": store_owner or pwd.getpwuid(os.getuid()).pw_name,
                "cu_systemd_run_executable": str(systemd_run),
            }
        ),
        encoding="utf-8",
    )
    (tmp_path / "inventory/hosts.yml").write_text(
        yaml.safe_dump(
            {
                "all": {
                    "hosts": {
                        "cu-shield": {"ansible_connection": "local", "ansible_python_interpreter": sys.executable}
                    }
                }
            }
        ),
        encoding="utf-8",
    )
    return {
        "tenant_id": "test-project",
        "granted_services": "brain,router",
        "hmac_secret": "",
        "cu_install_prefix": f"{tmp_path / 'install'}/",
        "ansible_become": False,
    }


def run_registration(tmp_path: Path, extra_vars: dict[str, object]) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [
            "ansible-playbook",
            "-vv",
            "-i",
            str(tmp_path / "inventory/hosts.yml"),
            str(ANSIBLE / "playbooks/register_tenant.yml"),
            "-e",
            json.dumps(extra_vars),
        ],
        cwd=ANSIBLE,
        capture_output=True,
        check=False,
        text=True,
        env={**os.environ, "ANSIBLE_CONFIG": str(ANSIBLE / "ansible.cfg")},
    )


@pytest.mark.parametrize("provided_secret", ["", "provided-hmac-secret"])
def test_tenant_registration_hides_secrets_and_writes_private_controller_file(
    tmp_path: Path, provided_secret: str
) -> None:
    marker = tmp_path / "invoked"
    base = registration_harness(
        tmp_path,
        f"Path({str(marker)!r}).touch()\n"
        "print('HMAC Secret: generated-hmac-secret')\n"
        "print('Admin Token: generated-admin-token')\n",
    )
    base["hmac_secret"] = provided_secret
    output = tmp_path / "private-registration.txt"
    run = run_registration(tmp_path, {**base, "registration_output_path": str(output)})

    assert run.returncode == 0, run.stdout + run.stderr
    assert marker.exists()
    unit = json.loads((tmp_path / "systemd-run.json").read_text(encoding="utf-8"))
    assert {"--wait", "--pipe", "--uid=contextunity", "--gid=contextunity"} <= set(unit["options"])
    assert (
        f"--property=LoadCredentialEncrypted=shield_master_key:{tmp_path / 'credstore/shield_master_key'}"
        in unit["options"]
    )
    assert unit["command"] == [
        f"{tmp_path}/install/shield/.venv/bin/contextshield",
        "project-create",
        "test-project",
        "--services",
        "brain,router",
        *(["--hmac-secret", provided_secret] if provided_secret else []),
    ]
    assert MASTER_KEY not in json.dumps(unit)
    assert "SHIELD_MASTER_KEY" not in unit["env"]
    assert output.read_text(encoding="utf-8") == (
        "HMAC Secret: generated-hmac-secret\nAdmin Token: generated-admin-token\n"
    )
    assert stat.S_IMODE(output.stat().st_mode) == 0o600
    for secret in ("generated-hmac-secret", "generated-admin-token", MASTER_KEY, provided_secret):
        if secret:
            assert secret not in run.stdout + run.stderr

    shared_parent = tmp_path / "shared"
    shared_parent.mkdir()
    shared_parent.chmod(0o777)
    private_dir = tmp_path / "private-dir"
    private_dir.mkdir(mode=0o700)
    linked_parent = tmp_path / "linked-parent"
    linked_parent.symlink_to(private_dir, target_is_directory=True)
    marker.unlink()
    for rejected in (
        output,
        tmp_path / "missing-directory/registration.txt",
        shared_parent / "registration.txt",
        linked_parent / "registration.txt",
    ):
        result = run_registration(tmp_path, {**base, "registration_output_path": str(rejected)})
        assert result.returncode != 0
        assert not marker.exists()
    assert output.read_text(encoding="utf-8").startswith("HMAC Secret: generated-hmac-secret")
    assert not (shared_parent / "registration.txt").exists()
    assert not (private_dir / "registration.txt").exists()


@pytest.mark.parametrize("defect", ["missing", "not-owner", "readable"])
def test_tenant_registration_requires_encrypted_master_key_before_invocation(tmp_path: Path, defect: str) -> None:
    marker = tmp_path / "invoked"
    base = registration_harness(
        tmp_path, f"Path({str(marker)!r}).touch()\n", store_owner="root" if defect == "not-owner" else None
    )
    credential = tmp_path / "credstore/shield_master_key"
    if defect == "missing":
        credential.unlink()
    elif defect == "readable":
        credential.chmod(0o644)
    output = tmp_path / "registration.txt"
    run = run_registration(tmp_path, {**base, "registration_output_path": str(output)})

    assert run.returncode != 0
    assert "Encrypted shield_master_key credential is missing" in run.stdout
    assert not (tmp_path / "systemd-run.json").exists()
    assert not marker.exists()
    assert not output.exists()


def test_registration_output_replacement_does_not_follow_symlink(tmp_path: Path) -> None:
    output = tmp_path / "registration.txt"
    victim = tmp_path / "other-file.txt"
    victim.write_text("untouched", encoding="utf-8")
    base = registration_harness(
        tmp_path,
        f"output = Path({str(output)!r})\n"
        f"victim = Path({str(victim)!r})\n"
        "assert output.is_file()\n"
        "output.unlink()\n"
        "output.symlink_to(victim)\n"
        "print('HMAC Secret: fixture-hmac')\n",
    )
    run = run_registration(tmp_path, {**base, "granted_services": "brain", "registration_output_path": str(output)})

    assert run.returncode == 0, run.stdout + run.stderr
    assert "fixture-hmac" not in run.stdout + run.stderr
    assert victim.read_text(encoding="utf-8") == "untouched"
    assert not output.is_symlink()
    assert output.read_text(encoding="utf-8") == "HMAC Secret: fixture-hmac\n"
    assert output.stat().st_uid == os.getuid()
    assert stat.S_IMODE(output.stat().st_mode) == 0o600


@pytest.mark.parametrize(
    ("service", "expected_dependency"),
    [
        ("brain", "google-cloud-aiplatform=="),
        ("router", "google-cloud-aiplatform=="),
        ("shield", "redis=="),
        ("worker", "redis=="),
        ("forge", "grid-view-spec=="),
    ],
)
def test_service_exports_are_locked_hashed_and_include_selected_extras(service: str, expected_dependency: str) -> None:
    variables = yaml.safe_load((ANSIBLE / "inventory/group_vars/all/vars.yml").read_text(encoding="utf-8"))
    args = [
        "uv",
        "export",
        "--offline",
        "--locked",
        "--package",
        f"contextunity-{service}",
        *(f"--extra={extra}" for extra in variables["cu_service_extras"].get(service, [])),
        "--no-dev",
        "--no-emit-workspace",
        "--no-emit-local",
        "--no-header",
        "--no-annotate",
    ]
    exported = subprocess.run(args, cwd=ROOT, capture_output=True, check=False, text=True)
    assert exported.returncode == 0, exported.stderr
    assert expected_dependency in exported.stdout
    assert "--hash=sha256:" in exported.stdout
    assert not re.search(r"^contextunity-(?:core|brain|router|shield|worker|forge)==", exported.stdout, re.MULTILINE)


def test_stale_workspace_lock_blocks_export(tmp_path: Path) -> None:
    root_manifest = ROOT / "pyproject.toml"
    source = root_manifest.read_text(encoding="utf-8")
    fixture_root = tmp_path / "root"
    fixture_root.mkdir(parents=True)
    shutil.copy2(root_manifest, fixture_root / "pyproject.toml")
    shutil.copy2(ROOT / "uv.lock", fixture_root / "uv.lock")
    for member in (
        "packages/core",
        "packages/cli",
        "packages/django",
        "services/brain",
        "services/router",
        "services/worker",
        "services/shield",
        "services/forge",
    ):
        target = fixture_root / member
        target.mkdir(parents=True)
        shutil.copy2(ROOT / member / "pyproject.toml", target / "pyproject.toml")
    assert '"hatchling>=1.26.3"' in source
    (fixture_root / "pyproject.toml").write_text(source.replace('"hatchling>=1.26.3"', '"hatchling>=999"'))
    exported = subprocess.run(
        ["uv", "export", "--offline", "--locked", "--only-group", "deploy-build", "--no-emit-local"],
        cwd=fixture_root,
        capture_output=True,
        check=False,
        text=True,
    )
    assert exported.returncode != 0
    assert "hatchling>=999" in exported.stderr

    (fixture_root / "uv.lock").unlink()
    missing = subprocess.run(
        ["uv", "export", "--offline", "--locked", "--only-group", "deploy-build", "--no-emit-local"],
        cwd=fixture_root,
        capture_output=True,
        check=False,
        text=True,
    )
    assert missing.returncode != 0


def test_ansible_install_requires_hashed_wheels_and_no_local_resolution() -> None:
    main = yaml.safe_load((ANSIBLE / "roles/contextunity/tasks/main.yml").read_text(encoding="utf-8"))
    deploy = yaml.safe_load((ANSIBLE / "roles/contextunity/tasks/deploy_service.yml").read_text(encoding="utf-8"))
    uv_role = yaml.safe_load((ANSIBLE / "roles/uv/tasks/main.yml").read_text(encoding="utf-8"))
    pinned_installer = next(task for task in uv_role if task["name"] == "Install pinned uv via installer")
    assert "https://astral.sh/uv/{{ cu_uv_version }}/install.sh" in pinned_installer["shell"]
    assert pinned_installer["when"] == (
        "installed_uv_version.rc != 0 or installed_uv_version.stdout != 'uv ' ~ cu_uv_version"
    )
    assert next(task for task in uv_role if task["name"] == "Require pinned uv version")["assert"]["that"] == (
        "uv_version.stdout == 'uv ' ~ cu_uv_version"
    )
    version_check = next(task for task in main if task["name"] == "Require controller uv version")
    remote_version_check = next(task for task in main if task["name"] == "Require remote uv version")
    build_export = next(task for task in main if task["name"] == "Export locked build dependencies on controller")
    assert main.index(remote_version_check) < main.index(build_export)
    assert main.index(version_check) < main.index(build_export)
    assert version_check["assert"]["that"] == "cu_controller_uv_version.stdout == 'uv ' ~ cu_uv_version"
    assert {"--offline", "--locked", "--only-group", "deploy-build"}.issubset(build_export["command"]["argv"])
    service_export = next(
        task for task in deploy if task["name"] == "{{ svc }} - Export locked runtime dependencies on controller"
    )
    assert "--locked" in service_export["command"]["argv"]
    remove_venv = next(task for task in deploy if task["name"] == "{{ svc }} - Remove old venv for clean install")
    assert deploy.index(service_export) < deploy.index(remove_venv)
    for name in ("Install hashed build dependencies", "Install hashed runtime dependencies"):
        task = next(task for task in deploy if task["name"] == f"{{{{ svc }}}} - {name}")
        assert {"--require-hashes", "--no-deps", "--no-build"}.issubset(task["command"]["argv"])
    for name in ("Build local core wheel without isolation", "Build local service wheel without isolation"):
        task = next(task for task in deploy if task["name"] == f"{{{{ svc }}}} - {name}")
        assert {"--offline", "--wheel", "--no-build-isolation"}.issubset(task["command"]["argv"])
    local_install = next(
        task
        for task in deploy
        if task["name"] == "{{ svc }} - Install local wheels without index or dependency resolution"
    )
    assert {"--no-index", "--no-deps", "--find-links"}.issubset(local_install["command"]["argv"])


def test_local_wheel_build_fails_without_locked_backend(tmp_path: Path) -> None:
    venv = tmp_path / "venv"
    created = subprocess.run(
        ["uv", "venv", "--offline", "--python", sys.executable, str(venv)],
        cwd=ROOT,
        capture_output=True,
        check=False,
        text=True,
    )
    assert created.returncode == 0, created.stderr
    built = subprocess.run(
        [
            "uv",
            "build",
            "--offline",
            "--wheel",
            "--no-build-isolation",
            "--no-build-logs",
            "--python",
            str(venv / "bin/python"),
            "--out-dir",
            str(tmp_path / "wheelhouse"),
            str(ROOT / "services/forge"),
        ],
        cwd=ROOT,
        capture_output=True,
        check=False,
        text=True,
    )
    assert built.returncode != 0
    assert "hatchling" in built.stderr.lower()
    assert not list((tmp_path / "wheelhouse").glob("*.whl"))
