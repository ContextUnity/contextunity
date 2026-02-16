"""SSH key management for LXC containers.

Generates an Ed25519 key pair if no SSH public key is provided in config.
The private key is exported as a Pulumi secret for use by Ansible.
"""

from __future__ import annotations

import pulumi
import pulumi_tls as tls


class SSHKeys:
    """Manage SSH keys for container access."""

    def __init__(self, ssh_public_key: str | None = None):
        """Create or use existing SSH key pair.

        Args:
            ssh_public_key: If provided, use this key. Otherwise generate a new pair.
        """
        if ssh_public_key:
            # Use the provided key (e.g., from user config)
            self.public_key = pulumi.Output.from_input(ssh_public_key)
            self.private_key = pulumi.Output.from_input(
                "# Private key not managed — user-provided SSH key"
            )
            self._generated = False
        else:
            # Generate a new Ed25519 key pair
            self._key = tls.PrivateKey(
                "contextunity-ssh-key",
                algorithm="ED25519",
            )
            self.public_key = self._key.public_key_openssh
            self.private_key = self._key.private_key_openssh
            self._generated = True

    def export(self) -> None:
        """Export key information as Pulumi stack outputs."""
        pulumi.export("ssh_public_key", self.public_key)
        if self._generated:
            pulumi.export("ssh_private_key", pulumi.Output.secret(self.private_key))
            pulumi.log.info(
                "SSH key pair generated. Retrieve private key with: "
                "pulumi stack output ssh_private_key --show-secrets"
            )
