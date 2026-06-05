"""Chart data API — JSON endpoint for ECharts.

NOTE: Execution data is now read from Brain, not Django DB.
This is a stub that returns empty chart data until Brain integration is complete.
"""

from django.http import JsonResponse

from contextunity.view.typing import AuthenticatedHttpRequest


def chart_data(request: AuthenticatedHttpRequest) -> JsonResponse:
    """JSON endpoint: chart data for agents or services."""
    # TODO: Read execution data from Brain via BrainDataClient
    return JsonResponse(
        {
            "labels": [],
            "completed": [],
            "failed": [],
            "running": [],
        }
    )
