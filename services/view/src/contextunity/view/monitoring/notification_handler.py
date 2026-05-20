"""Notification Handler for Self-Healing Triggers."""

from __future__ import annotations

from typing import Any, Dict

from contextunity.core import get_contextunit_logger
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
        payload: Dict[str, Any],
    ) -> Dict[str, Any]:
        """Handle a notification and trigger self-healing if needed.

        Args:
            notification_type: Type of notification (error, alert, health_check, etc.)
            payload: Notification payload

        Returns:
            Handling result including whether self-healing was triggered.
        """
        logger.info(f"Handling notification: {notification_type}")

        if notification_type == "error":
            # Trigger self-healing for errors
            return await self._handle_error_notification(payload)

        elif notification_type == "health_check":
            # Trigger self-healing if service is unhealthy
            return await self._handle_health_check_notification(payload)

        elif notification_type == "agent_status":
            # Trigger self-healing if agent has issues
            return await self._handle_agent_status_notification(payload)

        return {
            "handled": False,
            "message": f"Unknown notification type: {notification_type}",
        }

    async def _handle_error_notification(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        """Handle error notification.

        Args:
            payload (Dict[str, Any]): The payload dictionary to process.

        Returns:
            Dict[str, Any]: A dictionary containing the results.
        """
        error = payload.get("error")
        service_endpoint = payload.get("service_endpoint")

        if not error or not service_endpoint:
            return {
                "handled": False,
                "message": "Missing error or service_endpoint",
            }

        # Trigger self-healing
        result = await self.healing_graph.ainvoke(
            {
                "detected_errors": [
                    {
                        "service_endpoint": service_endpoint,
                        "error_type": error.get("type", "unknown"),
                        "severity": error.get("severity", "medium"),
                        "error_details": error,
                    }
                ],
            }
        )

        return {
            "handled": True,
            "healing_triggered": True,
            "healing_result": result.get("healing_report"),
        }

    async def _handle_health_check_notification(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        """Handle health check notification.

        Args:
            payload (Dict[str, Any]): The payload dictionary to process.

        Returns:
            Dict[str, Any]: A dictionary containing the results.
        """
        service_endpoint = payload.get("service_endpoint")
        status = payload.get("status")

        if status == "unhealthy" or status == "degraded":
            # Trigger self-healing
            result = await self.healing_graph.ainvoke(
                {
                    "detected_errors": [
                        {
                            "service_endpoint": service_endpoint,
                            "error_type": "service_unhealthy"
                            if status == "unhealthy"
                            else "service_degraded",
                            "severity": "critical" if status == "unhealthy" else "high",
                        }
                    ],
                }
            )

            return {
                "handled": True,
                "healing_triggered": True,
                "healing_result": result.get("healing_report"),
            }

        return {
            "handled": True,
            "healing_triggered": False,
            "message": "Service is healthy",
        }

    async def _handle_agent_status_notification(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        """Handle agent status notification.

        Args:
            payload (Dict[str, Any]): The payload dictionary to process.

        Returns:
            Dict[str, Any]: A dictionary containing the results.
        """
        agent_id = payload.get("agent_id")
        status = payload.get("status")
        error_count = payload.get("error_count", 0)

        if status == "unhealthy" or error_count > 10:
            # Trigger self-healing with agent check
            result = await self.healing_graph.ainvoke(
                {
                    "agent_id": agent_id,
                }
            )

            return {
                "handled": True,
                "healing_triggered": True,
                "healing_result": result.get("healing_report"),
            }

        return {
            "handled": True,
            "healing_triggered": False,
            "message": "Agent is healthy",
        }
