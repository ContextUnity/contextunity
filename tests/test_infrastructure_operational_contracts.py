"""Current local Compose and infrastructure operational contracts."""

from __future__ import annotations

import json
import os
import re
import subprocess
from collections.abc import Callable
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


LOCAL_DEV_PROFILE = "infrastructure/docker/local-dev.env"
REDIS_PASSWORD_FIXTURE = "Az09._~-Az09._~-"  # every character class redis_password_pattern admits


def compose_config(*options: str, **variables: str) -> subprocess.CompletedProcess[str]:
    """Resolve the shared Compose file offline with a non-loopback BIND_HOST."""
    return subprocess.run(
        ["docker", "compose", *options, "config", "--format", "json"],
        cwd=REPOSITORY_ROOT,
        env={
            "HOME": os.environ.get("HOME", ""),
            "PATH": os.environ["PATH"],
            "POSTGRES_USER": "operational_contract",
            "BIND_HOST": "0.0.0.0",
            **variables,
        },
        capture_output=True,
        check=False,
        text=True,
    )


def resolved_compose_config() -> dict[str, object]:
    result = compose_config("--env-file", LOCAL_DEV_PROFILE)

    assert result.returncode == 0, result.stderr
    return as_mapping(json.loads(result.stdout), label="resolved Compose config")


def local_dev_profile() -> dict[str, str]:
    entries = (line.partition("=") for line in repository_text(LOCAL_DEV_PROFILE).splitlines())
    return {key: value for key, _, value in entries if key and not key.startswith("#")}


def test_compose_starts_brain_after_migration() -> None:
    compose = resolved_compose_config()
    services = as_mapping(compose["services"], label="Compose services")
    brain_migrate = as_mapping(services["brain-migrate"], label="brain-migrate")
    brain = as_mapping(services["brain"], label="brain")
    postgres = as_mapping(services["postgres"], label="postgres")

    assert as_mapping(postgres["environment"], label="postgres environment") == {
        "POSTGRES_DB": "contextunity",
        "POSTGRES_PASSWORD": local_dev_profile()["POSTGRES_PASSWORD"],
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


def hermetic_deploy_script(tmp_path: Path) -> Path:
    """Copy deploy.sh into a temp tree whose inventory derives from hosts.yml.example."""
    script = tmp_path / "infrastructure/scripts/deploy.sh"
    inventory = tmp_path / "infrastructure/ansible/inventory/hosts.yml"
    script.parent.mkdir(parents=True)
    inventory.parent.mkdir(parents=True)
    write_executable(script, repository_text("infrastructure/scripts/deploy.sh"))
    inventory.write_text(repository_text("infrastructure/ansible/inventory/hosts.yml.example"), encoding="utf-8")
    return script


def deploy_with_fake_ansible(
    tmp_path: Path,
    arguments: list[str],
    *,
    playbook: str | None = None,
) -> tuple[subprocess.CompletedProcess[str], Path]:
    script = hermetic_deploy_script(tmp_path)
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
        [str(script), *arguments],
        cwd=tmp_path,
        env=environment,
        capture_output=True,
        check=False,
        text=True,
    )
    return result, invocation_log


def test_deploy_rejects_retired_document_cutover_before_ansible_invocation(tmp_path: Path) -> None:
    result, invocation_log = deploy_with_fake_ansible(tmp_path, ["canonical-document-cutover"])
    without_ansible = subprocess.run(
        ["/usr/bin/bash", str(tmp_path / "infrastructure/scripts/deploy.sh"), "canonical-document-cutover"],
        cwd=tmp_path,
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
    inventory = inventory_vars()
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
    # Ansible's `to_json` and `bool` filters, as used by the role templates.
    environment.filters["to_json"] = json.dumps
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
    variables = inventory_vars()
    rendered_config = render_ansible_template(
        "temporal/templates/production.yaml.j2",
        temporal_bind_ip="192.168.77.121",
        temporal_db_address="192.168.77.123",
        vault_temporal_db_password="vaulted-fixture",
    )
    config = as_mapping(yaml.safe_load(rendered_config), label="Temporal config")
    services = as_mapping(config["services"], label="Temporal services")
    environment = render_ansible_template(
        "temporal/templates/temporal.env.j2",
        temporal_bind_ip="192.168.77.121",
        log_level="INFO",
        vault_temporal_db_password="vaulted-fixture",
    )
    temporal_tasks = repository_text("infrastructure/ansible/roles/temporal/tasks/main.yml")
    common = repository_text("infrastructure/ansible/roles/common/tasks/main.yml")

    assert variables["temporal_bind_ip"] == "{{ ansible_host }}"
    assert {
        name: as_mapping(as_mapping(service, label=name)["rpc"], label=name)["bindOnIP"]
        for name, service in services.items()
    } == dict.fromkeys(("frontend", "history", "matching", "worker"), "192.168.77.121")
    assert "TEMPORAL_ADDRESS=192.168.77.121:7233" in environment
    assert "0.0.0.0" not in rendered_config + environment
    assert "archive/latest" not in temporal_tasks
    assert "checksum:" in temporal_tasks
    assert "ufw allow 5432" not in common
    assert "ufw allow 7233" not in common


@pytest.mark.parametrize(
    ("template", "variable", "env_key", "context"),
    [
        (
            "cu_service/templates/forge.env.j2",
            "vault_forge_session_secret",
            "FORGE_SESSION_SECRET",
            {"svc_install_dir": "/x"},
        ),
        (
            "temporal/templates/temporal.env.j2",
            "vault_temporal_db_password",
            "TEMPORAL_DB_PASSWORD",
            {"temporal_bind_ip": "x"},
        ),
    ],
)
def test_ansible_env_templates_require_vaulted_secrets(
    template: str, variable: str, env_key: str, context: dict[str, object]
) -> None:
    from jinja2 import UndefinedError

    rendered = render_ansible_template(template, **context, **{variable: "vaulted-fixture"})

    assert f"{env_key}=vaulted-fixture" in rendered.splitlines()
    with pytest.raises(UndefinedError, match=variable):
        render_ansible_template(template, **context)
    if env_key == "FORGE_SESSION_SECRET":  # Deployed Forge serves native HTTPS with its per-service cert.
        assert {"FORGE_HTTP_TLS_MODE=native", "FORGE_HTTP_TLS_CERT_FILE=/x/certs/forge.crt"} <= set(rendered.split())
        assert "FORGE_HTTP_TLS_KEY_FILE=/x/certs/forge.key" in rendered.splitlines()


ANSIBLE_ROOT = REPOSITORY_ROOT / "infrastructure/ansible"
ANSIBLE_TASK_FILES = sorted([*ANSIBLE_ROOT.glob("roles/*/tasks/*.yml"), *ANSIBLE_ROOT.glob("playbooks/*.yml")])
INCLUDE_ACTIONS = frozenset({"include_tasks", "include_role"})


def ansible_tasks(path: Path) -> list[dict[str, object]]:
    document = as_sequence(yaml.safe_load(path.read_text(encoding="utf-8")), label=str(path))
    if path.parent.name != "playbooks":
        return [as_mapping(task, label=str(path)) for task in document]
    plays = [as_mapping(play, label=str(path)) for play in document]
    return [
        as_mapping(task, label=str(path))
        for play in plays
        for section in ("pre_tasks", "tasks", "post_tasks")
        for task in as_sequence(play.get(section, []), label=f"{path}:{section}")
    ]


def inventory_vars() -> dict[str, object]:
    path = "infrastructure/ansible/inventory/group_vars/all/vars.yml"
    return as_mapping(yaml.safe_load(repository_text(path)), label="inventory vars")


def role_tasks(role: str) -> dict[str, dict[str, object]]:
    return {str(task["name"]): task for task in ansible_tasks(ANSIBLE_ROOT / f"roles/{role}/tasks/main.yml")}


def undeclared_escalation(tasks: list[dict[str, object]], label: str) -> list[str]:
    missing: list[str] = []
    for task in tasks:
        if "become" in task or INCLUDE_ACTIONS & task.keys():
            continue
        if "block" in task:
            nested = [as_mapping(item, label=label) for item in as_sequence(task["block"], label=label)]
            missing.extend(undeclared_escalation(nested, label))
            continue
        missing.append(f"{label}: {task.get('name')}")
    return missing


def test_every_ansible_task_declares_privilege_escalation() -> None:
    task_files = {path: ansible_tasks(path) for path in ANSIBLE_TASK_FILES}
    # Ansible rejects `become` on includes; a file included with `apply: {become: ...}` inherits it.
    escalated_includes = {
        path.parent / str(include["file"])
        for path, tasks in task_files.items()
        for task in tasks
        if is_object_dict(include := task.get("include_tasks"))
        and is_object_dict(applied := include.get("apply"))
        and "become" in applied
    }
    missing = [
        finding
        for path, tasks in task_files.items()
        if path not in escalated_includes
        for finding in undeclared_escalation(tasks, str(path.relative_to(ANSIBLE_ROOT)))
    ]

    assert ANSIBLE_ROOT / "roles/redis/tasks/firewall.yml" in escalated_includes
    assert missing == []


def test_secret_bearing_ansible_tasks_hide_output_and_diff() -> None:
    secret_reference = re.compile(r"\b(?:vault_\w+|shield_master_key|\w*password\w*|\w*secret\w*)\b")
    unguarded: list[str] = []
    for path in ANSIBLE_TASK_FILES:
        for task in ansible_tasks(path):
            body = {key: value for key, value in task.items() if key != "name"}
            template = task.get("template")
            env_file = is_object_dict(template) and str(template["dest"]).endswith(".env")
            if INCLUDE_ACTIONS & task.keys() or not (env_file or secret_reference.search(str(body))):
                continue
            if task.get("no_log") is not True or (env_file and task.get("diff") is not False):
                unguarded.append(f"{path.relative_to(ANSIBLE_ROOT)}: {task.get('name')}")

    assert unguarded == []


def test_ansible_roles_require_vaulted_secrets_without_defaults() -> None:
    secret_default = re.compile(r"\b(?:vault_\w+|\w*(?:password|secret|master_key))\s*\|\s*default\(")
    sources = sorted(
        path
        for path in [*ANSIBLE_ROOT.glob("roles/**/*"), *ANSIBLE_ROOT.glob("playbooks/*.yml")]
        if path.suffix in {".yml", ".j2"}
    )
    offenders = [str(path) for path in sources if secret_default.search(path.read_text(encoding="utf-8"))]
    required = {
        "roles/postgres/tasks/main.yml": "vault_brain_db_password",
        "roles/redis/tasks/main.yml": "vault_redis_password",
        "roles/temporal/tasks/main.yml": "vault_temporal_db_password",
        "roles/cu_service/tasks/deploy_one.yml": "vault_forge_session_secret",
    }

    assert offenders == []
    for relative, variable in required.items():
        assert f"{variable} | length > 0" in (ANSIBLE_ROOT / relative).read_text(encoding="utf-8")


def test_compose_requires_secret_profile_and_keeps_stores_on_loopback() -> None:
    services = as_mapping(resolved_compose_config()["services"], label="Compose services")
    profile = local_dev_profile()
    redis = as_mapping(services["redis"], label="redis")

    secrets = ("POSTGRES_PASSWORD", "REDIS_PASSWORD", "FORGE_SESSION_SECRET")
    # Compose may report only the first missing variable, so each one is left out on its own.
    for name in secrets:
        without_it = compose_config(**{other: profile[other] for other in secrets if other != name})
        assert without_it.returncode != 0
        assert f"required variable {name} is missing a value" in without_it.stderr
    assert not re.search(r"(?:PASSWORD|SECRET)\w*:-[^}]", repository_text("docker-compose.yml"))
    for store in ("postgres", "redis", "temporal"):
        ports = as_sequence(as_mapping(services[store], label=store)["ports"], label=f"{store} ports")
        assert {as_mapping(port, label="port")["host_ip"] for port in ports} == {"127.0.0.1"}
    assert as_sequence(redis["command"], label="redis command")[-2:] == ["--requirepass", profile["REDIS_PASSWORD"]]
    environments = {
        name: as_mapping(as_mapping(service, label=name).get("environment", {}), label=name)
        for name, service in services.items()
    }
    redis_urls = {env["REDIS_URL"] for env in environments.values() if "REDIS_URL" in env}
    assert redis_urls == {f"redis://:{profile['REDIS_PASSWORD']}@redis:6379/0"}
    # Forge binds 0.0.0.0 inside the container; plaintext is the explicit local-dev posture (F-002).
    assert environments["forge"]["FORGE_HTTP_TLS_MODE"] == "local-dev-plaintext"


def test_tracked_local_dev_profile_owns_every_url_embedded_password_and_harnesses_enforce_url_safety() -> None:
    sources = ["docker-compose.yml", "infrastructure/docker/pytest-network.sh"]
    sources += [
        f"infrastructure/docker/compose.{name}.yml" for name in ("isolated-live-postgres", "worker-live-runtime")
    ]
    urls = [url for source in sources for url in re.findall(r"\w+://\S+", repository_text(source))]
    ignored = [
        subprocess.run(["git", "check-ignore", "--no-index", "-q", path], cwd=REPOSITORY_ROOT, check=False).returncode
        for path in (LOCAL_DEV_PROFILE, "infrastructure/docker/other.env", ".env")
    ]
    command = ["env", "-i", f"PATH={os.environ['PATH']}", "bash", "scripts/cu-docker.sh", "help"]
    harness = [
        subprocess.run(command[:3] + extra + command[3:], cwd=REPOSITORY_ROOT, capture_output=True, text=True)
        for extra in ([], ["REDIS_PASSWORD=example#password"])
    ]

    assert ignored == [1, 0, 0]
    assert {name for url in urls for name in re.findall(r"\$\{(\w*PASSWORD)", url)} == {
        name for name in local_dev_profile() if name.endswith("PASSWORD")
    }
    assert [result.returncode for result in harness] == [0, 2]
    assert "REDIS_PASSWORD must use only [A-Za-z0-9._~-]" in harness[1].stderr


def test_services_receive_redis_only_as_rediss_credential(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Rendered configs plus the redis_url credential resolve through the real core config loader."""
    from urllib.parse import urlsplit

    from contextunity.core.config.factory import load_service_config
    from contextunity.core.config.models import ServiceConfig
    from jinja2 import Environment, StrictUndefined

    variables = inventory_vars()
    shared = {
        str(as_mapping(item, label="credential")["name"]): str(as_mapping(item, label="credential")["value"])
        for item in as_sequence(variables["cu_shared_credentials"], label="cu_shared_credentials")
    }
    credential = (
        Environment(undefined=StrictUndefined)
        .from_string(shared["redis_url"])
        .render(vault_redis_password=REDIS_PASSWORD_FIXTURE, cu_redis_host="192.0.2.11")
    )
    redis_url = urlsplit(credential)
    credentials = tmp_path / "credentials"
    credentials.mkdir()
    (credentials / "redis_url").write_text(credential, encoding="utf-8")
    monkeypatch.setenv("CREDENTIALS_DIRECTORY", str(credentials))
    monkeypatch.delenv("REDIS_URL", raising=False)
    monkeypatch.delenv("REDIS_ENABLED", raising=False)
    ports = as_mapping(variables["service_ports"], label="service_ports")
    context = {"service_ports": ports, "log_level": "INFO", "ansible_default_ipv4": {"address": "192.0.2.21"}}
    context["svc_install_dir"] = "/opt/contextunity/svc"

    assert (redis_url.scheme, redis_url.hostname, redis_url.port) == ("rediss", "192.0.2.11", 6379)
    assert redis_url.password == REDIS_PASSWORD_FIXTURE
    for service in ("brain", "router", "worker", "forge", "shield"):
        rendered = render_ansible_template(f"cu_service/templates/{service}.yml.j2", **context)
        config_file = tmp_path / f"{service}.yml"
        config_file.write_text(rendered, encoding="utf-8")
        assert "redis" not in as_mapping(yaml.safe_load(rendered), label=service)
        assert load_service_config(ServiceConfig, service, config_path=config_file).redis.url == credential


def test_redis_requires_password_and_server_auth_tls_only() -> None:
    from jinja2 import UndefinedError

    template = "redis/templates/contextunity.conf.j2"
    rendered = render_ansible_template(template, vault_redis_password=REDIS_PASSWORD_FIXTURE)
    directives = dict(line.split(" ", 1) for line in rendered.splitlines() if line and not line.startswith("#"))
    tasks = role_tasks("redis")
    config = tasks["Configure Redis password authentication and TLS-only listener"]
    variables = repository_text("infrastructure/ansible/inventory/group_vars/all/vars.yml")
    pattern = str(inventory_vars()["redis_password_pattern"])
    # 16 safe characters plus one that would need quoting in redis.conf or escaping in a URL.
    unsafe = [f"{'x' * 16}{char}" for char in " \"'\\\n@/:#%"]

    password_check = as_mapping(tasks["Require vaulted Redis password"]["assert"], label="assert")
    assert "vault_redis_password is match(redis_password_pattern)" in as_sequence(password_check["that"], label="that")
    assert re.match(pattern, REDIS_PASSWORD_FIXTURE)
    assert [password for password in [*unsafe, "x" * 15] if re.match(pattern, password)] == []
    assert directives == {
        "requirepass": REDIS_PASSWORD_FIXTURE,
        "port": "0",
        "tls-port": "6379",
        "tls-cert-file": "/etc/redis/tls/redis.crt",
        "tls-key-file": "/etc/redis/tls/redis.key",
        "tls-ca-cert-file": "/etc/redis/tls/ca.crt",
        "tls-auth-clients": "no",
    }
    with pytest.raises(UndefinedError, match="vault_redis_password"):
        render_ansible_template(template)
    assert as_mapping(config["template"], label="template")["mode"] == "0640"
    assert (config["no_log"], config["diff"]) == (True, False)
    assert tasks["Load ContextUnity Redis settings last"]["lineinfile"] == {
        "path": "/etc/redis/redis.conf",
        "line": "include /etc/redis/contextunity.conf",
        "insertafter": "EOF",
    }
    assert "@{{ cu_redis_host }}:6379/0" in variables


@pytest.mark.parametrize(
    ("host", "san", "accepted"),
    [
        ("192.0.2.11", "DNS:redis, IP Address:192.0.2.11", True),
        ("192.0.2.11", "DNS:192.0.2.11", False),
        ("192.0.2.11", "IP Address:192.0.2.110", False),
        ("redis.internal", "IP Address:192.0.2.11, DNS:redis.internal", True),
        ("redis.internal", "DNS:redis.internal.example, IP Address:192.0.2.11", False),
    ],
)
def test_redis_certificate_san_check_matches_client_hostname_rules(host: str, san: str, accepted: bool) -> None:
    """Evaluate the role's SAN assertion with Ansible's match/search/regex_escape semantics."""
    from jinja2 import Environment, StrictUndefined

    task = role_tasks("redis")["Require the Redis certificate to name every client redis_url host"]

    environment = Environment(undefined=StrictUndefined)

    def match(value: str, pattern: str) -> bool:
        return re.match(pattern, value) is not None

    def search(value: str, pattern: str, multiline: bool = False) -> bool:
        return re.search(pattern, value, re.M if multiline else 0) is not None

    ansible_tests: dict[str, Callable[..., bool]] = {"match": match, "search": search}
    environment.tests.update(ansible_tests)
    environment.filters["regex_escape"] = re.escape
    task_vars = as_mapping(task["vars"], label="vars")
    context: dict[str, object] = {
        "item": "cu-a",
        "hostvars": {"cu-a": {"cu_redis_host": host}},
        "redis_certificate_san": {"stdout": f"X509v3 Subject Alternative Name: \n    {san}"},
    }
    for name in ("redis_client_host", "redis_expected_san"):
        context[name] = environment.from_string(str(task_vars[name])).render(context)
    conditions = as_sequence(as_mapping(task["assert"], label="assert")["that"], label="that")

    assert task["loop"] == "{{ groups['cu_app'] | default([]) }}"
    assert all(environment.compile_expression(str(condition))(context) for condition in conditions) is accepted


def test_postgres_listens_on_declared_interfaces_with_hostssl_remote_rules() -> None:
    from jinja2 import Environment, StrictUndefined

    variables = inventory_vars()
    tasks = role_tasks("postgres")
    remove = as_mapping(
        tasks["Remove remote pg_hba rules that are not hostssl scram-sha-256"]["lineinfile"], label="remove"
    )
    allow = as_mapping(
        tasks["Allow declared remote clients over hostssl with scram-sha-256"]["blockinfile"], label="allow"
    )
    block = (
        Environment(undefined=StrictUndefined, trim_blocks=True)
        .from_string(str(allow["block"]))
        .render(postgres_client_hosts=["cu-brain"], hostvars={"cu-brain": {"ansible_host": "192.0.2.21"}})
    )
    permissive = [
        "host    all    all    192.168.77.0/24    scram-sha-256",
        "   host all all 10.0.0.0/8 md5",
        "hostnossl all all 0.0.0.0/0 scram-sha-256",
        "hostgssenc all all 192.0.2.0/24 scram-sha-256",
        "hostssl all all 0.0.0.0/0 trust",
        "hostssl all all 192.0.2.21/32 scram-sha-256 clientcert=verify-ca",
    ]
    kept = [
        "# host all all 0.0.0.0/0 trust",
        "host    all             all             127.0.0.1/32            scram-sha-256",
        "host    all             all             ::1/128                 scram-sha-256",
        *block.splitlines(),
    ]

    assert variables["postgres_listen_addresses"] == "127.0.0.1,{{ ansible_host }}"
    assert as_mapping(tasks["Enable PostgreSQL SSL"]["lineinfile"], label="ssl")["line"] == "ssl = on"
    assert block.splitlines() == ["hostssl all all 192.0.2.21/32 scram-sha-256"]
    assert remove["state"] == "absent"
    assert [line for line in [*permissive, *kept] if re.search(str(remove["regexp"]), line)] == permissive
