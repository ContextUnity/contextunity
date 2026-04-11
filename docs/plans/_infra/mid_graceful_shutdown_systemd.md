# Health Checks & Native Graceful Shutdown

> **Status**: PLAN
> **Created**: 2026-02-13
> **Updated**: 2026-04-01
> **Scope**: All Backend Services (Router, Brain, Worker)

---

## 1. Problem Statement

Since migrating away from Docker and Kubernetes to a pure, native **systemd** architecture, complex container orchestration probes (Liveness/Readiness probes) are no longer used. `systemd` intrinsically knows whether the process is alive or crashed.
However, abruptly stopping the Linux process with `systemctl stop` (which issues `SIGTERM`) drops active gRPC queries.

**Goal**: Implement graceful shutdown in our Python gRPC servers so they wait for active tasks to drain before yielding to `systemd` restarts.

---

## 2. Implementation: Core SDK

Add `contextunity.core.health` utility focusing strictly on `SIGTERM` interception gracefully closing `grpc.aio.Server`.

```python
# contextunity.core/health.py

import signal
import asyncio
import logging

logger = logging.getLogger(__name__)

async def serve_with_graceful_shutdown(server: grpc.aio.Server, grace_period_seconds: int = 15):
    """Starts the gRPC server and wires SIGTERM for graceful tear-down."""
    await server.start()

    async def _shutdown():
        logger.info("SIGTERM received. Unbinding port and draining active requests...")
        await server.stop(grace=grace_period_seconds)
        logger.info("Server drained successfully.")

    loop = asyncio.get_event_loop()
    loop.add_signal_handler(signal.SIGTERM, lambda: asyncio.ensure_future(_shutdown()))

    await server.wait_for_termination()
```

---

## 3. Worker (Temporal) Graceful Shutdown

For `contextunity.worker`, we are not running a gRPC server, but rather a `temporalio` worker process. 

1. Catch `SIGTERM` via standard asyncio signals.
2. Trigger the cancellation token injected to the `Worker` runner loop.
3. Await Temporal Worker shutdown (which allows currently running Activities to complete or reach retry boundaries).

---

## 4. Systemd `TimeoutStopSec`

Because Python now handles `SIGTERM` and requests a e.g., 15-second grace period for safe shutdown, the `systemd` unit files must be configured to tolerate this.

For **all** services:
```ini
[Service]
# Ask systemd to wait up to 30 seconds before sending SIGKILL
TimeoutStopSec=30
```

*Note: Docker-compose and Kubernetes YAMLs have been fully decommissioned from this plan in favor of pure systemd service stability.*
