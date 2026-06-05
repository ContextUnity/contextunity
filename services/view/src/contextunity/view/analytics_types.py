"""TypedDict shapes for analytics, healing, and error-detection payloads."""

from __future__ import annotations

from typing import TypedDict

from contextunity.core.types import JsonDict


class ServiceErrorRecord(TypedDict, total=False):
    service_endpoint: str
    error_type: str
    severity: str
    description: str
    health: JsonDict
    latency_ms: int
    error_count: int


class ErrorPatternAnalysis(TypedDict):
    by_service: dict[str, int]
    by_type: dict[str, int]
    by_severity: dict[str, int]


class AnomalyRecord(TypedDict):
    type: str
    severity: str
    description: str


class MetricTrend(TypedDict):
    trend: str
    current: int | float


class AnalyticsTrends(TypedDict):
    request_rate: MetricTrend
    error_rate: MetricTrend
    latency: MetricTrend


class AnalyticsReport(TypedDict):
    summary: JsonDict
    trends: AnalyticsTrends
    anomalies: list[AnomalyRecord]
    insights: list[str]
    recommendations: list[str]


class HealingActionRecord(TypedDict):
    action: str
    result: str
    message: str


class HealingResult(TypedDict):
    success: bool
    actions_taken: list[HealingActionRecord]
    message: str


class RestartServiceResult(TypedDict):
    success: bool
    service_endpoint: str
    action: str
    message: str


class ScaleServiceResult(TypedDict):
    success: bool
    service_endpoint: str
    replicas: str
    action: str
    message: str
