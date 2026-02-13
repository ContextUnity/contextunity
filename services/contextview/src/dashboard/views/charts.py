"""Chart data API — JSON endpoint for ECharts."""

from datetime import datetime, timedelta

from django.db.models import Count, Q
from django.http import JsonResponse

from src.contextunity.models import AgentExecution


def chart_data(request):
    """JSON endpoint: chart data for agents or services."""
    time_range = request.GET.get("range", "24h")
    group_by = request.GET.get("group_by", "service")  # service, agent, status
    
    # Calculate time filter
    now = datetime.now()
    if time_range == "24h":
        time_start = now - timedelta(hours=24)
    elif time_range == "7d":
        time_start = now - timedelta(days=7)
    elif time_range == "30d":
        time_start = now - timedelta(days=30)
    else:
        time_start = now - timedelta(hours=24)
    
    executions = AgentExecution.objects.filter(started_at__gte=time_start)
    
    if group_by == "service":
        qs = (
            executions.values("agent__service")
            .annotate(
                completed=Count("id", filter=Q(status="completed")),
                failed=Count("id", filter=Q(status="failed")),
                running=Count("id", filter=Q(status="running")),
            )
            .order_by("-completed")
        )
        labels = [d["agent__service"] or "unknown" for d in qs]
    elif group_by == "agent":
        agent_id = request.GET.get("agent_id", "")
        if agent_id:
            executions = executions.filter(agent__agent_id=agent_id)
        
        qs = (
            executions.values("agent__agent_name")
            .annotate(
                completed=Count("id", filter=Q(status="completed")),
                failed=Count("id", filter=Q(status="failed")),
                running=Count("id", filter=Q(status="running")),
            )
            .order_by("-completed")[:15]
        )
        labels = [d["agent__agent_name"] or "Unknown" for d in qs]
    else:  # status
        qs = (
            executions.values("status")
            .annotate(count=Count("id"))
            .order_by("-count")
        )
        labels = [d["status"] for d in qs]
        return JsonResponse({
            "labels": labels,
            "data": [d["count"] for d in qs],
        })
    
    completed = [d["completed"] for d in qs]
    failed = [d["failed"] for d in qs]
    running = [d.get("running", 0) for d in qs]
    
    return JsonResponse({
        "labels": labels,
        "completed": completed,
        "failed": failed,
        "running": running,
    })
