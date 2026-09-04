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
            "FORGE_DOC_ROOTS": "/workspace/docs",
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


def test_compose_blocks_writers_on_preflight_and_migration() -> None:
    compose = resolved_compose_config()
    services = as_mapping(compose["services"], label="Compose services")
    preflight = as_mapping(services["forge-document-preflight"], label="forge-document-preflight")
    brain_migrate = as_mapping(services["brain-migrate"], label="brain-migrate")
    brain = as_mapping(services["brain"], label="brain")
    forge_jobs = as_mapping(services["forge-jobs"], label="forge-jobs")
    postgres = as_mapping(services["postgres"], label="postgres")

    assert as_sequence(preflight["command"], label="forge-document-preflight command") == [
        "python",
        "-m",
        "contextunity.forge.documentation.preflight",
    ]
    assert (
        as_mapping(preflight["environment"], label="forge-document-preflight environment")["FORGE_DOC_ROOTS"]
        == "/workspace/docs"
    )
    assert as_mapping(postgres["environment"], label="postgres environment") == {
        "POSTGRES_DB": "contextunity",
        "POSTGRES_PASSWORD": "contextunity_dev",
        "POSTGRES_USER": "operational_contract",
    }
    assert as_mapping(brain_migrate["depends_on"], label="brain-migrate dependencies") == {
        "forge-document-preflight": {
            "condition": "service_completed_successfully",
            "required": True,
        },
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
    assert as_sequence(forge_jobs["command"], label="forge-jobs command") == [
        "python",
        "-m",
        "contextunity.forge",
        "jobs",
        "worker",
    ]
    assert as_mapping(forge_jobs["depends_on"], label="forge-jobs dependencies") == {
        "brain": {"condition": "service_healthy", "required": True},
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


@pytest.mark.parametrize(
    "service",
    [None, "brain-migrate", "worker", "brain", "forge", "forge-mcp", "forge-jobs"],
)
def test_compose_entrypoint_quiesces_every_document_writer_before_start(
    tmp_path: Path,
    service: str | None,
) -> None:
    fake_bin = tmp_path / "bin"
    fake_bin.mkdir()
    invocation_log = tmp_path / "docker-invocations.log"
    write_executable(
        fake_bin / "docker",
        '#!/bin/sh\nprintf "%s\\n" "$*" >> "$DOCKER_INVOCATION_LOG"\n',
    )
    command = [str(REPOSITORY_ROOT / "scripts/cu-docker.sh"), "start"]
    if service is not None:
        command.append(service)

    result = subprocess.run(
        command,
        cwd=REPOSITORY_ROOT,
        env={
            **os.environ,
            "PATH": f"{fake_bin}:{os.environ['PATH']}",
            "DOCKER_INVOCATION_LOG": str(invocation_log),
        },
        capture_output=True,
        check=False,
        text=True,
    )

    assert result.returncode == 0, result.stderr
    invocations = invocation_log.read_text(encoding="utf-8").splitlines()
    stop_index = next(index for index, value in enumerate(invocations) if " stop " in value)
    up_index = next(index for index, value in enumerate(invocations) if " up -d" in value)
    assert stop_index < up_index
    stop_invocation = invocations[stop_index]
    for writer in ("forge-jobs", "forge-mcp", "forge", "brain"):
        assert writer in stop_invocation


@pytest.mark.parametrize("failure_mode", ["stop-fails", "writer-remains-running"])
def test_compose_entrypoint_refuses_start_when_writer_quiescence_is_unproven(
    tmp_path: Path,
    failure_mode: str,
) -> None:
    fake_bin = tmp_path / "bin"
    fake_bin.mkdir()
    invocation_log = tmp_path / "docker-invocations.log"
    write_executable(
        fake_bin / "docker",
        """#!/bin/sh
printf "%s\\n" "$*" >> "$DOCKER_INVOCATION_LOG"
if [ "$DOCKER_FAILURE_MODE" = "stop-fails" ] && printf "%s" "$*" | grep -q " stop "; then
    exit 19
fi
if [ "$DOCKER_FAILURE_MODE" = "writer-remains-running" ] && printf "%s" "$*" | grep -q " ps --status running "; then
    printf "%s\\n" "forge-jobs"
fi
""",
    )

    result = subprocess.run(
        [str(REPOSITORY_ROOT / "scripts/cu-docker.sh"), "start"],
        cwd=REPOSITORY_ROOT,
        env={
            **os.environ,
            "PATH": f"{fake_bin}:{os.environ['PATH']}",
            "DOCKER_FAILURE_MODE": failure_mode,
            "DOCKER_INVOCATION_LOG": str(invocation_log),
        },
        capture_output=True,
        check=False,
        text=True,
    )

    assert result.returncode != 0
    invocations = invocation_log.read_text(encoding="utf-8").splitlines()
    assert not any(" up -d" in invocation for invocation in invocations)


def test_ansible_deploys_the_canonical_forge_jobs_worker() -> None:
    variables = repository_text("infrastructure/ansible/inventory/group_vars/all/vars.yml")
    compose = repository_text("docker-compose.yml")
    unit = repository_text("infrastructure/ansible/roles/cu_service/templates/extra_contextunity-forge-jobs.service.j2")

    assert "name: contextunity-forge-jobs" in variables
    assert "Requires=contextunity-brain.service" in unit
    assert "contextunity.forge jobs worker" in unit
    assert "LoadCredentialEncrypted=" in unit
    assert "cu_extra_unit_credentials.get(item.name, [])" in unit
    assert "forge_docs_service_bearer" in variables
    assert "forge_docs_service_bearer, value:" in variables
    assert "primary: false" in variables
    assert "credential.primary | default(true)" in repository_text(
        "infrastructure/ansible/roles/cu_service/tasks/deploy_one.yml"
    )
    assert "FORGE_DOCS_SERVICE_BEARER" in compose


def test_ansible_does_not_deploy_the_local_forge_mcp_server() -> None:
    ansible_root = REPOSITORY_ROOT / "infrastructure/ansible"
    ansible_sources = "\n".join(
        path.read_text(encoding="utf-8")
        for path in ansible_root.rglob("*")
        if path.is_file() and path.suffix in {".j2", ".sh", ".yaml", ".yml"}
    )
    variables = repository_text("infrastructure/ansible/inventory/group_vars/all/vars.yml")
    deploy_one = repository_text("infrastructure/ansible/roles/cu_service/tasks/deploy_one.yml")
    retirement = repository_text("infrastructure/ansible/roles/cu_service/tasks/retire_forge_mcp.yml")

    assert "name: contextunity-forge-mcp" not in variables
    assert "extra_contextunity-forge-mcp.service.j2" not in ansible_sources
    assert "retire_forge_mcp.yml" in deploy_one
    assert "ActiveState --value" in retirement
    assert "LoadState --value" in retirement
    assert "UnitFileState --value" in retirement
    assert "failed_when: false" not in retirement


def test_forge_environment_example_contains_only_local_monorepo_roots() -> None:
    example = repository_text("services/forge/.env.example")

    assert "FORGE_DOC_ROOTS=contextunity/docs" in example
    assert "planner/roadmap" not in example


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
    ports = as_mapping(inventory["service_ports"], label="service_ports")
    description = forge["description"]

    assert "shield" in service_config
    assert isinstance(description, str)
    assert "MCP" not in description
    assert "forge_mcp" not in ports
    assert "mcp_port" not in repository_text("infrastructure/ansible/roles/cu_service/templates/forge.yml.j2")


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
