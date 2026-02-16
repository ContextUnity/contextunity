"""Generate Ansible inventory from Pulumi-managed containers.

Produces a YAML inventory file that Ansible can consume directly.
Handles both per-service and all-in-one container topologies.
"""

from __future__ import annotations

from pathlib import Path

import pulumi
import yaml

from .config import InfraConfig


# Map service names to Ansible roles
_DATA_SERVICES = {"postgresql", "redis", "temporal"}
_APP_SERVICES = {"brain", "router", "worker", "view", "zero", "workshop", "shield"}


def _build_inventory(config: InfraConfig) -> dict:
    """Build the Ansible inventory structure.

    Groups containers by what they run:
    - all: every container
    - cu_data: containers running data services (postgresql, redis, temporal)
    - cu_app: containers running app services (brain, router, worker, view)
    - cu_postgres: specifically PostgreSQL hosts (for cross-referencing)
    - cu_redis: specifically Redis hosts
    - cu_temporal: specifically Temporal hosts
    """
    hosts: dict[str, dict] = {}

    # Track where services live (for cross-referencing)
    postgres_ip = None
    redis_ip = None
    temporal_ip = None
    brain_ip = None
    router_ip = None
    shield_ip = None

    for spec in config.containers:
        # Identify running services
        services = set(spec.services)
        data_svcs = services & _DATA_SERVICES
        app_svcs = services & _APP_SERVICES

        host_vars = {
            "ansible_host": spec.ip,
            "cu_role": spec.role,
            "cu_services": list(services),
            "cu_data_services": list(data_svcs),
            "cu_app_services": list(app_svcs),
        }

        # Track IPs for cross-referencing (from ANY container, regardless of role)
        effective_services = spec.services
        if "postgresql" in effective_services:
            postgres_ip = spec.ip
        if "redis" in effective_services:
            redis_ip = spec.ip
        if "temporal" in effective_services:
            temporal_ip = spec.ip
        if "brain" in effective_services:
            brain_ip = spec.ip
        if "router" in effective_services:
            router_ip = spec.ip
        if "shield" in effective_services:
            shield_ip = spec.ip

        if spec.description:
            host_vars["cu_description"] = spec.description

        hosts[spec.name] = host_vars

    # Second pass: inject cross-host references
    # Each container gets the IPs of services it depends on
    for name, host_vars in hosts.items():
        if host_vars.get("cu_app_services"):
            if host_vars["cu_role"] != "all":
                # Point to data services
                if postgres_ip:
                    host_vars["cu_data_host"] = postgres_ip
                if redis_ip:
                    host_vars["cu_redis_host"] = redis_ip
                if temporal_ip:
                    host_vars["cu_temporal_host"] = temporal_ip
                # Point to other app services
                if brain_ip and brain_ip != host_vars["ansible_host"]:
                    host_vars["cu_brain_host"] = brain_ip
                if router_ip and router_ip != host_vars["ansible_host"]:
                    host_vars["cu_router_host"] = router_ip
                if shield_ip and shield_ip != host_vars["ansible_host"]:
                    host_vars["cu_shield_host"] = shield_ip
            else:
                # All-in-one: everything is localhost
                host_vars["cu_data_host"] = "localhost"
                host_vars["cu_redis_host"] = "localhost"
                host_vars["cu_temporal_host"] = "localhost"
                host_vars["cu_brain_host"] = "localhost"
                host_vars["cu_router_host"] = "localhost"

    # Build group structure
    data_hosts = [s.name for s in config.containers if s.role == "data"]
    app_hosts = [s.name for s in config.containers if s.role == "services"]
    all_in_one = [s.name for s in config.containers if s.role == "all"]

    inventory: dict = {
        "all": {
            "vars": {
                "ansible_user": "root",
                "ansible_ssh_private_key_file": "~/.ssh/keys/contextunity",
                "ansible_python_interpreter": "/usr/bin/python3",
                "cu_install_dir": "/opt/contextunity",
                "cu_repo_url": "git@github.com:contextunity/contextunity.git",
                "cu_version": "main",
            },
            "hosts": hosts,
            "children": {},
        }
    }

    if data_hosts:
        inventory["all"]["children"]["cu_data"] = {
            "hosts": {h: {} for h in data_hosts}
        }
    if app_hosts:
        inventory["all"]["children"]["cu_app"] = {
            "hosts": {h: {} for h in app_hosts}
        }
    if all_in_one:
        inventory["all"]["children"]["cu_all_in_one"] = {
            "hosts": {h: {} for h in all_in_one}
        }

    return inventory


def generate_inventory(config: InfraConfig) -> None:
    """Generate Ansible inventory and export as Pulumi output."""
    inventory = _build_inventory(config)

    # Write to file for Ansible to consume
    inventory_dir = Path(__file__).parent.parent.parent / "ansible" / "inventory"
    inventory_dir.mkdir(parents=True, exist_ok=True)
    inventory_file = inventory_dir / "hosts.yml"

    inventory_yaml = yaml.dump(inventory, default_flow_style=False, sort_keys=False)

    with open(inventory_file, "w") as f:
        f.write("# Auto-generated by Pulumi — DO NOT EDIT MANUALLY\n")
        f.write("# Run `cd infrastructure/pulumi && pulumi up` to regenerate\n\n")
        f.write(inventory_yaml)

    pulumi.log.info(f"Ansible inventory written to: {inventory_file}")

    # Export as Pulumi output for inspection
    pulumi.export("ansible_inventory", inventory)
    pulumi.export("ansible_inventory_path", str(inventory_file))
