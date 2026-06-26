"""ContextUnity infrastructure configuration."""

from __future__ import annotations

from dataclasses import dataclass, field

import pulumi


@dataclass
class ContainerSpec:
    """Specification for a single LXC container."""

    name: str
    vmid: int
    ip: str
    cores: int = 4
    memory_mb: int = 4096
    disk_gb: int = 30
    role: str = "services"  # services | data | all | forge
    services: list[str] = field(default_factory=list)
    description: str = ""


@dataclass
class InfraConfig:
    """Top-level infrastructure configuration loaded from Pulumi stack config."""

    # Proxmox
    proxmox_node: str
    template_file_id: str
    storage_id: str
    template_storage_id: str

    # Network
    bridge: str
    gateway: str
    subnet_mask: str

    # SSH
    ssh_public_key: str | None

    # Containers
    containers: list[ContainerSpec]

    @classmethod
    def from_pulumi(cls) -> InfraConfig:
        """Load configuration from the active Pulumi stack."""
        config = pulumi.Config()

        # Proxmox settings
        proxmox_node = config.require("proxmox_node")
        template_file_id = config.require("template_file_id")
        storage_id = config.get("storage_id") or "local-lvm"
        template_storage_id = config.get("template_storage_id") or "local"

        # Network
        bridge = config.get("bridge") or "vmbr0"
        gateway = config.get("gateway") or "192.168.77.1"
        subnet_mask = config.get("subnet_mask") or "24"

        # SSH
        ssh_public_key = config.get("ssh_public_key")

        # Parse container definitions
        containers_raw = config.require_object("containers")
        containers: list[ContainerSpec] = []

        for name, spec in containers_raw.items():
            containers.append(
                ContainerSpec(
                    name=name,
                    vmid=int(spec["vmid"]),
                    ip=str(spec["ip"]),
                    cores=int(spec.get("cores", 4)),
                    memory_mb=int(spec.get("memory_mb", 4096)),
                    disk_gb=int(spec.get("disk_gb", 30)),
                    role=str(spec.get("role", "services")),
                    services=list(spec.get("services", [])),
                    description=str(spec.get("description", "")),
                )
            )

        return cls(
            proxmox_node=proxmox_node,
            template_file_id=template_file_id,
            storage_id=storage_id,
            template_storage_id=template_storage_id,
            bridge=bridge,
            gateway=gateway,
            subnet_mask=subnet_mask,
            ssh_public_key=ssh_public_key,
            containers=containers,
        )
