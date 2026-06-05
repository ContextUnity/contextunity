"""Error Detection for Self-Healing.
Checks for connectivity, status, latency issues, and high error volumes across all
registered ContextUnity services.
"""

from __future__ import annotations

from contextunity.core import get_contextunit_logger
from contextunity.core.sdk.payload import get_dict, get_int, get_json_dict_list, get_str
from contextunity.core.types import JsonDict, is_json_dict

from contextunity.view.analytics_types import ErrorPatternAnalysis, ServiceErrorRecord
from contextunity.view.api.admin_client import AdminClient

logger = get_contextunit_logger(__name__)


class ErrorDetector:
    """Detects errors across ContextUnity services.

    Queries health metrics and recent error logs from Django AdminClient, flags degraded
    or high-latency services, and groups error indicators into structured pattern analyses.
    """

    def __init__(self, admin_client: AdminClient):
        """Initializes the ErrorDetector.

        Args:
            admin_client: Django client wrapper used for querying health status
                and error logs from services.
        """
        self.admin_client = admin_client

    async def detect_all(self) -> list[ServiceErrorRecord]:
        """Scans all registered services and logs to compile an active error inventory.

        Aggregates unhealthy statuses, latency threshold failures, and recurring error
        spikes from logs.

        Returns:
            A list of dictionary records representing active service errors. Each dictionary
            contains:
                - service_endpoint (str): The address or identifier of the degraded service.
                - error_type (str): Type of error ('service_unhealthy', 'high_latency', etc.).
                - severity (str): Warning level ('critical', 'high', 'medium').
                - description (str): Explanation of the metric failure.
                - health (dict, optional): Raw health information dictionary.
                - latency_ms (int, optional): Latency in milliseconds if latency check failed.
                - error_count (int, optional): Frequency count of recent errors if log check failed.
        """
        errors: list[ServiceErrorRecord] = []

        health_result = await self.admin_client.get_service_health()
        services = get_dict(health_result.payload, "services")

        for endpoint, health_raw in services.items():
            if not is_json_dict(health_raw):
                continue
            health: JsonDict = health_raw
            status = get_str(health, "status")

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

            latency_ms = get_int(health, "latency_ms", 0)
            if latency_ms > 1000:
                errors.append(
                    {
                        "service_endpoint": endpoint,
                        "error_type": "high_latency",
                        "severity": "medium",
                        "description": f"Service {endpoint} has high latency: {latency_ms}ms",
                        "latency_ms": latency_ms,
                    }
                )

        try:
            error_analytics = await self.admin_client.get_error_analytics(hours=1)
            recent_errors = get_json_dict_list(error_analytics.payload, "recent_errors")

            for error in recent_errors:
                error_type = get_str(error, "error_type")
                count = get_int(error, "count", 0)

                if count > 10:
                    errors.append(
                        {
                            "service_endpoint": get_str(error, "service"),
                            "error_type": error_type,
                            "severity": "high" if count > 50 else "medium",
                            "description": f"High error rate for {error_type}: {count} errors",
                            "error_count": count,
                        }
                    )
        except Exception as e:
            logger.warning(f"Failed to get error analytics: {e}")

        return errors

    def analyze_patterns(self, errors: list[ServiceErrorRecord]) -> ErrorPatternAnalysis:
        """Groups and counts error records by service, error type, and severity.

        Args:
            errors: A list of error records (dictionaries) returned by `detect_all()`.

        Returns:
            A dictionary categorizing occurrence counts, structured as:
                - by_service (dict): Mapping of service endpoints to error counts.
                - by_type (dict): Mapping of error type strings to occurrence counts.
                - by_severity (dict): Mapping of severity level strings to counts.
        """
        patterns: ErrorPatternAnalysis = {
            "by_service": {},
            "by_type": {},
            "by_severity": {},
        }

        for error in errors:
            service = error.get("service_endpoint", "unknown")
            error_type = error.get("error_type", "unknown")
            severity = error.get("severity", "unknown")

            if service not in patterns["by_service"]:
                patterns["by_service"][service] = 0
            patterns["by_service"][service] += 1

            if error_type not in patterns["by_type"]:
                patterns["by_type"][error_type] = 0
            patterns["by_type"][error_type] += 1

            if severity not in patterns["by_severity"]:
                patterns["by_severity"][severity] = 0
            patterns["by_severity"][severity] += 1

        return patterns
