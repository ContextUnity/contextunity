"""ContextZero gRPC Service — standalone privacy proxy server.

Implements the ZeroService proto using ContextUnit as the transport envelope.
Wraps the ProxyService for actual privacy operations.

Usage:
    # Standalone server
    python -m contextzero --port 50053

    # As sidecar (imported)
    from contextzero.service import serve
    await serve(port=50053)
"""

from __future__ import annotations

import asyncio
import signal
import uuid
from typing import Any

import grpc
from contextcore import context_unit_pb2, get_context_unit_logger, zero_pb2_grpc

from contextzero.config import ZeroConfig, get_config
from contextzero.masking import MaskingConfig
from contextzero.proxy import DeanonymizeRequest, ProxyRequest, ProxyService

logger = get_context_unit_logger(__name__)


class ZeroServicer(zero_pb2_grpc.ZeroServiceServicer):
    """gRPC implementation of the ZeroService.

    Each RPC extracts payload from ContextUnit, delegates to ProxyService,
    and wraps the result back into a ContextUnit response.
    """

    def __init__(
        self,
        proxy: ProxyService | None = None,
        config: ZeroConfig | None = None,
    ) -> None:
        self._config = config or get_config()
        self._proxy = proxy or ProxyService.create(
            masking_config=MaskingConfig(),
            config=self._config,
        )
        logger.info("ZeroServicer initialized (ephemeral AES-256 encryption)")

    # ── Helpers ──────────────────────────────────────────────────────────

    @staticmethod
    def _parse_payload(unit: context_unit_pb2.ContextUnit) -> dict[str, Any]:
        """Extract payload dict from ContextUnit's Struct field."""
        if unit.HasField("payload"):
            from google.protobuf.json_format import MessageToDict

            return MessageToDict(unit.payload)
        return {}

    @staticmethod
    def _build_response(
        payload: dict[str, Any],
    ) -> context_unit_pb2.ContextUnit:
        """Build a ContextUnit response with the given payload."""
        resp = context_unit_pb2.ContextUnit(
            unit_id=uuid.uuid4().hex,
        )
        resp.payload.update(payload)
        return resp

    # ── RPCs ─────────────────────────────────────────────────────────────

    def Anonymize(self, request, context):
        """Anonymize PII in a prompt."""
        try:
            data = self._parse_payload(request)
            prompt = data.get("prompt", "")
            session_id = data.get("session_id", "")
            persona_name = data.get("persona_name", "")

            if not prompt:
                context.set_code(grpc.StatusCode.INVALID_ARGUMENT)
                context.set_details("Missing 'prompt' in payload")
                return context_unit_pb2.ContextUnit()

            resp = self._proxy.anonymize(
                ProxyRequest(
                    prompt=prompt,
                    session_id=session_id,
                    persona_name=persona_name,
                )
            )

            return self._build_response(
                {
                    "anonymized_prompt": resp.anonymized_prompt,
                    "entities_masked": resp.entities_masked,
                    "entity_types": resp.entity_types,
                    "session_id": resp.session_id,
                    "persona_injected": resp.persona_injected,
                    "latency_ms": resp.latency_ms,
                }
            )

        except Exception as e:
            logger.error("Anonymize failed: %s", e, exc_info=True)
            context.set_code(grpc.StatusCode.INTERNAL)
            context.set_details(str(e))
            return context_unit_pb2.ContextUnit()

    def Deanonymize(self, request, context):
        """Restore PII in LLM response."""
        try:
            data = self._parse_payload(request)
            text = data.get("text", "")
            session_id = data.get("session_id", "")

            if not text or not session_id:
                context.set_code(grpc.StatusCode.INVALID_ARGUMENT)
                context.set_details("Missing 'text' or 'session_id' in payload")
                return context_unit_pb2.ContextUnit()

            restored = self._proxy.deanonymize(DeanonymizeRequest(text=text, session_id=session_id))

            return self._build_response(
                {
                    "restored_text": restored,
                }
            )

        except KeyError:
            context.set_code(grpc.StatusCode.NOT_FOUND)
            context.set_details(f"Session '{data.get('session_id')}' not found")
            return context_unit_pb2.ContextUnit()
        except Exception as e:
            logger.error("Deanonymize failed: %s", e, exc_info=True)
            context.set_code(grpc.StatusCode.INTERNAL)
            context.set_details(str(e))
            return context_unit_pb2.ContextUnit()

    def ScanPII(self, request, context):
        """Scan text for PII without modifying it."""
        try:
            data = self._parse_payload(request)
            text = data.get("text", "")

            if not text:
                context.set_code(grpc.StatusCode.INVALID_ARGUMENT)
                context.set_details("Missing 'text' in payload")
                return context_unit_pb2.ContextUnit()

            # Use temporary session for scan
            scan_session = f"scan-{uuid.uuid4().hex[:8]}"
            resp = self._proxy.anonymize(ProxyRequest(prompt=text, session_id=scan_session))
            self._proxy.destroy_session(scan_session)

            return self._build_response(
                {
                    "contains_pii": resp.entities_masked > 0,
                    "entities_found": resp.entities_masked,
                    "entity_types": resp.entity_types,
                }
            )

        except Exception as e:
            logger.error("ScanPII failed: %s", e, exc_info=True)
            context.set_code(grpc.StatusCode.INTERNAL)
            context.set_details(str(e))
            return context_unit_pb2.ContextUnit()

    def ProcessPrompt(self, request, context):
        """Full pipeline: anonymize → return anonymized payload.

        Note: Actual LLM call should be handled by the caller.
        This RPC provides the anonymized payload ready for LLM routing.
        """
        try:
            data = self._parse_payload(request)
            prompt = data.get("prompt", "")
            session_id = data.get("session_id", "")
            persona_name = data.get("persona_name", "")

            if not prompt:
                context.set_code(grpc.StatusCode.INVALID_ARGUMENT)
                context.set_details("Missing 'prompt' in payload")
                return context_unit_pb2.ContextUnit()

            resp = self._proxy.anonymize(
                ProxyRequest(
                    prompt=prompt,
                    session_id=session_id,
                    persona_name=persona_name,
                )
            )

            return self._build_response(
                {
                    "anonymized_prompt": resp.anonymized_prompt,
                    "session_id": resp.session_id,
                    "entities_masked": resp.entities_masked,
                    "entity_types": resp.entity_types,
                    "persona_injected": resp.persona_injected,
                    "latency_ms": resp.latency_ms,
                }
            )

        except Exception as e:
            logger.error("ProcessPrompt failed: %s", e, exc_info=True)
            context.set_code(grpc.StatusCode.INTERNAL)
            context.set_details(str(e))
            return context_unit_pb2.ContextUnit()

    def DestroySession(self, request, context):
        """Destroy a session and wipe all encryption keys."""
        try:
            data = self._parse_payload(request)
            session_id = data.get("session_id", "")

            if not session_id:
                context.set_code(grpc.StatusCode.INVALID_ARGUMENT)
                context.set_details("Missing 'session_id' in payload")
                return context_unit_pb2.ContextUnit()

            self._proxy.destroy_session(session_id)

            return self._build_response(
                {
                    "destroyed": True,
                    "session_id": session_id,
                }
            )

        except Exception as e:
            logger.error("DestroySession failed: %s", e, exc_info=True)
            context.set_code(grpc.StatusCode.INTERNAL)
            context.set_details(str(e))
            return context_unit_pb2.ContextUnit()

    def GetStats(self, request, context):
        """Return service statistics."""
        try:
            stats = self._proxy.get_stats()

            return self._build_response(stats)

        except Exception as e:
            logger.error("GetStats failed: %s", e, exc_info=True)
            context.set_code(grpc.StatusCode.INTERNAL)
            context.set_details(str(e))
            return context_unit_pb2.ContextUnit()


# ============================================================================
# Server Entrypoint
# ============================================================================


async def serve(
    port: int = 50053,
    config: ZeroConfig | None = None,
    max_workers: int = 10,
) -> None:
    """Start the ContextZero gRPC server.

    Args:
        port: Port to listen on (default: 50053).
        config: ZeroConfig (default: from environment).
        max_workers: Max concurrent request handlers.
    """
    from contextzero.service.interceptors import ZeroPermissionInterceptor

    cfg = config or get_config()
    interceptor = ZeroPermissionInterceptor(
        security_enabled=cfg.security_enabled,
    )
    server = grpc.aio.server(interceptors=[interceptor])

    servicer = ZeroServicer(config=cfg)
    zero_pb2_grpc.add_ZeroServiceServicer_to_server(servicer, server)

    bind_addr = f"[::]:{port}"
    server.add_insecure_port(bind_addr)

    logger.info("ContextZero gRPC server starting on %s", bind_addr)
    await server.start()
    logger.info("ContextZero gRPC server running on %s", bind_addr)

    # Graceful shutdown on SIGINT/SIGTERM
    loop = asyncio.get_running_loop()
    stop_event = asyncio.Event()

    def _shutdown_handler():
        logger.info("Shutdown signal received, stopping ContextZero...")
        stop_event.set()

    for sig in (signal.SIGINT, signal.SIGTERM):
        loop.add_signal_handler(sig, _shutdown_handler)

    await stop_event.wait()
    logger.info("Stopping gRPC server (5s grace)...")
    await server.stop(grace=5)
    logger.info("ContextZero server stopped.")


__all__ = ["ZeroServicer", "serve"]
