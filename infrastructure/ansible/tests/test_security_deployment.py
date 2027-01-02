"""Hermetic Ansible contracts for store exposure, platform PKI, Temporal mTLS and tenant registration."""

from __future__ import annotations

import json
import os
import pwd
import re
import shutil
import stat
import subprocess
import sys
from collections.abc import Mapping
from pathlib import Path

import pytest
import yaml
from contextunity.core.narrowing import as_json_dict, as_json_dict_list, as_str_list
from contextunity.worker.config import WorkerConfig

ROOT = Path(__file__).resolve().parents[3]
ANSIBLE = ROOT / "infrastructure/ansible"


def test_redis_firewall_is_inventory_scoped_and_removes_broad_rule() -> None:
    inventory = yaml.safe_load((ANSIBLE / "inventory/hosts.yml.example").read_text(encoding="utf-8"))
    hostvars = inventory["all"]["hosts"]
    app_hosts = inventory["all"]["children"]["cu_app"]["hosts"]
    redis_host = hostvars["cu-infra"]
    expected_clients = {hostvars[name]["ansible_host"] for name in app_hosts}
    assert len(expected_clients) == len(app_hosts) == 5
    assert redis_host["ansible_host"] not in expected_clients
    assert hostvars["cu-data"]["ansible_host"] not in expected_clients

    variables = yaml.safe_load((ANSIBLE / "inventory/group_vars/all/vars.yml").read_text(encoding="utf-8"))
    assert variables["redis_bind"].replace("{{ ansible_host }}", redis_host["ansible_host"]) == "127.0.0.1 192.0.2.11"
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
        f"Path({str(marker)!r}).write_text(sys.stdin.read() if '-' in sys.argv else '')\n"
        "print('HMAC Secret: generated-hmac-secret')\n"
        "print('Admin Token: generated-admin-token')\n",
    )
    base["hmac_secret"] = provided_secret
    output = tmp_path / "private-registration.txt"
    run = run_registration(tmp_path, {**base, "registration_output_path": str(output)})

    assert run.returncode == 0, run.stdout + run.stderr
    assert marker.read_text(encoding="utf-8").strip() == provided_secret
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
        *(["--hmac-secret-file", "-"] if provided_secret else []),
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


PKI_SCRIPT = ROOT / "infrastructure/scripts/generate-certs.sh"
PKI_INVENTORY = """
all:
  hosts:
    cu-data: {ansible_host: 192.0.2.10, cu_data_services: [postgresql]}
    cu-infra: {ansible_host: 192.0.2.11, cu_data_services: [redis, temporal]}
    cu-brain: {ansible_host: 192.0.2.21, cu_data_host: db.internal, cu_redis_host: 192.0.2.11}
    cu-worker: {ansible_host: 192.0.2.23, cu_redis_host: redis.internal, cu_temporal_host: temporal.internal}
  children:
    cu_app:
      hosts: {cu-brain: {}, cu-worker: {}}
"""


def openssl(*args: str | Path) -> str:
    run = subprocess.run(["openssl", *map(str, args)], capture_output=True, check=False, text=True)
    assert run.returncode == 0, run.stderr
    return run.stdout


def generate_certs(cert_dir: Path, *inventory: Path) -> subprocess.CompletedProcess[str]:
    args = ["bash", str(PKI_SCRIPT), str(cert_dir), "2", *map(str, inventory)]
    return subprocess.run(args, capture_output=True, check=False, text=True)


def run_tasks(tmp_path: Path, tasks: list[object], variables: Mapping[str, object]) -> subprocess.CompletedProcess[str]:
    playbook = tmp_path / "tasks.yml"
    play = {"hosts": "localhost", "connection": "local", "gather_facts": False, "vars": dict(variables), "tasks": tasks}
    playbook.write_text(yaml.safe_dump([play]), encoding="utf-8")
    args = ["ansible-playbook", "-i", "localhost,", str(playbook)]
    return subprocess.run(args, cwd=ANSIBLE, capture_output=True, check=False, text=True)


def role_tasks(role: str) -> dict[str, dict[str, object]]:
    tasks = yaml.safe_load((ANSIBLE / f"roles/{role}/tasks/main.yml").read_text(encoding="utf-8"))
    return {task["name"]: task for task in tasks}


@pytest.mark.parametrize(
    ("with_inventory", "clients", "sans"),
    [
        pytest.param(
            True,
            {"cu-brain", "cu-worker", "cu-infra"},
            {
                "redis": {"IP Address:192.0.2.11", "DNS:redis.internal"},
                "postgres": {"IP Address:192.0.2.10", "DNS:db.internal", "DNS:cu-data"},
                "temporal": {"IP Address:192.0.2.11", "DNS:temporal.internal", "DNS:temporal"},
            },
            id="inventory",
        ),
        pytest.param(
            False,
            {"cu-brain", "cu-router", "cu-worker", "cu-shield", "cu-forge", "cu-infra"},
            {"redis": {"DNS:cu-infra"}, "postgres": {"DNS:cu-data"}, "temporal": {"DNS:temporal"}},
            id="positional-only",
        ),
    ],
)
def test_generated_pki_chains_to_a_real_ca(
    tmp_path: Path, with_inventory: bool, clients: set[str], sans: dict[str, set[str]]
) -> None:
    inventory = tmp_path / "hosts.yml"
    inventory.write_text(PKI_INVENTORY, encoding="utf-8")
    certs = tmp_path / "certs"

    run = generate_certs(certs, *([inventory] if with_inventory else []))

    assert run.returncode == 0, run.stdout + run.stderr
    assert "CA:TRUE" in openssl("x509", "-noout", "-ext", "basicConstraints", "-in", certs / "ca.crt")
    assert "Certificate Sign, CRL Sign" in openssl("x509", "-noout", "-ext", "keyUsage", "-in", certs / "ca.crt")
    assert {path.stem for path in certs.glob("clients/*.crt")} == clients
    for host in clients:
        cert = certs / f"clients/{host}.crt"
        openssl("verify", "-purpose", "sslclient", "-CAfile", certs / "ca.crt", cert)
        assert "Server Authentication" not in openssl("x509", "-noout", "-ext", "extendedKeyUsage", "-in", cert)
        assert f"subject=CN={host}," in openssl("x509", "-noout", "-subject", "-nameopt", "RFC2253", "-in", cert)
    for store, expected in sans.items():
        cert = certs / f"{store}.crt"
        openssl("verify", "-purpose", "sslserver", "-CAfile", certs / "ca.crt", cert)
        names = openssl("x509", "-noout", "-ext", "subjectAltName", "-in", cert)
        assert expected <= set(re.split(r",\s*", names.split("\n", 1)[1].strip()))
    for path in certs.rglob("*.*"):
        assert stat.S_IMODE(path.stat().st_mode) == (0o600 if path.suffix == ".key" else 0o644), path


@pytest.mark.parametrize(
    "inventory_text",
    [
        pytest.param(None, id="missing-file"),
        pytest.param("all: [unclosed", id="unparsable"),
        pytest.param(PKI_INVENTORY.replace("db.internal", '"{{ undeclared }}"'), id="templated-host"),
        pytest.param(PKI_INVENTORY.replace("[redis, temporal]", "[temporal]"), id="no-redis-host"),
        pytest.param(PKI_INVENTORY.replace("redis.internal", "192.0.2.999"), id="malformed-ipv4"),
        pytest.param(PKI_INVENTORY.replace("redis.internal", '"fe80::zz"'), id="malformed-ipv6"),
        pytest.param(PKI_INVENTORY.replace("cu-worker", "w" * 65), id="client-name-over-cn-limit"),
    ],
)
def test_pki_generation_fails_closed_without_partial_output(tmp_path: Path, inventory_text: str | None) -> None:
    inventory = tmp_path / "hosts.yml"
    if inventory_text is not None:
        inventory.write_text(inventory_text, encoding="utf-8")

    certs = tmp_path / "certs"
    assert generate_certs(certs, inventory).returncode != 0
    assert not certs.exists()

    certs.mkdir()
    (certs / "ca.crt").write_text("existing CA", encoding="utf-8")
    assert generate_certs(certs, inventory).returncode != 0
    assert {path.name: path.read_text(encoding="utf-8") for path in certs.iterdir()} == {"ca.crt": "existing CA"}


def test_pki_issues_client_certificates_for_nested_cu_app_groups(tmp_path: Path) -> None:
    inventory = tmp_path / "hosts.yml"
    nested = "      hosts: {cu-brain: {}}\n      children:\n        cu_workers:\n          hosts: {cu-worker: {}}\n"
    inventory.write_text(
        PKI_INVENTORY.replace("      hosts: {cu-brain: {}, cu-worker: {}}\n", nested), encoding="utf-8"
    )

    run = generate_certs(tmp_path / "certs", inventory)

    assert run.returncode == 0, run.stdout + run.stderr
    assert {path.stem for path in (tmp_path / "certs").glob("clients/*.crt")} == {"cu-brain", "cu-worker", "cu-infra"}


@pytest.mark.parametrize(("database_host", "accepted"), [("192.0.2.10", True), ("192.0.2.99", False)])
def test_postgres_serves_a_certificate_clients_can_verify(tmp_path: Path, database_host: str, accepted: bool) -> None:
    inventory = tmp_path / "hosts.yml"
    inventory.write_text(PKI_INVENTORY, encoding="utf-8")
    assert generate_certs(tmp_path / "certs", inventory).returncode == 0
    tasks = role_tasks("postgres")
    check = tasks["Require the PostgreSQL certificate to name every client database host"]
    check["loop"] = ["localhost"]
    read = {
        "command": f"openssl x509 -noout -ext subjectAltName -in {tmp_path}/certs/postgres.crt",
        "register": "postgres_certificate_san",
    }

    client = {"set_fact": {"cu_data_host": database_host}}

    run = run_tasks(tmp_path, [client, read, check], {"ansible_become": False})

    assert (run.returncode == 0) is accepted, run.stdout + run.stderr
    settings = str(tasks["Point PostgreSQL at the platform certificates"]["loop"])
    assert all(key in settings for key in ("ssl_cert_file", "ssl_key_file", "ssl_ca_file"))
    assert list(tasks.values())[-1]["meta"] == "flush_handlers"
    secrets = yaml.safe_load((ANSIBLE / "inventory/group_vars/all/secrets.yml.example").read_text(encoding="utf-8"))
    assert secrets["postgres_dsn"].endswith("?sslmode=verify-full&sslrootcert=/opt/contextunity/brain/certs/ca.crt")


def test_temporal_frontend_admits_only_client_certificates(tmp_path: Path) -> None:
    role = ANSIBLE / "roles/temporal"
    tasks = role_tasks("temporal")
    deploy = tasks["Deploy Temporal server config"]
    assert deploy["diff"] is False and deploy["no_log"] is True
    rendered = tmp_path / "production.yaml"
    template = {"src": str(role / "templates/production.yaml.j2"), "dest": str(rendered), "mode": "0600"}
    variables = {
        "temporal_bind_ip": "192.0.2.11",
        "temporal_db_address": "192.0.2.10",
        "vault_temporal_db_password": 'quo"te: #1',
    }

    run = run_tasks(tmp_path, [{"template": template}], variables)

    assert run.returncode == 0, run.stdout + run.stderr
    config = yaml.safe_load(rendered.read_text(encoding="utf-8"))
    for channel in ("frontend", "internode"):
        server = config["global"]["tls"][channel]["server"]
        assert server["requireClientAuth"] is True
        assert server["clientCaFiles"] == ["/etc/temporal/tls/ca.crt"]
    for store in config["persistence"]["datastores"].values():
        assert store["sql"]["password"] == 'quo"te: #1'
        assert store["sql"]["tls"]["enabled"] is True
        assert store["sql"]["tls"]["enableHostVerification"] is True
    assert {service["rpc"]["bindOnIP"] for service in config["services"].values()} == {"192.0.2.11"}
    sources = "".join(path.read_text(encoding="utf-8") for path in role.rglob("*") if path.is_file())
    assert "start-dev" not in sources and "0.0.0.0" not in sources
    for name in ("Check if default namespace exists", "Create default namespace"):
        flags = str(tasks[name]["vars"])
        assert "{{ temporal_cli_tls }}" in str(tasks[name]["command"])
        assert "--tls-cert-path /etc/temporal/tls/client.crt" in flags
        assert "--tls-key-path /etc/temporal/tls/client.key" in flags
    order = list(tasks)
    assert order.index("Apply Temporal restarts") < order.index("Check if default namespace exists")
    assert tasks["Apply Temporal restarts"]["meta"] == "flush_handlers"


# Mirrors temporal-sql-tool 1.27.2: setup-schema keeps a newer version; update-schema requires a version row.
FAKE_SQL_TOOL = """#!/bin/sh
state="$(dirname "$0")/$2.version"
case "$3" in
    setup-schema) [ -s "$state" ] || echo 0.0 >"$state" ;;
    update-schema) [ -s "$state" ] || exit 1; echo 1.0 >"$state"; echo UpdateSchemaTask done ;;
esac
"""


def test_temporal_redeploy_completes_an_interrupted_schema_setup(tmp_path: Path) -> None:
    tool = tmp_path / "temporal-sql-tool"
    tool.write_text(FAKE_SQL_TOOL, encoding="utf-8")
    tool.chmod(0o700)
    # temporal stopped after its version tables were created; temporal_visibility already holds a version.
    (tmp_path / "temporal_visibility.version").write_text("1.0\n", encoding="utf-8")
    schema = role_tasks("temporal")["Install and upgrade the Temporal SQL schema"]
    redirected = yaml.safe_load(yaml.safe_dump(schema).replace("/opt/temporal/bin/temporal-sql-tool", str(tool)))
    for task in as_json_dict_list(redirected["block"]):
        # The fixture host has no temporal account; the effective user is asserted separately.
        assert (task.pop("become"), task.pop("become_user")) == (True, "temporal")
    tables_exist = [{"item": db, "query_result": [{"ready": True}]} for db in ("temporal", "temporal_visibility")]
    variables = {
        "temporal_db_address": "192.0.2.10",
        "vault_temporal_db_password": "secret",
        "temporal_schema": {"results": tables_exist},
    }

    run = run_tasks(tmp_path, [redirected], variables)

    assert run.returncode == 0, run.stdout + run.stderr
    assert {path.stem: path.read_text(encoding="utf-8") for path in tmp_path.glob("*.version")} == {
        "temporal": "1.0\n",
        "temporal_visibility": "1.0\n",
    }


def test_temporal_executables_stay_outside_the_runtime_account() -> None:
    tasks = role_tasks("temporal")
    install = tasks["Create Temporal install directories"]
    assert install["loop"] == ["/opt/temporal", "/opt/temporal/bin"]
    modules = [
        as_json_dict(install["file"]),
        as_json_dict(tasks["Extract Temporal CLI"]["unarchive"]),
        as_json_dict(tasks["Extract Temporal server"]["unarchive"]),
    ]
    assert all((module["owner"], module["group"], module["mode"]) == ("root", "root", "0755") for module in modules)
    runtime_owned: set[str] = set()
    for task in tasks.values():
        file = as_json_dict(task.get("file"))
        if file.get("owner") == "temporal":
            runtime_owned.update(as_str_list(task.get("loop", [file["path"]])))
    assert runtime_owned and not any(path.startswith("/opt/temporal") for path in runtime_owned)
    schema = as_json_dict_list(tasks["Install and upgrade the Temporal SQL schema"]["block"])
    assert [(task["become"], task["become_user"]) for task in schema] == [(True, "temporal")] * 2


@pytest.mark.parametrize(
    ("archive_task", "binaries"),
    [
        pytest.param("Extract Temporal server", ("temporal-server", "temporal-sql-tool"), id="server"),
        pytest.param("Extract Temporal CLI", ("temporal",), id="cli"),
    ],
)
def test_temporal_redeploy_installs_binaries_from_a_cached_archive(
    tmp_path: Path, archive_task: str, binaries: tuple[str, ...]
) -> None:
    release, installed = tmp_path / "release", tmp_path / "bin"
    release.mkdir()
    installed.mkdir()
    for name in binaries:
        (release / name).write_text("pinned", encoding="utf-8")
        (release / name).chmod(0o755)
    archive = tmp_path / "release.tar.gz"
    subprocess.run(["tar", "-czf", str(archive), "-C", str(release), *binaries], check=True)
    # The checked archive is already cached, so the download reports no change on this run.
    task = role_tasks("temporal")[archive_task]
    task.pop("notify", None)
    task["become"] = False
    unarchive = as_json_dict(task["unarchive"])
    unarchive.update(src=str(archive), dest=str(installed))
    for key in ("owner", "group"):
        unarchive.pop(key)  # chown needs root; ownership is asserted separately

    def deploy(expected_changes: int) -> None:
        run = run_tasks(tmp_path, [task], {})
        assert run.returncode == 0, run.stdout + run.stderr
        assert f"changed={expected_changes} " in run.stdout, run.stdout
        assert {path.name: path.read_text(encoding="utf-8") for path in installed.iterdir()} == dict.fromkeys(
            binaries, "pinned"
        )

    deploy(1)
    deploy(0)
    (installed / binaries[-1]).unlink()
    deploy(1)


@pytest.mark.parametrize("grpc_tls", [True, False])
def test_worker_config_presents_its_client_certificate_to_temporal(tmp_path: Path, grpc_tls: bool) -> None:
    rendered = tmp_path / "worker.yml"
    template = {"src": str(ANSIBLE / "roles/cu_service/templates/worker.yml.j2"), "dest": str(rendered)}
    variables = {
        "grpc_tls_enabled": grpc_tls,
        "service_ports": {"worker": 50052, "brain": 50051, "router": 50050, "shield": 50054},
        "ansible_default_ipv4": {"address": "192.0.2.23"},
        "log_level": "INFO",
        "svc_install_dir": "/opt/contextunity/worker",
    }

    run = run_tasks(tmp_path, [{"template": template}], variables)

    assert run.returncode == 0, run.stdout + run.stderr
    config = WorkerConfig.model_validate(yaml.safe_load(rendered.read_text(encoding="utf-8")))
    certs = "/opt/contextunity/worker/certs"
    assert config.tls_enabled is grpc_tls
    assert config.temporal_tls_enabled is True
    assert config.temporal_tls_ca_cert == f"{certs}/ca.crt"
    assert config.temporal_tls_client_cert == f"{certs}/client.crt"
    assert config.temporal_tls_client_key == f"{certs}/client.key"
    assert config.temporal_tls_server_name == "temporal"


@pytest.mark.parametrize("grpc_tls", [True, False])
@pytest.mark.parametrize("service", ["brain", "worker", "router"])
def test_store_tls_material_is_deployed_independently_of_the_grpc_listener(
    tmp_path: Path, service: str, grpc_tls: bool
) -> None:
    source, install = tmp_path / "pki", tmp_path / "install"
    store_files = {"ca.crt": "ca.crt", "client.crt": "clients/localhost.crt", "client.key": "clients/localhost.key"}
    listener_files = {name: name for name in (f"{service}.crt", f"{service}.key")}
    for name in (*store_files.values(), *listener_files.values()):
        (source / name).parent.mkdir(parents=True, exist_ok=True)
        (source / name).write_text(name, encoding="utf-8")
    deploy = yaml.safe_load((ANSIBLE / "roles/cu_service/tasks/deploy_one.yml").read_text(encoding="utf-8"))
    include = next(task for task in deploy if task["name"] == "{{ svc }} - Deploy TLS certificates")
    include["include_tasks"] = str(tmp_path / "tls.yml")
    tls = yaml.safe_load((ANSIBLE / "roles/cu_service/tasks/tls.yml").read_text(encoding="utf-8"))
    for task in tls:
        task["become"] = False
        task.pop("notify", None)
        for module in ("file", "copy"):
            for key in ("owner", "group"):
                task.get(module, {}).pop(key, None)
    (tmp_path / "tls.yml").write_text(yaml.safe_dump(tls), encoding="utf-8")
    services = yaml.safe_load((ANSIBLE / "inventory/group_vars/all/vars.yml").read_text(encoding="utf-8"))
    variables = {
        "svc": service,
        "svc_cfg": {"credentials": services["cu_service_config"][service].get("credentials", [])},
        "svc_install_dir": str(install),
        "tls_cert_source_dir": str(source),
        "grpc_tls_enabled": grpc_tls,
    }

    run = run_tasks(tmp_path, [include], variables)

    assert run.returncode == 0, run.stdout + run.stderr
    expected: set[str] = set()
    if grpc_tls or service != "router":
        expected.update(store_files)
    if grpc_tls:
        expected.update(listener_files)
    assert {path.name for path in install.rglob("*") if path.is_file()} == expected
