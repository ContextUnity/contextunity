import re

from django.apps import apps
from django.http import JsonResponse
from rest_framework.decorators import api_view

from cu.commerce.harvester.models import DealerProduct


@api_view(["POST"])
def approve_matches_api(request):
    """
    Approve AI-suggested matches (pending_review → approved).
    Reads the proposed Oscar product ID from matching_notes and sets canonical_product.
    """
    try:
        body = request.data
        ids = body.get("ids", [])
        if not ids:
            return JsonResponse({"status": "error", "message": "No IDs provided."}, status=400)

        Product = apps.get_model("catalogue", "Product")
        approved = 0
        errors = []

        for dp in DealerProduct.objects.filter(id__in=ids, matching_status="pending_review"):
            # Extract proposed_oscar_id from matching_notes
            oscar_id = None
            if dp.matching_notes:
                m = re.search(r"proposed_oscar_id:(\d+)", dp.matching_notes)
                if m:
                    oscar_id = int(m.group(1))

            if oscar_id:
                try:
                    Product.objects.get(pk=oscar_id)
                except Product.DoesNotExist:
                    errors.append(f"Oscar product {oscar_id} not found for DP {dp.id}")
                    continue
                dp.canonical_product_id = oscar_id
            dp.matching_status = "approved"
            dp.status = "matched"
            dp.save(update_fields=["canonical_product", "matching_status", "status", "updated_at"])
            approved += 1

        return JsonResponse(
            {
                "status": "ok",
                "message": f"Approved {approved} matches.",
                "approved": approved,
                "errors": errors,
            }
        )
    except Exception as e:
        return JsonResponse({"status": "error", "message": str(e)}, status=500)


@api_view(["POST"])
def reject_matches_api(request):
    """
    Reject AI-suggested matches (pending_review → rejected).
    Clears the canonical_product FK so the product goes back to unmatched.
    """
    try:
        body = request.data
        ids = body.get("ids", [])
        if not ids:
            return JsonResponse({"status": "error", "message": "No IDs provided."}, status=400)

        updated = DealerProduct.objects.filter(
            id__in=ids,
            matching_status="pending_review",
        ).update(
            matching_status="rejected",
            status="manual_review",
            canonical_product=None,
        )

        return JsonResponse(
            {
                "status": "ok",
                "message": f"Rejected {updated} matches.",
                "rejected": updated,
            }
        )
    except Exception as e:
        return JsonResponse({"status": "error", "message": str(e)}, status=500)


@api_view(["POST"])
def manual_assign_api(request):
    """
    Manually assign an Oscar Product (canonical_product_id) to a DealerProduct.
    Sets matching_status to 'manual' so RLM can learn from human assignments.
    """
    Product = apps.get_model("catalogue", "Product")

    try:
        body = request.data
        dealer_product_id = body.get("dealer_product_id")
        oscar_product_id = body.get("oscar_product_id")

        if not dealer_product_id:
            return JsonResponse({"status": "error", "message": "Missing dealer_product_id."}, status=400)

        dp = DealerProduct.objects.get(id=dealer_product_id)

        if oscar_product_id:
            cp = Product.objects.get(id=oscar_product_id)
            dp.canonical_product_id = cp.id
            dp.matching_status = "manual"
            dp.status = "matched"
            dp.matching_notes = "Manually assigned by operator."
            dp.matching_confidence = 1.0
            message = f"Successfully mapped to {cp.title}"
        else:
            # Unlink explicit
            dp.canonical_product_id = None
            dp.matching_status = "pending"
            dp.status = "raw"
            dp.matching_notes = "Manually unlinked by operator."
            dp.matching_confidence = 0.0
            message = "Successfully unlinked."

        dp.save(
            update_fields=["canonical_product_id", "matching_status", "status", "matching_notes", "matching_confidence"]
        )

        return JsonResponse({"status": "ok", "message": message})
    except DealerProduct.DoesNotExist:
        return JsonResponse({"status": "error", "message": "Supplier product not found."}, status=404)
    except Product.DoesNotExist:
        return JsonResponse({"status": "error", "message": "Oscar product not found."}, status=404)
    except Exception as e:
        return JsonResponse({"status": "error", "message": str(e)}, status=500)


@api_view(["POST"])
def wrong_match_api(request):
    """
    Record a wrong match — stores the reason in matching_notes for RLM learning,
    but resets the product to not_matched so it re-enters the matching pool.
    The WRONG: prefix in matching_notes is used by export_manual_matches to
    feed negative examples to the AI.
    """
    try:
        body = request.data
        ids = body.get("ids", [])
        reason = body.get("reason", "").strip()

        if not ids:
            return JsonResponse({"status": "error", "message": "No IDs provided."}, status=400)
        if not reason:
            return JsonResponse({"status": "error", "message": "Please provide a reason."}, status=400)

        products = DealerProduct.objects.filter(id__in=ids)
        updated = 0
        for dp in products:
            old_match = dp.canonical_product.title if dp.canonical_product else "none"
            dp.matching_status = "not_matched"
            dp.matching_notes = f"WRONG: {reason} (was: {old_match})"
            dp.canonical_product = None
            dp.matching_confidence = 0.0
            dp.save(update_fields=["matching_status", "matching_notes", "canonical_product", "matching_confidence"])
            updated += 1

        return JsonResponse(
            {
                "status": "ok",
                "message": f"Marked {updated} as wrong match.",
                "updated": updated,
            }
        )
    except Exception as e:
        return JsonResponse({"status": "error", "message": str(e)}, status=500)
