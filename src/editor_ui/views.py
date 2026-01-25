from django.shortcuts import render
from django.http import HttpResponse
from django.views.decorators.csrf import csrf_exempt
from ..core.a2ui import A2UIRenderer


def sidebar_view(request):
    """Renders the main sidebar component."""
    return render(request, "editor_ui/sidebar.html")


@csrf_exempt
def send_request(request):
    """Handles incoming agent commands from the UI."""
    command = request.POST.get("command")

    # Simulate Agent Response
    html = A2UIRenderer.render_thought("Overlord", f"Processing command: {command}")

    # Simulate a patch proposal (Test)
    if "update" in command.lower():
        html += A2UIRenderer.render_proposal(
            {"sku": "TRV-001", "changes": {"price": "1200 UAH", "stock": "50"}}
        )

    return HttpResponse(html)


def stream_updates(request):
    """Polling endpoint for agent status updates."""
    # Placeholder: Return latest thoughts from ContextUnit log
    return HttpResponse("")
