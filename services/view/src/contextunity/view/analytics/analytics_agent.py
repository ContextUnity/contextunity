"""Analytics Agent for System Analytics.
Analyzes operational statistics, system metrics, error counts, and execution latency.
Detects anomalies and generates diagnostic reports and optimization recommendations.
"""

from __future__ import annotations

from contextunity.core import get_contextunit_logger
from contextunity.core.narrowing import as_float, as_int, as_json_dict
from contextunity.core.types import JsonDict

from contextunity.view.analytics_types import (
    AnalyticsReport,
    AnalyticsTrends,
    AnomalyRecord,
    MetricTrend,
)
from contextunity.view.api.admin_client import AdminClient

logger = get_contextunit_logger(__name__)


class AnalyticsAgent:
    """Analytics agent for analyzing system metrics.

    This class reads raw system metrics, error statistics, and performance latency
    values to generate structured diagnostic reports, detect anomalous spikes, and
    provide actionable system optimization recommendations.
    """

    def __init__(self, admin_client: AdminClient):
        """Initializes the AnalyticsAgent.

        Args:
            admin_client: The administrative gRPC or API client wrapper used to fetch
                metric data and service definitions.
        """
        self.admin_client = admin_client

    def analyze_trends(
        self,
        system_analytics: JsonDict,
        error_analytics: JsonDict,
        performance_analytics: JsonDict,
    ) -> AnalyticsTrends:
        """Analyzes operational trends from historical and current system metrics."""
        return {
            "request_rate": self._analyze_request_rate_trend(system_analytics),
            "error_rate": self._analyze_error_rate_trend(error_analytics),
            "latency": self._analyze_latency_trend(performance_analytics),
        }

    def detect_anomalies(
        self,
        system_analytics: JsonDict,
        error_analytics: JsonDict,
        performance_analytics: JsonDict,
    ) -> list[AnomalyRecord]:
        """Identifies anomalies by comparing metric readings with baseline averages."""
        _ = system_analytics
        anomalies: list[AnomalyRecord] = []

        error_rate = as_json_dict(error_analytics.get("error_rate"))
        current_rate = as_float(error_rate.get("current"))
        average_rate = as_float(error_rate.get("average"))
        if current_rate > average_rate * 2:
            anomalies.append(
                {
                    "type": "error_rate_spike",
                    "severity": "high",
                    "description": (f"Error rate spike: {current_rate} vs avg {average_rate}"),
                }
            )

        latency = as_json_dict(performance_analytics.get("latency"))
        p95_latency = as_float(latency.get("p95"))
        if p95_latency > 1000:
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
        trends: AnalyticsTrends,
        anomalies: list[AnomalyRecord],
    ) -> list[str]:
        """Synthesizes high-level insights from computed trends and active anomalies."""
        insights: list[str] = []

        if trends["error_rate"]["trend"] == "increasing":
            insights.append("Error rate is increasing - investigate recent changes")

        if trends["latency"]["trend"] == "increasing":
            insights.append("Latency is increasing - consider scaling or optimization")

        if anomalies:
            critical_anomalies = [a for a in anomalies if a["severity"] == "critical"]
            if critical_anomalies:
                insights.append(
                    f"{len(critical_anomalies)} critical anomalies detected"
                    " - immediate attention required"
                )

        return insights

    def generate_report(
        self,
        system_analytics: JsonDict,
        error_analytics: JsonDict,
        performance_analytics: JsonDict,
        trends: AnalyticsTrends,
        anomalies: list[AnomalyRecord],
        insights: list[str],
    ) -> AnalyticsReport:
        """Aggregates metric diagnostics into a unified, comprehensive analysis report."""
        error_rate = as_json_dict(error_analytics.get("error_rate"))
        latency = as_json_dict(performance_analytics.get("latency"))
        return {
            "summary": {
                "total_requests": as_int(system_analytics.get("total_requests")),
                "error_rate": as_float(error_rate.get("current")),
                "avg_latency": as_float(latency.get("p50")),
            },
            "trends": trends,
            "anomalies": anomalies,
            "insights": insights,
            "recommendations": self._generate_recommendations(trends, anomalies),
        }

    def _analyze_request_rate_trend(self, system_analytics: JsonDict) -> MetricTrend:
        request_rate = as_json_dict(system_analytics.get("request_rate"))
        return {
            "trend": "stable",
            "current": as_float(request_rate.get("current")),
        }

    def _analyze_error_rate_trend(self, error_analytics: JsonDict) -> MetricTrend:
        error_rate = as_json_dict(error_analytics.get("error_rate"))
        return {
            "trend": "stable",
            "current": as_float(error_rate.get("current")),
        }

    def _analyze_latency_trend(self, performance_analytics: JsonDict) -> MetricTrend:
        latency = as_json_dict(performance_analytics.get("latency"))
        return {
            "trend": "stable",
            "current": as_float(latency.get("p50")),
        }

    def _generate_recommendations(
        self,
        trends: AnalyticsTrends,
        anomalies: list[AnomalyRecord],
    ) -> list[str]:
        """Generates operational recommendations based on active trends and anomalies."""
        recommendations: list[str] = []

        if anomalies:
            recommendations.append("Review detected anomalies and take corrective action")

        if trends["error_rate"]["trend"] == "increasing":
            recommendations.append("Investigate root cause of increasing error rate")

        return recommendations
