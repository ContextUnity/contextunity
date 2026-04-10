"""Analytics Agent for System Analytics."""

from __future__ import annotations

from typing import Any, Dict, List

from contextunity.core import get_context_unit_logger

logger = get_context_unit_logger(__name__)


class AnalyticsAgent:
    """Analytics agent for analyzing system metrics."""

    def __init__(self, admin_client: Any):
        self.admin_client = admin_client

    def analyze_trends(
        self,
        system_analytics: Dict[str, Any],
        error_analytics: Dict[str, Any],
        performance_analytics: Dict[str, Any],
    ) -> Dict[str, Any]:
        """Analyze trends in metrics."""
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
        """Detect anomalies in metrics."""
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
        """Generate insights from trends and anomalies."""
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
        """Generate comprehensive analytics report."""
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
        """Analyze request rate trend."""
        # Simplified - in production would compare historical data
        return {
            "trend": "stable",
            "current": system_analytics.get("request_rate", {}).get("current", 0),
        }

    def _analyze_error_rate_trend(self, error_analytics: Dict[str, Any]) -> Dict[str, Any]:
        """Analyze error rate trend."""
        return {
            "trend": "stable",
            "current": error_analytics.get("error_rate", {}).get("current", 0),
        }

    def _analyze_latency_trend(self, performance_analytics: Dict[str, Any]) -> Dict[str, Any]:
        """Analyze latency trend."""
        return {
            "trend": "stable",
            "current": performance_analytics.get("latency", {}).get("p50", 0),
        }

    def _generate_recommendations(
        self,
        trends: Dict[str, Any],
        anomalies: List[Dict[str, Any]],
    ) -> List[str]:
        """Generate recommendations based on trends and anomalies."""
        recommendations = []

        if anomalies:
            recommendations.append("Review detected anomalies and take corrective action")

        if trends.get("error_rate", {}).get("trend") == "increasing":
            recommendations.append("Investigate root cause of increasing error rate")

        return recommendations
