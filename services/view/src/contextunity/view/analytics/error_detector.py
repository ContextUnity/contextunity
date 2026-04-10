"""Error Detection for Self-Healing."""

from __future__ import annotations

from typing import Any, Dict, List

from contextunity.core import get_context_unit_logger

from contextunity.view.api.admin_client import AdminClient

logger = get_context_unit_logger(__name__)


class ErrorDetector:
    """Detects errors across ContextUnity services."""

    def __init__(self, admin_client: AdminClient):
        self.admin_client = admin_client

    async def detect_all(self) -> List[Dict[str, Any]]:
        """Detect all errors across services."""
        errors = []

        # Get service health
        health_result = await self.admin_client.get_service_health()
        services = health_result.payload.get("services", {})

        # Check each service
        for endpoint, health in services.items():
            status = health.get("status")

            if status == "unhealthy":
                errors.append(
                    {
                        "service_endpoint": endpoint,
                        "error_type": "service_unhealthy",
                        "severity": "critical",
                        "description": f"Service {endpoint} is unhealthy",
                        "health": health,
                    }
                )
            elif status == "degraded":
                errors.append(
                    {
                        "service_endpoint": endpoint,
                        "error_type": "service_degraded",
                        "severity": "high",
                        "description": f"Service {endpoint} is degraded",
                        "health": health,
                    }
                )

            # Check latency
            latency_ms = health.get("latency_ms", 0)
            if latency_ms > 1000:  # > 1 second
                errors.append(
                    {
                        "service_endpoint": endpoint,
                        "error_type": "high_latency",
                        "severity": "medium",
                        "description": f"Service {endpoint} has high latency: {latency_ms}ms",
                        "latency_ms": latency_ms,
                    }
                )

        # Get error analytics
        try:
            error_analytics = await self.admin_client.get_error_analytics(hours=1)
            recent_errors = error_analytics.payload.get("recent_errors", [])

            for error in recent_errors:
                error_type = error.get("error_type")
                count = error.get("count", 0)

                if count > 10:  # Threshold
                    errors.append(
                        {
                            "service_endpoint": error.get("service"),
                            "error_type": error_type,
                            "severity": "high" if count > 50 else "medium",
                            "description": f"High error rate for {error_type}: {count} errors",
                            "error_count": count,
                        }
                    )
        except Exception as e:
            logger.warning(f"Failed to get error analytics: {e}")

        return errors

    def analyze_patterns(self, errors: List[Dict[str, Any]]) -> Dict[str, Any]:
        """Analyze error patterns."""
        patterns = {
            "by_service": {},
            "by_type": {},
            "by_severity": {},
        }

        for error in errors:
            service = error.get("service_endpoint", "unknown")
            error_type = error.get("error_type", "unknown")
            severity = error.get("severity", "unknown")

            # By service
            if service not in patterns["by_service"]:
                patterns["by_service"][service] = 0
            patterns["by_service"][service] += 1

            # By type
            if error_type not in patterns["by_type"]:
                patterns["by_type"][error_type] = 0
            patterns["by_type"][error_type] += 1

            # By severity
            if severity not in patterns["by_severity"]:
                patterns["by_severity"][severity] = 0
            patterns["by_severity"][severity] += 1

        return patterns
