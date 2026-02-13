"""Memory statistics and events views."""

from datetime import datetime, timedelta

from django.db.models import Count, Sum, Avg
from django.shortcuts import render

from src.contextunity.models import MemoryEvent, MemoryStats


def memory_stats(request):
    """Memory statistics dashboard."""
    tenant_id = request.GET.get("tenant_id", "")
    layer = request.GET.get("layer", "")
    
    # Latest stats
    stats_qs = MemoryStats.objects.all()
    
    if tenant_id:
        stats_qs = stats_qs.filter(tenant_id=tenant_id)
    if layer:
        stats_qs = stats_qs.filter(layer=layer)
    
    # Get latest stats per layer/tenant
    latest_stats = stats_qs.order_by("-recorded_at").distinct("layer", "tenant_id")
    
    # Aggregate by layer
    layer_stats = {}
    for stat in latest_stats:
        layer_key = stat.layer
        if layer_key not in layer_stats:
            layer_stats[layer_key] = {
                "total_items": 0,
                "total_size_bytes": 0,
                "items_added_24h": 0,
                "items_accessed_24h": 0,
            }
        
        layer_stats[layer_key]["total_items"] += stat.total_items
        layer_stats[layer_key]["total_size_bytes"] += stat.total_size_bytes
        layer_stats[layer_key]["items_added_24h"] += stat.items_added_24h
        layer_stats[layer_key]["items_accessed_24h"] += stat.items_accessed_24h
    
    # Recent memory events
    time_range = request.GET.get("range", "24h")
    now = datetime.now()
    if time_range == "24h":
        time_start = now - timedelta(hours=24)
    elif time_range == "7d":
        time_start = now - timedelta(days=7)
    elif time_range == "30d":
        time_start = now - timedelta(days=30)
    else:
        time_start = now - timedelta(hours=24)
    
    events_qs = MemoryEvent.objects.filter(created_at__gte=time_start)
    if tenant_id:
        events_qs = events_qs.filter(tenant_id=tenant_id)
    
    # Event statistics
    event_stats = events_qs.aggregate(
        total=Count("id"),
        by_type=Count("id", group_by="data_type"),
    )
    
    # Recent events
    recent_events = events_qs.order_by("-created_at")[:50]
    
    context = {
        "layer_stats": layer_stats,
        "recent_events": recent_events,
        "event_stats": event_stats,
        "tenant_id": tenant_id,
        "layer": layer,
        "time_range": time_range,
    }
    return render(request, "dashboard/memory.html", context)


def memory_events(request):
    """Memory events list."""
    tenant_id = request.GET.get("tenant_id", "")
    data_type = request.GET.get("data_type", "")
    subagent_id = request.GET.get("subagent_id", "")
    
    events_qs = MemoryEvent.objects.all()
    
    if tenant_id:
        events_qs = events_qs.filter(tenant_id=tenant_id)
    if data_type:
        events_qs = events_qs.filter(data_type=data_type)
    if subagent_id:
        events_qs = events_qs.filter(subagent_id=subagent_id)
    
    events = events_qs.order_by("-created_at")[:100]
    
    context = {
        "events": events,
        "tenant_id": tenant_id,
        "data_type": data_type,
        "subagent_id": subagent_id,
    }
    return render(request, "dashboard/memory_events.html", context)
