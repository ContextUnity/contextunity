import json

from asgiref.sync import async_to_sync
from contextcore.token_utils import extract_token_from_http_request
from django.db.models import Q
from django.http import JsonResponse
from django.shortcuts import render
from django.views.decorators.http import require_http_methods
from rest_framework.decorators import api_view

from src.harvester.models import DealerProduct


def _serialize_canonical_product(cp):
    """Helper to serialize an Oscar Product for the matcher UI."""
    if not cp:
        return None
    cat_name = ""
    first_cat = cp.categories.first()
    if first_cat:
        cat_name = first_cat.name
    return {
        "id": cp.id,
        "title": cp.title,
        "upc": getattr(cp, "upc", "") or "",
        "category": cat_name,
    }


@require_http_methods(["GET"])
def matcher_view(request):
    """Renders the HTML shell and AG-Grid container for the AI Matcher panel."""
    from src.harvester.models import Dealer

    unmatched_count = DealerProduct.objects.filter(
        canonical_product__isnull=True,
        status__in=["raw", "enriched", "enriching", "error"],
    ).count()
    pending_review_count = DealerProduct.objects.filter(
        matching_status="pending_review",
    ).count()

    # Load dealers and brands for filters
    dealers = list(Dealer.objects.values("id", "name", "code").order_by("name"))

    # Get brands that exist in unmatched products
    brands = list(
        DealerProduct.objects.filter(
            brand__isnull=False,
            # We fetch all brands to let the filter explore even matched products, but we can limit
        )
        .values_list("brand__name", flat=True)
        .distinct()
        .order_by("brand__name")
    )

    return render(
        request,
        "pim/matcher.html",
        {
            "unmatched_count": unmatched_count,
            "pending_review_count": pending_review_count,
            "dealers": dealers,
            "brands": brands,
        },
    )


@api_view(["GET"])
def pending_matches_api(request):
    """
    AG-Grid server-side data source for the Matcher panel.

    Returns DealerProducts in `pending_review` status with their
    suggested canonical product for human approval.
    """
    start_row = int(request.GET.get("startRow", 0))
    end_row = int(request.GET.get("endRow", 100))
    limit = end_row - start_row

    status_filter = request.GET.get("status", "pending_review")
    dealer_filter = request.GET.get("dealer", "")
    brand_filter = request.GET.get("brand", "")
    search_query = request.GET.get("search", "")

    rows = []

    if status_filter == "unmatched":
        # Unlinked supplier products (DealerProducts without canonical Oscar product)
        queryset = DealerProduct.objects.filter(
            canonical_product__isnull=True,
        ).exclude(matching_status="pending_review")

        if dealer_filter:
            queryset = queryset.filter(dealer__code=dealer_filter)
        if brand_filter:
            queryset = queryset.filter(brand__name__iexact=brand_filter)
        if search_query:
            queryset = queryset.filter(
                Q(name__icontains=search_query)
                | Q(sku__icontains=search_query)
                | Q(brand__name__icontains=search_query)
                | Q(category__icontains=search_query)
            )

        queryset = queryset.select_related("dealer", "brand").order_by("dealer__name", "brand__name", "name")
        total = queryset.count()
        page = queryset[start_row:end_row]

        for dp in page:
            rows.append(
                {
                    "id": dp.id,
                    "dealer_name": dp.dealer.name if dp.dealer else str(dp.dealer_id),
                    "brand": str(dp.brand) if dp.brand else "",
                    "category": dp.category,
                    "name": dp.name,
                    "sku": dp.sku,
                    "variant": dp.variant,
                    "quantity": dp.quantity,
                    "price_retail_uah": str(dp.price_retail_uah) if dp.price_retail_uah else None,
                    "matching_status": "unmatched",
                }
            )

        return JsonResponse(
            {
                "rows": rows,
                "lastRow": total if len(rows) < limit else -1,
                "totalRowCount": total,
            }
        )

    # Default (pending_review, matched) uses DealerProduct
    if status_filter == "matched":
        queryset = DealerProduct.objects.filter(
            matching_status__in=["matched", "manual", "approved"],
            canonical_product__isnull=False,
        )
    else:  # pending_review
        queryset = DealerProduct.objects.filter(matching_status="pending_review")

    if dealer_filter:
        queryset = queryset.filter(dealer__code=dealer_filter)
    if brand_filter:
        queryset = queryset.filter(brand__name__iexact=brand_filter)

    queryset = queryset.select_related("canonical_product", "dealer").prefetch_related("canonical_product__categories")

    # ── Server-side sorting (AG Grid sends sortField + sortDir) ──
    sort_field = request.GET.get("sortField", "")
    sort_dir = request.GET.get("sortDir", "asc")
    SORT_MAP = {
        "matching_confidence": "matching_confidence",
        "matching_status": "matching_status",
        "name": "name",
        "sku": "sku",
        "dealer_name": "dealer__name",
        "brand": "brand__name",
        "quantity": "quantity",
        "price_retail_uah": "price_retail_uah",
    }
    if sort_field in SORT_MAP:
        order = SORT_MAP[sort_field]
        if sort_dir == "desc":
            order = f"-{order}"
        queryset = queryset.order_by(order, "id")
    else:
        queryset = queryset.order_by("-matching_confidence", "id")

    # Search filter
    if search_query:
        queryset = queryset.filter(
            Q(name__icontains=search_query)
            | Q(sku__icontains=search_query)
            | Q(brand__name__icontains=search_query)
            | Q(canonical_product__title__icontains=search_query)
            | Q(canonical_product__upc__icontains=search_query)
        )

    total = queryset.count()
    page = queryset[start_row:end_row]

    for dp in page:
        suggested = _serialize_canonical_product(dp.canonical_product)

        # For pending_review: canonical_product is None, read proposed Oscar ID from notes
        if not suggested and dp.matching_status == "pending_review" and dp.matching_notes:
            import re as _re

            m = _re.search(r"proposed_oscar_id:(\d+)", dp.matching_notes)
            if m:
                from django.apps import apps

                Product = apps.get_model("catalogue", "Product")
                try:
                    proposed = Product.objects.prefetch_related("categories").get(pk=int(m.group(1)))
                    suggested = _serialize_canonical_product(proposed)
                except Product.DoesNotExist:
                    pass

        rows.append(
            {
                "id": dp.id,
                "dealer_name": dp.dealer.name if dp.dealer else str(dp.dealer_id),
                "sku": dp.sku,
                "name": dp.name,
                "variant": dp.variant,
                "quantity": dp.quantity,
                "brand": str(dp.brand) if dp.brand else "",
                "category": dp.category,
                "price_retail_uah": str(dp.price_retail_uah) if dp.price_retail_uah else None,
                "matching_status": dp.matching_status,
                "matching_confidence": dp.matching_confidence,
                "matching_notes": dp.matching_notes,
                "suggested_product": suggested,
            }
        )

    return JsonResponse(
        {
            "rows": rows,
            "lastRow": total if len(rows) < limit else -1,
            "totalRowCount": total,
        }
    )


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

        import re

        from django.apps import apps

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
    from django.apps import apps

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


@api_view(["POST"])
def dispatch_workflow_api(request):
    """
    Triggers the Matcher graph via Router's ExecuteAgent gRPC.

    Runs in a background thread — returns immediately with accepted status.
    Progress is tracked via file-based store and polled by the PIM UI.
    """
    import threading

    try:
        body = request.data
        custom_prompt = body.get("custom_prompt", "")
        dealer_code = body.get("dealer_code", "")
        target_brand = body.get("target_brand", "")
        force_not_matched = body.get("force_not_matched", False)

        # Try HTTP token first (API clients), fallback to service token (PIM UI)
        token = extract_token_from_http_request(request)
        if not token:
            from contextcore.tokens import get_brain_service_token

            token = get_brain_service_token("commerce")

        tenant_id = token.allowed_tenants[0] if token.allowed_tenants else "traverse"

        def _run_in_background():
            import asyncio

            async def _execute_graph():
                from contextcore.sdk import RouterClient

                async with RouterClient(token=token) as client:
                    # Read project-scoped RLM config for the matcher
                    from django.conf import settings

                    rlm_api_key = getattr(settings, "MATCHER_RLM_API_KEY", "")
                    rlm_model = getattr(settings, "MATCHER_RLM_MODEL", "")

                    resp = await client.execute_agent(
                        graph_name="rlm_bulk_matcher",
                        payload={
                            "tenant_id": tenant_id,
                            "dealer_code": dealer_code,
                            "target_brand": target_brand,
                            "custom_prompt": custom_prompt,
                            "rlm_api_key": rlm_api_key,
                            "rlm_model": rlm_model,
                            "force_not_matched": force_not_matched,
                        },
                        tenant_id=tenant_id,
                    )
                    return resp

            loop = asyncio.new_event_loop()
            try:
                loop.run_until_complete(_execute_graph())
            except Exception as exc:
                import traceback

                traceback.print_exc()
                # Report error to progress store so UI stops spinning
                try:
                    import time

                    from src.mcp.tools._matcher_progress import append_event, get_latest_run_id

                    rid = get_latest_run_id()
                    if rid:
                        err_msg = str(exc)
                        if "Cancelling all calls" in err_msg or "StatusCode.UNAVAILABLE" in err_msg:
                            err_msg = "З'єднання з сервером перервано або скасовано (Router unavailable)."
                        else:
                            err_msg = f"Помилка: {err_msg[:200]}"

                        append_event(
                            rid,
                            {
                                "ts": time.time(),
                                "event": "stage",
                                "stage": "rlm",
                                "status": "error",
                                "message": err_msg,
                            },
                        )
                except Exception:
                    pass
            finally:
                loop.close()

        thread = threading.Thread(target=_run_in_background, daemon=True)
        thread.start()

        return JsonResponse(
            {
                "status": "accepted",
                "message": "Matcher started in the background.",
            }
        )
    except Exception as e:
        import traceback

        traceback.print_exc()
        return JsonResponse({"status": "error", "message": f"Dispatch failed: {str(e)}"}, status=500)


@api_view(["POST"])
def run_stage_api(request):
    """
    Run specific stages of the matcher pipeline manually for debugging.
    State is persisted in /tmp/matcher_state.json.
    """
    try:
        body = request.data
        stage = body.get("stage")
        tenant_id = body.get("tenant_id", "traverse")
        dealer_code = body.get("dealer_code", "")
        target_brand = body.get("target_brand", "")
        search_query = body.get("search_query", "")
        force_not_matched = body.get("force_not_matched", False)

        state_file = "/tmp/matcher_state.json"

        def _load_state():
            import os

            if os.path.exists(state_file):
                try:
                    with open(state_file, "r") as f:
                        return json.load(f)
                except Exception:
                    pass
            return {}

        def _save_state(state):
            with open(state_file, "w") as f:
                json.dump(state, f)

        state = _load_state()

        async def _run_stage():
            # Bypass StreamExecutor/Router requirement for local debugging
            from src.mcp.tools import registry
            from src.modules.matcher.activities import execute_duckdb_match

            tools = registry.tools

            heuristic_semantic_match = tools.get("heuristic_semantic_match")
            export_catalogs_as_parquet = tools.get("export_catalogs_as_parquet")
            bulk_link_products = tools.get("bulk_link_products")

            if stage == "heuristic":
                if not heuristic_semantic_match:
                    return {"error": "heuristic_semantic_match tool not found in registry"}
                res = await heuristic_semantic_match(
                    tenant_id=tenant_id, dealer=dealer_code, brand=target_brand, search_query=search_query
                )
                return res

            elif stage == "export":
                if not export_catalogs_as_parquet:
                    return {"error": "export_catalogs_as_parquet tool not found in registry"}
                res = await export_catalogs_as_parquet(
                    dealer=dealer_code, brand=target_brand, force_not_matched=force_not_matched
                )
                state.update(res)
                _save_state(state)
                return res

            elif stage == "duckdb":
                if "unmatched_url" not in state:
                    return {"error": "No unmatched_url in state. Run 'export' stage first."}
                res = await execute_duckdb_match(
                    tenant_id, state["unmatched_url"], state["canonical_url"], state["leftovers_put_url"]
                )
                filtered_res = {k: v for k, v in res.items() if k != "duckdb_matches"}
                state["duckdb_matches"] = res.get("duckdb_matches", [])
                _save_state(state)
                return filtered_res

            elif stage == "save":
                if "duckdb_matches" not in state:
                    return {"error": "No duckdb_matches in state. Run 'duckdb' stage first."}

                matches = state["duckdb_matches"]
                if not matches:
                    return {"saved": 0}

                matches_payload = [
                    {
                        "dealer_product_id": m.get("supplier_id"),
                        "oscar_product_id": m.get("site_id"),
                        "confidence": 1.0,
                        "notes": "DuckDB exact match (EAN/barcode)",
                    }
                    for m in matches
                ]
                if not bulk_link_products:
                    return {"error": "bulk_link_products tool not found in registry"}
                result = await bulk_link_products(matches=matches_payload, mode="exact")
                return result

            elif stage == "rlm":
                # RLM runs via dispatch_workflow_api (fire-and-forget), not here
                return {"error": "Use /pim/matcher/api/dispatch/ for RLM matching"}

            else:
                return {"error": f"Unknown stage: {stage}"}

        result = async_to_sync(_run_stage)()

        if "error" in result:
            return JsonResponse({"status": "error", "message": result["error"]}, status=400)

        return JsonResponse(
            {
                "status": "ok",
                "message": f"Stage '{stage}' executed successfully.",
                "result": result,
            }
        )
    except Exception as e:
        import traceback

        traceback.print_exc()
        return JsonResponse({"status": "error", "message": f"Stage {stage} failed: {str(e)}"}, status=500)


@api_view(["GET"])
def matcher_stats_api(request):
    """Returns matching statistics for a selected brand."""
    brand = request.GET.get("brand", "")
    if not brand:
        return JsonResponse({"error": "Brand required"}, status=400)

    from django.apps import apps

    Product = apps.get_model("catalogue", "Product")

    supplier_total = DealerProduct.objects.filter(brand__name__iexact=brand).count()

    # Simple heuristic to find Site products by brand Name or Title
    site_total = Product.objects.filter(Q(brand__name__iexact=brand) | Q(title__icontains=brand)).count()

    matched = DealerProduct.objects.filter(brand__name__iexact=brand, canonical_product__isnull=False).count()

    percent = (matched / supplier_total * 100) if supplier_total > 0 else 0

    return JsonResponse(
        {
            "supplier_count": supplier_total,
            "site_count": site_total,
            "matched_count": matched,
            "percent": round(percent, 1),
        }
    )


@api_view(["GET"])
def matcher_progress_api(request):
    """Poll matcher progress events.

    Query params:
        run_id: specific run (empty = latest)
        since: event index to fetch from (for incremental polling)
    """
    from src.mcp.tools._matcher_progress import get_events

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
    from src.mcp.tools._matcher_progress import clear_run, get_latest_run_id

    run_id = get_latest_run_id()
    if run_id:
        clear_run(run_id)
    return JsonResponse({"ok": True})


@api_view(["POST"])
def matcher_progress_abort_api(request):
    """Signal an active matcher run to abort gracefully."""
    from src.mcp.tools._matcher_progress import get_latest_run_id, set_abort

    run_id = get_latest_run_id()
    if run_id:
        set_abort(run_id)
    return JsonResponse({"ok": True})
