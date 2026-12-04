"""Local factory for ContextWorker gracefully degraded execution."""

import grpc
from contextunity.core import get_contextunit_logger, worker_pb2_grpc
from contextunity.core.config import prepare_default_state_db

from .config import get_config
from .service import WorkerService

logger = get_contextunit_logger(__name__)


async def create_local_worker() -> grpc.aio.Server:
    """Create a gracefully degraded local Worker service.

    The SqliteHuey queue lives at ``<config dir>/db/worker.sqlite3`` in an
    owner-only directory.
    """
    logger.info("Initializing Local Worker Service (SqliteHuey)")

    from .interceptors import WorkerPermissionInterceptor

    config = get_config()
    shield_url = config.shield_url
    logger.info("Local Worker: shield_url=%s", shield_url or "(disabled)")
    server = grpc.aio.server(interceptors=[WorkerPermissionInterceptor(shield_url=shield_url, config=config)])

    try:
        from huey import SqliteHuey

        db_path = prepare_default_state_db("worker.sqlite3")
        huey_instance = SqliteHuey("contextunity-worker-local", filename=str(db_path))
        logger.info(f"SqliteHuey initialized at {db_path}")
    except ImportError:
        logger.warning("Huey not installed. Worker will run without a backend.")
        huey_instance = None

    from .engines.huey_engine import HueyEngine

    engine_override = HueyEngine(huey_instance=huey_instance)

    worker_service = WorkerService(engine_override=engine_override)

    _ = worker_pb2_grpc.add_WorkerServiceServicer_to_server(worker_service, server)
    _ = server.add_insecure_port(f"127.0.0.1:{config.port}")

    return server
