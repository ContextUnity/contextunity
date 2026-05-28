"""Aggregation utilities for Brain data."""

from __future__ import annotations

from collections import defaultdict
from typing import Any


def aggregate_executions(executions: list[dict[str, Any]]) -> dict[str, Any]:
    """Aggregate agent executions into totals.

    Args:
        executions: List of execution dictionaries

    Returns:
        Aggregated totals dictionary
    """
    if not executions:
        return {
            "total": 0,
            "completed": 0,
            "failed": 0,
            "running": 0,
            "total_duration_ms": 0,
            "total_tokens": 0,
            "total_cost": 0.0,
        }

    total = len(executions)
    completed = sum(1 for e in executions if e.get("status") == "completed")
    failed = sum(1 for e in executions if e.get("status") == "failed")
    running = sum(1 for e in executions if e.get("status") == "running")

    total_duration_ms = sum(int(e.get("duration_ms", 0) or 0) for e in executions)
    total_tokens = sum(int(e.get("tokens_used", 0) or 0) for e in executions)
    total_cost = sum(float(e.get("cost_usd", 0) or 0) for e in executions)

    return {
        "total": total,
        "completed": completed,
        "failed": failed,
        "running": running,
        "total_duration_ms": total_duration_ms,
        "total_tokens": total_tokens,
        "total_cost": total_cost,
    }


class _ServiceBucket:
    """Accumulator for per-service aggregation."""

    __slots__ = ("total", "completed", "failed", "duration_ms", "tokens")

    def __init__(self) -> None:
        self.total: int = 0
        self.completed: int = 0
        self.failed: int = 0
        self.duration_ms: list[int] = []
        self.tokens: list[int] = []


def aggregate_by_service(executions: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Aggregate executions by service.

    Args:
        executions: List of execution dictionaries

    Returns:
        List of service aggregates
    """
    service_data: dict[str, _ServiceBucket] = defaultdict(_ServiceBucket)

    for e in executions:
        service = e.get("metadata", {}).get("service", "unknown")
        bucket = service_data[service]
        bucket.total += 1

        status = e.get("status")
        if status == "completed":
            bucket.completed += 1
        elif status == "failed":
            bucket.failed += 1

        if e.get("duration_ms"):
            bucket.duration_ms.append(int(e["duration_ms"]))
        if e.get("tokens_used"):
            bucket.tokens.append(int(e["tokens_used"]))

    services: list[dict[str, Any]] = []
    for service, bucket in service_data.items():
        avg_duration = (
            sum(bucket.duration_ms) / len(bucket.duration_ms) if bucket.duration_ms else 0
        )
        total_tokens = sum(bucket.tokens)

        services.append(
            {
                "service": service,
                "total": bucket.total,
                "completed": bucket.completed,
                "failed": bucket.failed,
                "success_rate": round(
                    (bucket.completed / bucket.total * 100) if bucket.total > 0 else 0,
                    1,
                ),
                "avg_duration_ms": round(avg_duration),
                "total_tokens": total_tokens,
            }
        )

    return sorted(services, key=lambda x: x["total"], reverse=True)


class _AgentBucket:
    """Accumulator for per-agent aggregation."""

    __slots__ = ("total", "completed", "failed", "duration_ms")

    def __init__(self) -> None:
        self.total: int = 0
        self.completed: int = 0
        self.failed: int = 0
        self.duration_ms: list[int] = []


def aggregate_by_agent(executions: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Aggregate executions by agent.

    Args:
        executions: List of execution dictionaries

    Returns:
        List of agent aggregates
    """
    agent_data: dict[str, _AgentBucket] = defaultdict(_AgentBucket)

    for e in executions:
        agent_id = e.get("agent_id", "unknown")
        bucket = agent_data[agent_id]
        bucket.total += 1

        status = e.get("status")
        if status == "completed":
            bucket.completed += 1
        elif status == "failed":
            bucket.failed += 1

        if e.get("duration_ms"):
            bucket.duration_ms.append(int(e["duration_ms"]))

    agents: list[dict[str, Any]] = []
    for agent_id, bucket in agent_data.items():
        avg_duration = (
            sum(bucket.duration_ms) / len(bucket.duration_ms) if bucket.duration_ms else 0
        )

        agents.append(
            {
                "agent_id": agent_id,
                "total": bucket.total,
                "completed": bucket.completed,
                "failed": bucket.failed,
                "success_rate": round(
                    (bucket.completed / bucket.total * 100) if bucket.total > 0 else 0,
                    1,
                ),
                "avg_duration_ms": round(avg_duration),
            }
        )

    return sorted(agents, key=lambda x: x["total"], reverse=True)[:10]
