"""Image sync API views — PIM admin endpoints for background image processing."""

from django.http import JsonResponse
from rest_framework.decorators import api_view


@api_view(["GET"])
def image_sync_status_api(request):
    """Return current image sync statistics.

    Response: {dealer: {pending, stored, failed, total}, oscar: {...}, total_pending: N}
    """
    from cu.commerce.tasks.images import get_image_sync_status

    stats = get_image_sync_status()
    return JsonResponse(stats)


@api_view(["POST"])
def image_sync_dispatch_api(request):
    """Dispatch background image sync via Huey.

    Body (optional): {source: "dealer"|"horoshop"|"all", dealer_code: "..."}
    """
    try:
        from cu.commerce.tasks.images import sync_images_task

        body = request.data or {}
        source = body.get("source", "all")
        dealer_code = body.get("dealer_code")

        sync_images_task(source=source, dealer_code=dealer_code)

        return JsonResponse(
            {"status": "accepted", "message": f"Image sync ({source}) dispatched to background worker."}
        )
    except Exception as e:
        return JsonResponse({"status": "error", "message": str(e)}, status=500)
