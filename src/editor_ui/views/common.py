"""
Editor UI Views — common utilities and shared views.
"""

from django.http import HttpResponse
from django.shortcuts import render
from django.views.decorators.csrf import csrf_exempt
from django.db.models import Q

from ...core.a2ui import A2UIRenderer


def sidebar_view(request):
    """Renders the main sidebar component."""
    return render(request, "editor_ui/sidebar.html")


def apply_smart_filtering(queryset, query_str, fields, stock_field="quantity"):
    """
    Applies smart filtering logic:
    Space = AND (narrow)
    Comma = OR (options)
    + = OR (groups)
    - = Exclude
    > / < = Stock Quantity Filter
    """
    if not query_str:
        return queryset

    final_q = Q()

    # Split by + for OR groups
    groups = [g.strip() for g in query_str.split("+") if g.strip()]

    for group in groups:
        group_q = Q()
        # Split by space for AND tokens
        tokens = [t.strip() for t in group.split() if t.strip()]

        for token in tokens:
            # Handle Stock Filters
            if token.startswith(">"):
                try:
                    val = int(token[1:])
                    group_q &= Q(**{f"{stock_field}__gt": val})
                    continue
                except ValueError:
                    pass
            if token.startswith("<"):
                try:
                    val = int(token[1:])
                    group_q &= Q(**{f"{stock_field}__lt": val})
                    continue
                except ValueError:
                    pass

            is_negative = token.startswith("-")
            if is_negative:
                raw_token = token[1:]
            else:
                raw_token = token

            if not raw_token:
                continue

            # Split by comma for OR options
            options = [o.strip() for o in raw_token.split(",") if o.strip()]
            if not options:
                continue

            # Combine options with OR
            options_q = Q()
            for opt in options:
                # Search across all specified fields for this option
                field_q = Q()
                for field in fields:
                    field_q |= Q(**{f"{field}__icontains": opt})
                options_q |= field_q

            if is_negative:
                group_q &= ~options_q
            else:
                group_q &= options_q

        final_q |= group_q

    return queryset.filter(final_q)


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
