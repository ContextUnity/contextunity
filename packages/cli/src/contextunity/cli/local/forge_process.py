"""CLI-owned local ContextForge process assembly."""

from __future__ import annotations

from contextunity.cli.local.activation import activate_local_service_config


def main() -> None:
    """Activate Forge's local posture, then enter its normal process runner."""
    activate_local_service_config("forge")
    from contextunity.forge.__main__ import main as forge_main

    forge_main()


if __name__ == "__main__":
    main()
