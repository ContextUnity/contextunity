"""ContextUnity Infrastructure — Proxmox 9 LXC Provisioning.

This Pulumi program creates LXC containers on Proxmox VE 9 for running
the ContextUnity stack WITHOUT Docker. All services run natively under systemd.

Architecture:
    Container roles:
    - "data": PostgreSQL + pgvector, Redis, Temporal (managed by Ansible)
    - "services": Brain, Router, Worker, View (managed by Ansible)
    - "all": Everything on one container (dev / small production)
    - "view": ContextView dashboard only

    This program handles PROVISIONING only (create LXC containers).
    Host CONFIGURATION (install packages, configure services) is handled by Ansible.

Usage:
    1. Copy Pulumi.dev.yaml.example to Pulumi.dev.yaml and fill in values
    2. Set Proxmox credentials:
       export PROXMOX_VE_ENDPOINT="https://proxmox.local:8006"
       export PROXMOX_VE_USERNAME="root@pam"
       export PROXMOX_VE_PASSWORD="..."
    3. Run:
       cd infrastructure/pulumi
       pulumi stack init dev
       pulumi up

Outputs:
    - container_ips: Dict of {container_name: ip_address}
    - ssh_public_key: The SSH public key injected into containers
    - ssh_private_key: (secret) Generated private key, if no key was provided
    - ansible_inventory: The generated Ansible inventory dict
    - ansible_inventory_path: Path to the written hosts.yml file
"""

import pulumi
from dotenv import load_dotenv

# Load environment variables from .env file (if exists)
load_dotenv()

from modules import InfraConfig, SSHKeys, create_all_containers, generate_inventory


def main() -> None:
    """Entry point for the Pulumi program."""
    # ── Load config ──────────────────────────────────────────────────────
    config = InfraConfig.from_pulumi()
    pulumi.log.info(
        f"Provisioning {len(config.containers)} container(s) "
        f"on Proxmox node '{config.proxmox_node}'"
    )

    # ── SSH keys ─────────────────────────────────────────────────────────
    ssh = SSHKeys(ssh_public_key=config.ssh_public_key)
    ssh.export()

    # ── Create LXC containers ────────────────────────────────────────────
    containers = create_all_containers(config, ssh.public_key)

    # Export container IPs for quick reference
    container_ips = {}
    for spec in config.containers:
        container_ips[spec.name] = spec.ip
    pulumi.export("container_ips", container_ips)

    # Export container VM IDs
    container_vmids = {}
    for spec in config.containers:
        container_vmids[spec.name] = spec.vmid
    pulumi.export("container_vmids", container_vmids)

    # ── Generate Ansible inventory ───────────────────────────────────────
    generate_inventory(config)

    # ── Summary ──────────────────────────────────────────────────────────
    for spec in config.containers:
        pulumi.log.info(
            f"  {spec.name}: {spec.ip} "
            f"({spec.cores} cores, {spec.memory_mb}MB RAM, {spec.disk_gb}GB disk) "
            f"[{spec.role}]"
        )

    pulumi.log.info(
        "\n✅ Provisioning complete. Next step:\n"
        "   cd ../ansible && ansible-playbook -i inventory/hosts.yml playbooks/site.yml"
    )


# Pulumi entry point
main()
