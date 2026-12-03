"""Least-privilege contracts for service images and the Ansible control plane."""

from __future__ import annotations

import configparser
import re
import subprocess
import sys
from pathlib import Path
from types import ModuleType

import pytest
import yaml
from contextunity.core.types import is_object_dict, is_object_list

from tests.test_infrastructure_operational_contracts import (
    test_every_ansible_task_declares_privilege_escalation as assert_every_task_declares_escalation,
)
from tests.test_infrastructure_operational_contracts import undeclared_escalation

pytestmark = pytest.mark.contract

REPOSITORY_ROOT = Path(__file__).resolve().parents[1]
ANSIBLE_ROOT = REPOSITORY_ROOT / "infrastructure/ansible"
INVENTORY_EXAMPLE = ANSIBLE_ROOT / "inventory/hosts.yml.example"
PINNED_IMAGE = re.compile(r"[^\s:@]+(?::[^\s@]*\d+\.\d+\.\d+[^\s@]*|@sha256:[0-9a-f]{64})")
ROOT_USERS = frozenset({"", "root", "0", "0:0"})


def yaml_mappings(path: Path) -> list[dict[str, object]]:
    document = yaml.safe_load(path.read_text(encoding="utf-8"))
    assert is_object_list(document), path
    assert all(is_object_dict(item) for item in document), path
    return [item for item in document if is_object_dict(item)]


@pytest.mark.parametrize(
    ("dockerfile", "owned_data_dir", "guarded_volume"),
    [
        ("services/brain/Dockerfile", "/var/cache/contextunity/huggingface", None),
        ("services/forge/Dockerfile", "/data/forge", "/data/forge"),
        ("services/router/Dockerfile", None, None),
        ("services/shield/Dockerfile", "/data/shield", "/data/shield"),
        ("services/worker/Dockerfile", None, None),
        ("infrastructure/docker/Dockerfile.pytest", None, None),
    ],
)
def test_images_pin_external_bases_and_finish_as_non_root(
    dockerfile: str, owned_data_dir: str | None, guarded_volume: str | None
) -> None:
    source = (REPOSITORY_ROOT / dockerfile).read_text(encoding="utf-8")
    instructions = [line.split(maxsplit=1) for line in source.replace("\\\n", " ").splitlines()]
    instructions = [parts for parts in instructions if len(parts) == 2 and not parts[0].startswith("#")]
    stage_users: dict[str, str] = {}
    parents: set[str] = set()
    external_refs: list[str] = []
    current = ""
    for keyword, argument in instructions:
        words = argument.split()
        if keyword == "FROM":
            base = words[0]
            current = words[2] if len(words) == 3 else f"stage{len(stage_users)}"
            stage_users[current] = stage_users.get(base, "")
            if base in stage_users:
                parents.add(base)
            else:
                external_refs.append(base)
        elif keyword == "USER":
            stage_users[current] = argument.strip()
        elif keyword == "COPY" and words[0].startswith("--from="):
            source_ref = words[0].removeprefix("--from=")
            if source_ref not in stage_users:
                external_refs.append(source_ref)

    final_stages = [stage for stage in stage_users if stage not in parents]
    assert external_refs
    assert [ref for ref in external_refs if not PINNED_IMAGE.fullmatch(ref)] == []
    assert final_stages
    assert {stage: stage_users[stage] for stage in final_stages if stage_users[stage] in ROOT_USERS} == {}
    if owned_data_dir:
        assert re.search(rf"install -d -o (\S+) -g \1 (?:-m 07[0-7]0 )?{re.escape(owned_data_dir)}\b", source)
    entrypoints = [argument for keyword, argument in instructions if keyword == "ENTRYPOINT"]
    if guarded_volume:
        assert entrypoints[-1].startswith(f'["/usr/local/bin/data-dir-guard", "{guarded_volume}"')
    assert "local-dev-plaintext" not in source
    assert "FORGE_HTTP_TLS_MODE=" not in source


def test_ansible_config_verifies_host_keys_without_default_escalation() -> None:
    config = configparser.ConfigParser(interpolation=None)
    config.read(ANSIBLE_ROOT / "ansible.cfg", encoding="utf-8")

    assert config.getboolean("defaults", "host_key_checking") is True
    assert config.getboolean("privilege_escalation", "become", fallback=False) is False
    assert "forwardagent=yes" not in config.get("ssh_connection", "ssh_args", fallback="").lower()


def test_escalation_is_declared_only_by_tasks_and_handlers() -> None:
    plays = {path.name: yaml_mappings(path) for path in sorted(ANSIBLE_ROOT.glob("playbooks/*.yml"))}
    handlers = {
        str(path.relative_to(ANSIBLE_ROOT)): yaml_mappings(path)
        for path in sorted(ANSIBLE_ROOT.glob("roles/*/handlers/*.yml"))
    }

    assert {"site.yml", "deploy.yml", "status.yml", "set_root_password.yml"} <= plays.keys()
    assert [f"{name}: {play.get('name')}" for name, items in plays.items() for play in items if "become" in play] == []
    assert handlers
    assert [finding for name, items in handlers.items() for finding in undeclared_escalation(items, name)] == []
    # Without play or ansible.cfg escalation, every role/playbook task (blocks and
    # include `apply` honored) must escalate itself; T1's scan owns that rule.
    assert_every_task_declares_escalation()


def test_data_dir_guard_fails_closed_until_volume_is_writable(tmp_path: Path) -> None:
    guard = REPOSITORY_ROOT / "infrastructure/docker/data-dir-guard.sh"
    volume = tmp_path / "shield"
    volume.mkdir()
    (volume / "master.key").write_text("existing-key\n", encoding="utf-8")
    command = [str(guard), str(volume), "cat", str(volume / "master.key")]

    volume.chmod(0o500)
    try:
        blocked = subprocess.run(command, capture_output=True, text=True, check=False)
    finally:
        volume.chmod(0o700)
    migrated = subprocess.run(command, capture_output=True, text=True, check=False)

    assert (blocked.returncode, blocked.stdout) == (78, "")
    assert "--entrypoint chown <service> -R" in blocked.stderr
    assert (migrated.returncode, migrated.stdout) == (0, "existing-key\n")


def test_inventory_example_and_pulumi_generator_connect_as_the_same_non_root_user(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    inventory = yaml.safe_load(INVENTORY_EXAMPLE.read_text(encoding="utf-8"))
    assert is_object_dict(inventory) and is_object_dict(group := inventory["all"]) and is_object_dict(group["vars"])
    example_user = group["vars"]["ansible_user"]
    # The Pulumi SDK and providers live only in infrastructure/pulumi's own environment;
    # the inventory builder never calls them, so empty modules satisfy its imports.
    for provider in ("pulumi", "pulumi_proxmoxve", "pulumi_tls"):
        monkeypatch.setitem(sys.modules, provider, ModuleType(provider))
    from infrastructure.pulumi.modules.config import ContainerSpec, InfraConfig
    from infrastructure.pulumi.modules.inventory import _build_inventory  # pyright: ignore[reportPrivateUsage]

    config = InfraConfig(
        proxmox_node="pve",
        template_file_id="local:vztmpl/debian.tar.zst",
        storage_id="local-lvm",
        template_storage_id="local",
        bridge="vmbr0",
        gateway="192.0.2.1",
        subnet_mask="24",
        ssh_public_key=None,
        containers=[ContainerSpec(name="cu-brain", vmid=101, ip="192.0.2.21", services=["brain"])],
    )
    generated = _build_inventory(config)["all"]

    assert isinstance(example_user, str) and example_user not in ROOT_USERS
    assert is_object_dict(generated) and is_object_dict(generated_vars := generated["vars"])
    assert generated_vars["ansible_user"] == example_user


def test_only_the_inventory_example_is_tracked_and_real_inventory_is_ignored() -> None:
    def git(*args: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(["git", *args], cwd=REPOSITORY_ROOT, capture_output=True, text=True, check=False)

    tracked = git("ls-files", "--", "infrastructure/ansible/inventory").stdout.splitlines()
    host_inventories = {Path(path).name for path in tracked if Path(path).parent.name == "inventory"}

    assert host_inventories - {".gitignore"} == {"hosts.yml.example"}
    assert git("check-ignore", "-q", "infrastructure/ansible/inventory/hosts.yml").returncode == 0
    assert git("check-ignore", "-q", "infrastructure/ansible/inventory/hosts.yml.example").returncode == 1


def test_tls_deploys_a_client_certificate_keyed_by_inventory_host() -> None:
    tasks = yaml_mappings(ANSIBLE_ROOT / "roles/cu_service/tasks/tls.yml")
    loop = next(task["loop"] for task in tasks if "copy" in task and "loop" in task)
    assert is_object_list(loop)
    sources = {item["dest"]: item["src"] for item in loop if is_object_dict(item)}

    assert sources["client.crt"] == "clients/{{ inventory_hostname }}.crt"
    assert sources["client.key"] == "clients/{{ inventory_hostname }}.key"
