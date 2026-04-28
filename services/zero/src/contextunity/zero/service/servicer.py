"""contextunity.zero Servicer.

Implements the ZeroService proto using ContextUnit as the transport envelope.
Wraps the ProxyService for actual privacy operations.
"""

from __future__ import annotations

import uuid
from typing import Any

import grpc
from contextunity.core import ContextUnit, contextunit_pb2, get_contextunit_logger, zero_pb2_grpc
from contextunity.zero.config import ZeroConfig, get_config
from contextunity.zero.masking import DEFAULT_MASKING_CONFIG
from contextunity.zero.proxy import DeanonymizeRequest, ProxyRequest, ProxyService

logger = get_contextunit_logger(__name__)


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
            masking_config=DEFAULT_MASKING_CONFIG,
            config=self._config,
        )
        logger.info("ZeroServicer initialized (ephemeral AES-256 encryption)")

    # ── Helpers ──────────────────────────────────────────────────────────

    @staticmethod
    def _parse_unit(request) -> ContextUnit:
        """Parse protobuf request to Pydantic ContextUnit."""
        from contextunity.core import ContextUnit

        return ContextUnit.from_protobuf(request)

    @staticmethod
    def _build_response(
        payload: dict[str, Any],
        parent_unit: ContextUnit | None = None,
    ) -> contextunit_pb2.ContextUnit:
        """Build a ContextUnit response."""
        from contextunity.core import ContextUnit

        trace_id = None
        if parent_unit:
            trace_id = parent_unit.trace_id

        unit = ContextUnit(
            payload=payload,
            **({"trace_id": trace_id} if trace_id else {}),
        )
        return unit.to_protobuf(contextunit_pb2)

    @staticmethod
    def _build_error(
        error: str,
        parent_unit: ContextUnit | None = None,
    ) -> contextunit_pb2.ContextUnit:
        """Build an error ContextUnit response."""
        from contextunity.core import ContextUnit

        trace_id = None
        if parent_unit:
            trace_id = parent_unit.trace_id

        unit = ContextUnit(
            payload={"error": error, "error_type": "ZeroServiceError"},
            **({"trace_id": trace_id} if trace_id else {}),
        )
        return unit.to_protobuf(contextunit_pb2)

    # ── RPCs ─────────────────────────────────────────────────────────────

    def Anonymize(self, request, context):
        """Anonymize PII in a prompt.

        Payload fields:
            prompt (str, required): Text to anonymize.
            session_id (str): Session for consistent masking.
            persona_name (str): Persona template name.
            entity_rules (list[dict]): Project-specific PII rules.
                Each dict: {"entity_type": str, "prefix": str, "pattern": str}
                These are merged with server defaults for the session.
        """
        req_unit = None
        try:
            req_unit = self._parse_unit(request)
            data = req_unit.payload or {}
            prompt = data.get("prompt", "")
            session_id = data.get("session_id", "")
            persona_name = data.get("persona_name", "")

            if not prompt:
                context.set_code(grpc.StatusCode.INVALID_ARGUMENT)
                context.set_details("Missing 'prompt' in payload")
                return self._build_error("Missing 'prompt'", req_unit)

            # Parse project-specific entity rules from payload
            from contextunity.zero.masking import EntityRule

            extra_rules: list[EntityRule] = []
            raw_rules = data.get("entity_rules", [])
            if isinstance(raw_rules, list):
                for rule_dict in raw_rules:
                    if isinstance(rule_dict, dict) and all(
                        k in rule_dict for k in ("entity_type", "prefix", "pattern")
                    ):
                        try:
                            extra_rules.append(EntityRule(**rule_dict))
                        except Exception as e:
                            logger.warning("Skipping invalid entity_rule %s: %s", rule_dict, e)

            resp = self._proxy.anonymize(
                ProxyRequest(
                    prompt=prompt,
                    session_id=session_id,
                    persona_name=persona_name,
                    entity_rules=extra_rules,
                )
            )

            logger.info(
                "Anonymize: session=%s, entities=%d, latency=%.1fms",
                resp.session_id,
                resp.entities_masked,
                resp.latency_ms,
            )

            return self._build_response(
                {
                    "anonymized_text": resp.anonymized_prompt,
                    "entities_masked": resp.entities_masked,
                    "entity_types": resp.entity_types,
                    "session_id": resp.session_id,
                    "persona_injected": resp.persona_injected,
                    "latency_ms": resp.latency_ms,
                },
                req_unit,
            )

        except Exception as e:
            logger.error("Anonymize failed: %s", e, exc_info=True)
            context.set_code(grpc.StatusCode.INTERNAL)
            context.set_details("Internal processing error")
            return self._build_error("Internal processing error", req_unit)

    def Deanonymize(self, request, context):
        """Restore PII in LLM response."""
        req_unit = None
        try:
            req_unit = self._parse_unit(request)
            data = req_unit.payload or {}
            text = data.get("text", "")
            session_id = data.get("session_id", "")

            if not text or not session_id:
                context.set_code(grpc.StatusCode.INVALID_ARGUMENT)
                context.set_details("Missing 'text' or 'session_id' in payload")
                return self._build_error("Missing fields", req_unit)

            restored = self._proxy.deanonymize(DeanonymizeRequest(text=text, session_id=session_id))
            logger.info("Deanonymize: session=%s, text_len=%d→%d", session_id, len(text), len(restored))

            return self._build_response(
                {"restored_text": restored},
                req_unit,
            )

        except KeyError:
            context.set_code(grpc.StatusCode.NOT_FOUND)
            context.set_details("Session not found")
            return self._build_error("Session not found", req_unit)
        except Exception as e:
            logger.error("Deanonymize failed: %s", e, exc_info=True)
            context.set_code(grpc.StatusCode.INTERNAL)
            context.set_details("Internal processing error")
            return self._build_error("Internal processing error", req_unit)

    def ScanPII(self, request, context):
        """Scan text for PII without modifying it."""
        req_unit = None
        try:
            req_unit = self._parse_unit(request)
            data = req_unit.payload or {}
            text = data.get("text", "")

            if not text:
                context.set_code(grpc.StatusCode.INVALID_ARGUMENT)
                context.set_details("Missing 'text' in payload")
                return self._build_error("Missing 'text'", req_unit)

            # Use temporary session for scan
            scan_session = f"scan-{uuid.uuid4().hex[:8]}"
            resp = self._proxy.anonymize(ProxyRequest(prompt=text, session_id=scan_session))
            self._proxy.destroy_session(scan_session)

            return self._build_response(
                {
                    "contains_pii": resp.entities_masked > 0,
                    "entities_found": resp.entities_masked,
                    "entity_types": resp.entity_types,
                },
                req_unit,
            )

        except Exception as e:
            logger.error("ScanPII failed: %s", e, exc_info=True)
            context.set_code(grpc.StatusCode.INTERNAL)
            context.set_details("Internal processing error")
            return self._build_error("Internal processing error", req_unit)

    def ProcessPrompt(self, request, context):
        """Full pipeline: anonymize → return anonymized payload."""
        req_unit = None
        try:
            req_unit = self._parse_unit(request)
            data = req_unit.payload or {}
            prompt = data.get("prompt", "")
            session_id = data.get("session_id", "")
            persona_name = data.get("persona_name", "")

            if not prompt:
                context.set_code(grpc.StatusCode.INVALID_ARGUMENT)
                context.set_details("Missing 'prompt' in payload")
                return self._build_error("Missing 'prompt'", req_unit)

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
                },
                req_unit,
            )

        except Exception as e:
            logger.error("ProcessPrompt failed: %s", e, exc_info=True)
            context.set_code(grpc.StatusCode.INTERNAL)
            context.set_details("Internal processing error")
            return self._build_error("Internal processing error", req_unit)

    def DestroySession(self, request, context):
        """Destroy a session and wipe all encryption keys."""
        req_unit = None
        try:
            req_unit = self._parse_unit(request)
            data = req_unit.payload or {}
            session_id = data.get("session_id", "")

            if not session_id:
                context.set_code(grpc.StatusCode.INVALID_ARGUMENT)
                context.set_details("Missing 'session_id' in payload")
                return self._build_error("Missing 'session_id'", req_unit)

            self._proxy.destroy_session(session_id)

            return self._build_response(
                {"destroyed": True, "session_id": session_id},
                req_unit,
            )

        except Exception as e:
            logger.error("DestroySession failed: %s", e, exc_info=True)
            context.set_code(grpc.StatusCode.INTERNAL)
            context.set_details("Internal processing error")
            return self._build_error("Internal processing error", req_unit)

    def GetStats(self, request, context):
        """Return service statistics."""
        req_unit = None
        try:
            req_unit = self._parse_unit(request)
            stats = self._proxy.get_stats()

            return self._build_response(stats, req_unit)

        except Exception as e:
            logger.error("GetStats failed: %s", e, exc_info=True)
            context.set_code(grpc.StatusCode.INTERNAL)
            context.set_details("Internal processing error")
            return self._build_error("Internal processing error", req_unit)
