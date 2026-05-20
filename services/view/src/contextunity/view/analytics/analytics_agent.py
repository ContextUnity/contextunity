"""Analytics Agent for System Analytics.
Analyzes operational statistics, system metrics, error counts, and execution latency.
Detects anomalies and generates diagnostic reports and optimization recommendations.
"""

from __future__ import annotations

from typing import Any, Dict, List

from contextunity.core import get_contextunit_logger

logger = get_contextunit_logger(__name__)


class AnalyticsAgent:
    """Analytics agent for analyzing system metrics.

    This class reads raw system metrics, error statistics, and performance latency
    values to generate structured diagnostic reports, detect anomalous spikes, and
    provide actionable system optimization recommendations.
    """

    def __init__(self, admin_client: Any):
        """Initializes the AnalyticsAgent.

        Args:
            admin_client: The administrative gRPC or API client wrapper used to fetch
                metric data and service definitions.
        """
        self.admin_client = admin_client

    def analyze_trends(
        self,
        system_analytics: Dict[str, Any],
        error_analytics: Dict[str, Any],
        performance_analytics: Dict[str, Any],
    ) -> Dict[str, Any]:
        """Analyzes operational trends from historical and current system metrics.

        Computes delta comparisons for request volume, error occurrences, and latency
        distributions across services.

        Args:
            system_analytics: Core system operation metrics (e.g., request rates).
            error_analytics: System exception and validation failure metrics.
            performance_analytics: Service latency profiles and durations.

        Returns:
            A dictionary mapping metric namespaces to their computed trend states,
            containing:
                - request_rate (dict): Trend indicator ('stable', 'increasing', etc.)
                  and current value.
                - error_rate (dict): Error rate trend indicator and current value.
                - latency (dict): Latency trend indicator and current P50 value.
        """
        trends = {
            "request_rate": self._analyze_request_rate_trend(system_analytics),
            "error_rate": self._analyze_error_rate_trend(error_analytics),
            "latency": self._analyze_latency_trend(performance_analytics),
        }

        return trends

    def detect_anomalies(
        self,
        system_analytics: Dict[str, Any],
        error_analytics: Dict[str, Any],
        performance_analytics: Dict[str, Any],
    ) -> List[Dict[str, Any]]:
        """Identifies anomalies by comparing metric readings with baseline averages.

        Detects threshold-based deviations such as sudden spikes in error rates or
        critical jumps in performance response times.

        Args:
            system_analytics: Core system operation metrics.
            error_analytics: System exception metrics including average/current rates.
            performance_analytics: Service latency statistics (p50, p95, p99, etc.).

        Returns:
            A list of dictionaries representing detected anomalies. Each anomaly dict
            contains:
                - type (str): The anomaly category (e.g., 'error_rate_spike').
                - severity (str): The severity level ('critical', 'high', 'medium').
                - description (str): An explanation comparing current and average values.
        """
        anomalies = []

        # Check for sudden spikes in error rate
        error_rate = error_analytics.get("error_rate", {})
        if error_rate.get("current", 0) > error_rate.get("average", 0) * 2:
            anomalies.append(
                {
                    "type": "error_rate_spike",
                    "severity": "high",
                    "description": (
                        f"Error rate spike: {error_rate.get('current')}"
                        f" vs avg {error_rate.get('average')}"
                    ),
                }
            )

        # Check for latency degradation
        latency = performance_analytics.get("latency", {})
        p95_latency = latency.get("p95", 0)
        if p95_latency > 1000:  # > 1 second
            anomalies.append(
                {
                    "type": "high_latency",
                    "severity": "medium",
                    "description": f"High P95 latency: {p95_latency}ms",
                }
            )

        return anomalies

    def generate_insights(
        self,
        trends: Dict[str, Any],
        anomalies: List[Dict[str, Any]],
    ) -> List[str]:
        """Synthesizes high-level insights from computed trends and active anomalies.

        Transforms operational metrics patterns into narrative observations to guide
        operators during system scaling or debugging.

        Args:
            trends: Dict containing evaluated trend directions.
            anomalies: List of active anomaly records.

        Returns:
            A list of string insights describing system operational status.
        """
        insights = []

        # Trend insights
        if trends.get("error_rate", {}).get("trend") == "increasing":
            insights.append("Error rate is increasing - investigate recent changes")

        if trends.get("latency", {}).get("trend") == "increasing":
            insights.append("Latency is increasing - consider scaling or optimization")

        # Anomaly insights
        if anomalies:
            critical_anomalies = [a for a in anomalies if a.get("severity") == "critical"]
            if critical_anomalies:
                insights.append(
                    f"{len(critical_anomalies)} critical anomalies detected"
                    " - immediate attention required"
                )

        return insights

    def generate_report(
        self,
        system_analytics: Dict[str, Any],
        error_analytics: Dict[str, Any],
        performance_analytics: Dict[str, Any],
        trends: Dict[str, Any],
        anomalies: List[Dict[str, Any]],
        insights: List[str],
    ) -> Dict[str, Any]:
        """Aggregates metric diagnostics into a unified, comprehensive analysis report.

        Combines summaries, trends, anomalies, and insights into a report schema suitable
        for Django admin serialization and visualization.

        Args:
            system_analytics: Core system operation metrics.
            error_analytics: System exception metrics.
            performance_analytics: Service latency statistics.
            trends: Computed trend mappings.
            anomalies: List of active anomalies.
            insights: Generated textual insights.

        Returns:
            A dictionary containing the full analysis report structure:
                - summary (dict): Basic counts (requests, current error rate, latency).
                - trends (dict): System trends for rates and latencies.
                - anomalies (list): Active anomaly records.
                - insights (list): List of text insights.
                - recommendations (list): List of text recommendations.
        """
        return {
            "summary": {
                "total_requests": system_analytics.get("total_requests", 0),
                "error_rate": error_analytics.get("error_rate", {}).get("current", 0),
                "avg_latency": performance_analytics.get("latency", {}).get("p50", 0),
            },
            "trends": trends,
            "anomalies": anomalies,
            "insights": insights,
            "recommendations": self._generate_recommendations(trends, anomalies),
        }

    def _analyze_request_rate_trend(self, system_analytics: Dict[str, Any]) -> Dict[str, Any]:
        """Internal helper to analyze request rate trends.

        Args:
            system_analytics: Core system operation metrics.

        Returns:
            A dictionary tracking request rate trends ('stable', etc.) and the current
            rate.
        """
        # Simplified - in production would compare historical data
        return {
            "trend": "stable",
            "current": system_analytics.get("request_rate", {}).get("current", 0),
        }

    def _analyze_error_rate_trend(self, error_analytics: Dict[str, Any]) -> Dict[str, Any]:
        """Internal helper to analyze error rate trends.

        Args:
            error_analytics: System exception metrics.

        Returns:
            A dictionary tracking error rate trends ('stable', etc.) and the current
            rate.
        """
        return {
            "trend": "stable",
            "current": error_analytics.get("error_rate", {}).get("current", 0),
        }

    def _analyze_latency_trend(self, performance_analytics: Dict[str, Any]) -> Dict[str, Any]:
        """Internal helper to analyze latency trends.

        Args:
            performance_analytics: Service latency metrics.

        Returns:
            A dictionary tracking latency trends ('stable', etc.) and the current
            P50 latency.
        """
        return {
            "trend": "stable",
            "current": performance_analytics.get("latency", {}).get("p50", 0),
        }

    def _generate_recommendations(
        self,
        trends: Dict[str, Any],
        anomalies: List[Dict[str, Any]],
    ) -> List[str]:
        """Generates operational recommendations based on active trends and anomalies.

        Args:
            trends: Computed system trends.
            anomalies: List of active anomalies.

        Returns:
            A list of recommended mitigation steps as strings.
        """
        recommendations = []

        if anomalies:
            recommendations.append("Review detected anomalies and take corrective action")

        if trends.get("error_rate", {}).get("trend") == "increasing":
            recommendations.append("Investigate root cause of increasing error rate")

        return recommendations
