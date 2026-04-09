from django.http import JsonResponse
from rest_framework.decorators import api_view


@api_view(["GET"])
def matcher_progress_api(request):
    """Poll matcher progress events.

    Query params:
        run_id: specific run (empty = latest)
        since: event index to fetch from (for incremental polling)
    """
    from cu.commerce.mcp.tools._matcher_progress import get_events

    run_id = request.GET.get("run_id", "")
    since = int(request.GET.get("since", 0))

    resolved_run_id, events = get_events(run_id, since)

    return JsonResponse(
        {
            "run_id": resolved_run_id,
            "events": events,
            "next_since": since + len(events),
        }
    )


@api_view(["POST"])
def matcher_progress_clear_api(request):
    """Clear the current run's progress data."""
    from cu.commerce.mcp.tools._matcher_progress import clear_run, get_latest_run_id

    run_id = get_latest_run_id()
    if run_id:
        clear_run(run_id)
    return JsonResponse({"ok": True})


@api_view(["POST"])
def matcher_progress_abort_api(request):
    """Signal an active matcher run to abort gracefully."""
    from cu.commerce.mcp.tools._matcher_progress import get_latest_run_id, set_abort

    run_id = get_latest_run_id()
    if run_id:
        set_abort(run_id)
    return JsonResponse({"ok": True})
