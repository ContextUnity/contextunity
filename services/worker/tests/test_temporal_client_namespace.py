"""Temporal namespace propagation at the Worker SDK boundary."""


def test_temporal_client_connect_uses_default_namespace() -> None:
    """The public Worker client helper preserves the configured default namespace."""
    import asyncio
    import os
    from unittest.mock import patch

    from contextunity.core.config import reset_core_config
    from contextunity.worker.config import reset_config
    from contextunity.worker.core import temporal_client
    from contextunity.worker.core.worker import get_temporal_client

    calls: list[tuple[str, dict[str, object]]] = []

    async def record_connect(host: str, **kwargs: object) -> object:
        calls.append((host, kwargs))
        return object()

    reset_config()
    reset_core_config()
    try:
        with (
            patch.dict(os.environ, {"TEMPORAL_HOST": "temporal.test:7233"}, clear=True),
            patch.object(temporal_client.Client, "connect", record_connect),
        ):
            asyncio.run(get_temporal_client())
    finally:
        reset_config()
        reset_core_config()

    assert calls[0][0] == "temporal.test:7233"
    assert calls[0][1]["namespace"] == "default"


def test_temporal_client_connect_uses_configured_namespace() -> None:
    """A configured Worker namespace reaches the real Temporal connect boundary."""
    import asyncio
    import os
    from unittest.mock import patch

    from contextunity.core.config import reset_core_config
    from contextunity.worker.config import reset_config
    from contextunity.worker.core import temporal_client
    from contextunity.worker.core.worker import get_temporal_client

    calls: list[tuple[str, dict[str, object]]] = []

    async def record_connect(host: str, **kwargs: object) -> object:
        calls.append((host, kwargs))
        return object()

    reset_config()
    reset_core_config()
    try:
        with (
            patch.dict(
                os.environ,
                {
                    "TEMPORAL_HOST": "temporal.test:7233",
                    "TEMPORAL_NAMESPACE": "payments",
                },
                clear=True,
            ),
            patch.object(temporal_client.Client, "connect", record_connect),
        ):
            asyncio.run(get_temporal_client())
    finally:
        reset_config()
        reset_core_config()

    assert calls[0][0] == "temporal.test:7233"
    assert calls[0][1]["namespace"] == "payments"
