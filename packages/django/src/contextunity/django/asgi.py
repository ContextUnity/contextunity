"""ASGI lifespan adapter for the ContextUnity process-local SDK runtime."""

from __future__ import annotations

import asyncio

from asgiref.typing import ASGI3Application, ASGIReceiveCallable, ASGISendCallable, Scope
from contextunity.core.sdk.bootstrap.preparation import prepare_project
from contextunity.core.sdk.client import close_contextunity_runtimes, initialize_contextunity_runtime

from .client import configured_base_dir


class ContextUnityASGILifespan:
    """Handle ASGI lifespan events and pass all application scopes through unchanged."""

    def __init__(self, application: ASGI3Application) -> None:
        """Wrap a host ASGI application without replacing its HTTP factory."""
        self._application: ASGI3Application = application

    async def __call__(
        self,
        scope: Scope,
        receive: ASGIReceiveCallable,
        send: ASGISendCallable,
    ) -> None:
        """Initialize on startup, close on shutdown, and forward non-lifespan scopes."""
        if scope["type"] != "lifespan":
            await self._application(scope, receive, send)
            return

        while True:
            message = await receive()
            message_type = message["type"]
            if message_type == "lifespan.startup":
                try:
                    project = prepare_project(base_dir=configured_base_dir())
                    await asyncio.to_thread(
                        initialize_contextunity_runtime,
                        manifest_path=project.manifest_path,
                        project_id=project.project_id,
                        router_url=project.router_url,
                    )
                except Exception as exc:
                    await send({"type": "lifespan.startup.failed", "message": str(exc)})
                    return
                await send({"type": "lifespan.startup.complete"})
            elif message_type == "lifespan.shutdown":
                _ = await asyncio.to_thread(close_contextunity_runtimes)
                await send({"type": "lifespan.shutdown.complete"})
                return


__all__ = ["ContextUnityASGILifespan"]
