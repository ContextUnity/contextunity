"""Current local Compose and infrastructure operational contracts."""

from __future__ import annotations

import json
import os
import subprocess
from pathlib import Path

import pytest
import yaml
from contextunity.core.types import is_object_dict, is_object_list

REPOSITORY_ROOT = Path(__file__).resolve().parents[1]


def repository_text(relative: str) -> str:
    return (REPOSITORY_ROOT / relative).read_text(encoding="utf-8")


def write_executable(path: Path, source: str) -> None:
    path.write_text(source, encoding="utf-8")
    path.chmod(0o755)


def as_mapping(value: object, *, label: str) -> dict[str, object]:
    if not is_object_dict(value):
        raise TypeError(f"{label} must be a mapping")
    return value


def as_sequence(value: object, *, label: str) -> list[object]:
    if not is_object_list(value):
        raise TypeError(f"{label} must be a sequence")
    return value


def resolved_compose_config() -> dict[str, object]:
    result = subprocess.run(
        ["docker", "compose", "config", "--format", "json"],
        cwd=REPOSITORY_ROOT,
        env={
            "HOME": os.environ.get("HOME", ""),
            "PATH": os.environ["PATH"],
            "POSTGRES_USER": "operational_contract",
        },
        capture_output=True,
        check=False,
        text=True,
    )

    assert result.returncode == 0, result.stderr
    return as_mapping(json.loads(result.stdout), label="resolved Compose config")


def test_compose_starts_brain_after_migration() -> None:
    compose = resolved_compose_config()
    services = as_mapping(compose["services"], label="Compose services")
    brain_migrate = as_mapping(services["brain-migrate"], label="brain-migrate")
    brain = as_mapping(services["brain"], label="brain")
    postgres = as_mapping(services["postgres"], label="postgres")

    assert as_mapping(postgres["environment"], label="postgres environment") == {
        "POSTGRES_DB": "contextunity",
        "POSTGRES_PASSWORD": "contextunity_dev",
        "POSTGRES_USER": "operational_contract",
    }
    assert as_mapping(brain_migrate["depends_on"], label="brain-migrate dependencies") == {
        "postgres": {"condition": "service_healthy", "required": True},
    }
    assert as_sequence(brain_migrate["command"], label="brain-migrate command") == [
        "alembic",
        "-c",
        "alembic.ini",
        "upgrade",
        "head",
    ]
    assert as_mapping(brain["depends_on"], label="brain dependencies") == {
        "brain-migrate": {
            "condition": "service_completed_successfully",
            "required": True,
        },
        "postgres": {"condition": "service_healthy", "required": True},
        "redis": {"condition": "service_healthy", "required": True},
        "shield": {"condition": "service_healthy", "required": True},
    }


def deploy_with_fake_ansible(
    tmp_path: Path,
    arguments: list[str],
    *,
    playbook: str | None = None,
) -> tuple[subprocess.CompletedProcess[str], Path]:
    fake_bin = tmp_path / "bin"
    fake_bin.mkdir()
    invocation_log = tmp_path / "ansible-invocation.log"
    write_executable(
        fake_bin / "ansible-playbook",
        '#!/bin/sh\nprintf "%s\\n" "$@" > "$ANSIBLE_INVOCATION_LOG"\n',
    )
    environment = {
        "ANSIBLE_INVOCATION_LOG": str(invocation_log),
        "PATH": f"{fake_bin}:{os.environ['PATH']}",
    }
    if playbook is not None:
        environment["PLAYBOOK"] = playbook

    result = subprocess.run(
        [str(REPOSITORY_ROOT / "infrastructure/scripts/deploy.sh"), *arguments],
        cwd=REPOSITORY_ROOT,
        env=environment,
        capture_output=True,
        check=False,
        text=True,
    )
    return result, invocation_log


def test_deploy_rejects_retired_document_cutover_before_ansible_invocation(tmp_path: Path) -> None:
    result, invocation_log = deploy_with_fake_ansible(tmp_path, ["canonical-document-cutover"])
    without_ansible = subprocess.run(
        ["/usr/bin/bash", str(REPOSITORY_ROOT / "infrastructure/scripts/deploy.sh"), "canonical-document-cutover"],
        cwd=REPOSITORY_ROOT,
        env={"PATH": str(tmp_path)},
        capture_output=True,
        check=False,
        text=True,
    )

    assert result.returncode != 0
    assert "canonical-document-cutover" in result.stderr
    assert not invocation_log.exists()
    assert without_ansible.returncode != 0
    assert "canonical-document-cutover" in without_ansible.stderr
    assert "ansible-playbook not found" not in without_ansible.stdout


@pytest.mark.parametrize(
    ("arguments", "playbook", "expected_invocation"),
    [
        ([], None, ["-i", "inventory/hosts.yml", "playbooks/site.yml"]),
        (
            ["--tags", "app", "--limit", "cu-services"],
            None,
            [
                "-i",
                "inventory/hosts.yml",
                "playbooks/site.yml",
                "--tags",
                "app",
                "--limit",
                "cu-services",
            ],
        ),
        ([], "deploy.yml", ["-i", "inventory/hosts.yml", "playbooks/deploy.yml"]),
    ],
)
def test_deploy_forwards_normal_playbook_and_supported_options(
    tmp_path: Path,
    arguments: list[str],
    playbook: str | None,
    expected_invocation: list[str],
) -> None:
    result, invocation_log = deploy_with_fake_ansible(tmp_path, arguments, playbook=playbook)

    assert result.returncode == 0, result.stderr
    assert invocation_log.read_text(encoding="utf-8").splitlines() == expected_invocation


def test_tracked_kilo_mcp_config_contains_no_literal_credentials() -> None:
    sensitive = ("SECRET", "TOKEN", "PASSWORD", "API_KEY", "BEARER")
    violations: list[str] = []
    tracked_paths = subprocess.run(
        ["git", "ls-files", "-z", "--", ".kilo"],
        cwd=REPOSITORY_ROOT,
        capture_output=True,
        check=True,
        text=True,
    ).stdout.split("\0")
    for relative_path in tracked_paths:
        if not relative_path.endswith(".json"):
            continue
        path = REPOSITORY_ROOT / relative_path
        payload: object = json.loads(path.read_text(encoding="utf-8"))
        stack: list[object] = [payload]
        while stack:
            value = stack.pop()
            if is_object_dict(value):
                mapping = as_mapping(value, label="json object")
                environment = mapping.get("environment")
                if is_object_dict(environment):
                    env_map = as_mapping(environment, label="environment")
                    for key, raw in env_map.items():
                        credential_key = any(part in key.upper() for part in sensitive)
                        credential_value = (
                            isinstance(raw, str)
                            and len(raw) >= 32
                            and all(char.isalnum() or char in "_-" for char in raw)
                        )
                        if credential_key or credential_value:
                            violations.append(f"{path.relative_to(REPOSITORY_ROOT)}:{key}")
                stack.extend(list(mapping.values()))
            elif is_object_list(value):
                stack.extend(as_sequence(value, label="json array"))

    assert not violations


def test_ansible_inventory_parses_canonical_service_structure() -> None:
    inventory = as_mapping(
        yaml.safe_load(repository_text("infrastructure/ansible/inventory/group_vars/all/vars.yml")),
        label="inventory vars",
    )
    service_config = as_mapping(inventory["cu_service_config"], label="cu_service_config")
    forge = as_mapping(service_config["forge"], label="forge")
    description = forge["description"]

    assert "shield" in service_config
    assert isinstance(description, str)
    assert "MCP" not in description


def test_ansible_rotates_encrypted_credentials_atomically() -> None:
    provisioning = repository_text("infrastructure/ansible/roles/cu_service/tasks/provision_credentials.yml")

    assert "creates:" not in provisioning
    assert 'stdin: "{{ item.value }}"' in provisioning
    assert "stdin_add_newline: false" in provisioning
    assert "decrypt" in provisioning
    assert "cmp -s" in provisioning
    assert "mktemp" in provisioning
    assert "mv -f" in provisioning
    assert "Reject credentials with conflicting values" in provisioning
    assert "existing.get('value', credential.value)" in provisioning


def render_ansible_template(relative: str, **variables: object) -> str:
    from jinja2 import Environment, StrictUndefined

    environment = Environment(undefined=StrictUndefined, autoescape=False)
    # Ansible's `bool` filter, as used by the role templates.
    environment.filters["bool"] = lambda value: str(value).strip().lower() in {"1", "true", "yes", "on"}
    return environment.from_string(repository_text(f"infrastructure/ansible/roles/{relative}")).render(**variables)


def test_deployed_shield_selects_persistent_secret_backend() -> None:
    from contextunity.shield.config import SecretBackendType, ShieldConfig

    compose_services = as_mapping(resolved_compose_config()["services"], label="Compose services")
    compose_shield = as_mapping(compose_services["shield"], label="shield")
    compose_env = as_mapping(compose_shield["environment"], label="shield environment")
    rendered = render_ansible_template(
        "cu_service/templates/shield.yml.j2",
        service_ports={"shield": 50054},
        log_level="INFO",
        ansible_default_ipv4={"address": "192.168.77.122"},
    )
    ansible_config = ShieldConfig.model_validate(yaml.safe_load(rendered))

    assert compose_env["SHIELD_SECRET_BACKEND"] == SecretBackendType.SQLITE
    assert ansible_config.shield_secret_backend == SecretBackendType.SQLITE


def test_ansible_temporal_and_postgres_are_internal_only() -> None:
    variables = as_mapping(
        yaml.safe_load(repository_text("infrastructure/ansible/inventory/group_vars/all/vars.yml")),
        label="inventory vars",
    )
    unit = render_ansible_template(
        "temporal/templates/temporal.service.j2", temporal_bind_ip="192.168.77.121", log_level="INFO"
    )
    environment = render_ansible_template(
        "temporal/templates/temporal.env.j2", temporal_bind_ip="192.168.77.121", log_level="INFO"
    )
    temporal_tasks = repository_text("infrastructure/ansible/roles/temporal/tasks/main.yml")
    common = repository_text("infrastructure/ansible/roles/common/tasks/main.yml")

    assert variables["temporal_bind_ip"] == "{{ ansible_host }}"
    assert "--ip 192.168.77.121" in unit
    assert "TEMPORAL_ADDRESS=192.168.77.121:7233" in environment
    assert "0.0.0.0" not in unit + environment
    assert "archive/latest" not in temporal_tasks
    assert "checksum:" in temporal_tasks
    assert "ufw allow 5432" not in common
    assert "ufw allow 7233" not in common
