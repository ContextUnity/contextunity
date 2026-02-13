"""Aggregation utilities for Brain data."""

from typing import Any, Dict, List


def aggregate_executions(executions: List[Dict[str, Any]]) -> Dict[str, Any]:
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

    total_duration_ms = sum(e.get("duration_ms", 0) or 0 for e in executions)
    total_tokens = sum(e.get("tokens_used", 0) or 0 for e in executions)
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


def aggregate_by_service(executions: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Aggregate executions by service.

    Args:
        executions: List of execution dictionaries

    Returns:
        List of service aggregates
    """
    from collections import defaultdict

    service_data = defaultdict(
        lambda: {
            "total": 0,
            "completed": 0,
            "failed": 0,
            "duration_ms": [],
            "tokens": [],
        }
    )

    for e in executions:
        service = e.get("metadata", {}).get("service", "unknown")
        service_data[service]["total"] += 1

        status = e.get("status")
        if status == "completed":
            service_data[service]["completed"] += 1
        elif status == "failed":
            service_data[service]["failed"] += 1

        if e.get("duration_ms"):
            service_data[service]["duration_ms"].append(e["duration_ms"])
        if e.get("tokens_used"):
            service_data[service]["tokens"].append(e["tokens_used"])

    services = []
    for service, data in service_data.items():
        avg_duration = (
            sum(data["duration_ms"]) / len(data["duration_ms"])
            if data["duration_ms"]
            else 0
        )
        total_tokens = sum(data["tokens"])

        services.append(
            {
                "service": service,
                "total": data["total"],
                "completed": data["completed"],
                "failed": data["failed"],
                "success_rate": round(
                    (data["completed"] / data["total"] * 100)
                    if data["total"] > 0
                    else 0,
                    1,
                ),
                "avg_duration_ms": round(avg_duration),
                "total_tokens": total_tokens,
            }
        )

    return sorted(services, key=lambda x: x["total"], reverse=True)


def aggregate_by_agent(executions: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Aggregate executions by agent.

    Args:
        executions: List of execution dictionaries

    Returns:
        List of agent aggregates
    """
    from collections import defaultdict

    agent_data = defaultdict(
        lambda: {
            "total": 0,
            "completed": 0,
            "failed": 0,
            "duration_ms": [],
        }
    )

    for e in executions:
        agent_id = e.get("agent_id", "unknown")
        agent_data[agent_id]["total"] += 1

        status = e.get("status")
        if status == "completed":
            agent_data[agent_id]["completed"] += 1
        elif status == "failed":
            agent_data[agent_id]["failed"] += 1

        if e.get("duration_ms"):
            agent_data[agent_id]["duration_ms"].append(e["duration_ms"])

    agents = []
    for agent_id, data in agent_data.items():
        avg_duration = (
            sum(data["duration_ms"]) / len(data["duration_ms"])
            if data["duration_ms"]
            else 0
        )

        agents.append(
            {
                "agent_id": agent_id,
                "total": data["total"],
                "completed": data["completed"],
                "failed": data["failed"],
                "success_rate": round(
                    (data["completed"] / data["total"] * 100)
                    if data["total"] > 0
                    else 0,
                    1,
                ),
                "avg_duration_ms": round(avg_duration),
            }
        )

    return sorted(agents, key=lambda x: x["total"], reverse=True)[:10]
