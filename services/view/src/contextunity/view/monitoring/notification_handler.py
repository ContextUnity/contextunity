"""Notification Handler for Self-Healing Triggers."""

from __future__ import annotations

from contextunity.core import get_contextunit_logger
from contextunity.core.narrowing import as_json_dict, as_str
from contextunity.core.sdk.payload import get_json_dict, get_str
from contextunity.core.types import ContextUnitPayload, JsonDict
from contextunity.router.cortex.graphs.self_healing import build_self_healing_graph

from contextunity.view.api.admin_client import AdminClient
from contextunity.view.api.admin_token import get_view_admin_token

logger = get_contextunit_logger(__name__)


class NotificationHandler:
    """Handles notifications and triggers self-healing."""

    def __init__(self):
        """Initialize NotificationHandler with AdminClient and healing graph."""
        self.admin_client = AdminClient(
            endpoint="unity.contextunity.ts.net:50056",
            mode="grpc",
            token=get_view_admin_token(),
        )
        self.healing_graph = build_self_healing_graph()

    async def handle_notification(
        self,
        notification_type: str,
        payload: JsonDict,
    ) -> JsonDict:
        """Handle a notification and trigger self-healing if needed."""
        logger.info("Handling notification: %s", notification_type)

        if notification_type == "error":
            return await self._handle_error_notification(payload)

        if notification_type == "health_check":
            return await self._handle_health_check_notification(payload)

        if notification_type == "agent_status":
            return await self._handle_agent_status_notification(payload)

        return {
            "handled": False,
            "message": f"Unknown notification type: {notification_type}",
        }

    async def _handle_error_notification(self, payload: JsonDict) -> JsonDict:
        error = as_json_dict(payload.get("error"))
        service_endpoint = as_str(payload.get("service_endpoint"))

        if not error or not service_endpoint:
            return {
                "handled": False,
                "message": "Missing error or service_endpoint",
            }

        healing_state: ContextUnitPayload = {
            "detected_errors": [
                {
                    "service_endpoint": service_endpoint,
                    "error_type": get_str(error, "type", "unknown"),
                    "severity": get_str(error, "severity", "medium"),
                    "error_details": error,
                }
            ],
        }
        result = await self.healing_graph.ainvoke(healing_state)
        healing_report = get_json_dict(result, "healing_report")

        return {
            "handled": True,
            "healing_triggered": True,
            "healing_result": healing_report,
        }

    async def _handle_health_check_notification(self, payload: JsonDict) -> JsonDict:
        service_endpoint = as_str(payload.get("service_endpoint"))
        status = as_str(payload.get("status"))

        if status in {"unhealthy", "degraded"}:
            healing_state: ContextUnitPayload = {
                "detected_errors": [
                    {
                        "service_endpoint": service_endpoint,
                        "error_type": (
                            "service_unhealthy" if status == "unhealthy" else "service_degraded"
                        ),
                        "severity": "critical" if status == "unhealthy" else "high",
                    }
                ],
            }
            result = await self.healing_graph.ainvoke(healing_state)
            healing_report = get_json_dict(result, "healing_report")

            return {
                "handled": True,
                "healing_triggered": True,
                "healing_result": healing_report,
            }

        return {
            "handled": True,
            "healing_triggered": False,
            "message": "Service is healthy",
        }

    async def _handle_agent_status_notification(self, payload: JsonDict) -> JsonDict:
        agent_id = as_str(payload.get("agent_id"))
        status = as_str(payload.get("status"))
        error_count = payload.get("error_count", 0)
        errors = error_count if isinstance(error_count, int) else 0

        if status == "unhealthy" or errors > 10:
            healing_state: ContextUnitPayload = {"agent_id": agent_id}
            result = await self.healing_graph.ainvoke(healing_state)
            healing_report = get_json_dict(result, "healing_report")

            return {
                "handled": True,
                "healing_triggered": True,
                "healing_result": healing_report,
            }

        return {
            "handled": True,
            "healing_triggered": False,
            "message": "Agent is healthy",
        }
