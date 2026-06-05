"""Service Healing for Self-Healing.
Provides recovery routines and automated remediation logic for degraded or unhealthy
ContextUnity services using gRPC status checks and health statistics.
"""

from __future__ import annotations

from contextunity.core import get_contextunit_logger
from contextunity.core.narrowing import as_json_dict_map
from contextunity.core.sdk.payload import get_bool, get_dict, get_int, get_str
from contextunity.core.types import JsonDict

from contextunity.view.analytics_types import (
    HealingActionRecord,
    HealingResult,
    RestartServiceResult,
    ScaleServiceResult,
)
from contextunity.view.api.admin_client import AdminClient

logger = get_contextunit_logger(__name__)


class ServiceHealer:
    """Attempts to heal services automatically."""

    def __init__(self, admin_client: AdminClient):
        """Initializes the ServiceHealer."""
        self.admin_client = admin_client

    async def heal(
        self,
        service_endpoint: str,
        error_type: str | None = None,
    ) -> HealingResult:
        """Attempts to heal a service based on its current failure pattern."""
        logger.info(f"Healing service {service_endpoint} (error_type: {error_type})")

        actions_taken: list[HealingActionRecord] = []

        connectivity = await self.admin_client.check_service_connectivity(service_endpoint)
        if not get_bool(connectivity.payload, "success"):
            actions_taken.append(
                {
                    "action": "check_connectivity",
                    "result": "failed",
                    "message": "Service is unreachable",
                }
            )
            return {
                "success": False,
                "actions_taken": actions_taken,
                "message": "Service is unreachable - manual intervention required",
            }

        if error_type == "service_unhealthy":
            health = await self.admin_client.get_service_health()
            services = as_json_dict_map(get_dict(health.payload, "services"))
            service_health = self._service_health(services, service_endpoint)

            if service_health:
                status = get_str(service_health, "status")
                if status == "healthy":
                    actions_taken.append(
                        {
                            "action": "health_check",
                            "result": "success",
                            "message": "Service is now healthy",
                        }
                    )
                    return {
                        "success": True,
                        "actions_taken": actions_taken,
                        "message": "Service recovered",
                    }

        elif error_type == "high_latency":
            health = await self.admin_client.get_service_health()
            services = as_json_dict_map(get_dict(health.payload, "services"))
            service_health = self._service_health(services, service_endpoint)

            if service_health:
                latency_ms = get_int(service_health, "latency_ms", 0)
                if latency_ms < 1000:
                    actions_taken.append(
                        {
                            "action": "latency_check",
                            "result": "success",
                            "message": f"Latency improved to {latency_ms}ms",
                        }
                    )
                    return {
                        "success": True,
                        "actions_taken": actions_taken,
                        "message": "Latency improved",
                    }

        actions_taken.append(
            {
                "action": "healing_attempt",
                "result": "pending",
                "message": "Healing attempted - monitoring for recovery",
            }
        )

        return {
            "success": False,
            "actions_taken": actions_taken,
            "message": "Healing attempted - service may recover automatically",
        }

    async def restart_service(self, service_endpoint: str) -> RestartServiceResult:
        """Restarts a service daemon."""
        logger.info(f"Restarting service {service_endpoint}")
        return {
            "success": True,
            "service_endpoint": service_endpoint,
            "action": "restart",
            "message": "Service restart initiated (requires k8s API)",
        }

    async def scale_service(self, service_endpoint: str, replicas: str) -> ScaleServiceResult:
        """Scales a service's replica count."""
        logger.info(f"Scaling service {service_endpoint} to {replicas} replicas")
        return {
            "success": True,
            "service_endpoint": service_endpoint,
            "replicas": replicas,
            "action": "scale",
            "message": "Service scaling initiated (requires k8s API)",
        }

    @staticmethod
    def _service_health(services: dict[str, JsonDict], service_endpoint: str) -> JsonDict:
        return services.get(service_endpoint, {})
