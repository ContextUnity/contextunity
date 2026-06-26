"""Proxmox 9 LXC container provisioning.

Creates unprivileged LXC containers with:
- Static IP networking
- SSH key injection
- Nesting enabled (for systemd inside LXC)
- Startup ordering (data containers before service containers)
"""

from __future__ import annotations

import pulumi
import pulumi_proxmoxve as proxmoxve

from .config import ContainerSpec, InfraConfig

# Startup order: data containers start first, then services
_STARTUP_ORDER = {
    "data": 1,
    "all": 2,
    "services": 3,
    "forge": 4,
    "projects": 5,
}


def get_template_id(config: InfraConfig) -> str:
    """Return the template file ID for existing templates on Proxmox storage.

    The template must already exist on the node. Upload it manually via:
        Proxmox UI → Node → local → CT Templates → Download
    or via pveam: pveam download local ubuntu-24.04-standard_24.04-2_amd64.tar.zst
    """
    return config.template_file_id


def create_container(
    spec: ContainerSpec,
    config: InfraConfig,
    template_file_id: str,
    ssh_public_key: pulumi.Output[str],
) -> proxmoxve.ct.Container:
    """Create a single LXC container on Proxmox.

    Args:
        spec: Container specification (name, vmid, ip, resources, role).
        config: Global infrastructure config (node, storage, network).
        template: The downloaded OS template resource.
        ssh_public_key: SSH public key to inject for root access.

    Returns:
        The created Proxmox container resource.
    """
    startup_order = _STARTUP_ORDER.get(spec.role, 3)

    # Build tags list
    tags = ["contextunity", f"role-{spec.role}", "managed-by-pulumi"]
    for svc in spec.services:
        tags.append(f"svc-{svc}")

    return proxmoxve.ct.Container(
        spec.name,
        # Placement
        node_name=config.proxmox_node,
        vm_id=spec.vmid,
        description=f"ContextUnity — {spec.description}\nManaged by Pulumi. Do not edit manually.",
        tags=sorted(tags),
        # Unprivileged with nesting (required for systemd inside LXC)
        unprivileged=True,
        features={"nesting": True},
        # OS template
        operating_system={
            "template_file_id": template_file_id,
            "type": "ubuntu",
        },
        # Resources
        cpu={"cores": spec.cores},
        memory={"dedicated": spec.memory_mb, "swap": 512},
        # Root disk
        disk={
            "datastore_id": config.storage_id,
            "size": spec.disk_gb,
        },
        # Network: single interface with static IP
        network_interfaces=[
            {
                "name": "eth0",
                "bridge": config.bridge,
                "firewall": True,
            }
        ],
        # Initialization: hostname, static IP, SSH keys
        initialization={
            "hostname": spec.name,
            "ip_configs": [
                {
                    "ipv4": {
                        "address": f"{spec.ip}/{config.subnet_mask}",
                        "gateway": config.gateway,
                    },
                }
            ],
            "user_account": {
                "keys": [ssh_public_key],
                "password": None,  # SSH-only access
            },
            "dns": {
                "servers": ["1.1.1.1", "8.8.8.8"],
            },
        },
        # Startup ordering: data containers start before services
        startup={
            "order": startup_order,
            "up_delay": 30,
            "down_delay": 15,
        },
        # Start on Proxmox boot
        start_on_boot=True,
        started=True,
    )


def create_all_containers(
    config: InfraConfig,
    ssh_public_key: pulumi.Output[str],
) -> dict[str, proxmoxve.ct.Container]:
    """Create all containers defined in config.

    Returns:
        Dict mapping container name to the Proxmox container resource.
    """
    # Use existing template from Proxmox storage
    template_file_id = get_template_id(config)
    pulumi.log.info(f"Using template: {template_file_id}")

    containers: dict[str, proxmoxve.ct.Container] = {}
    for spec in config.containers:
        ct = create_container(spec, config, template_file_id, ssh_public_key)
        containers[spec.name] = ct

    return containers
