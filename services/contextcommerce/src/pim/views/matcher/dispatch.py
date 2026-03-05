import threading

from contextcore.token_utils import extract_token_from_http_request
from django.http import JsonResponse
from rest_framework.decorators import api_view


@api_view(["POST"])
def dispatch_workflow_api(request):
    """
    Triggers the Matcher graph via Router's ExecuteAgent gRPC.

    Runs in a background thread — returns immediately with accepted status.
    Progress is tracked via file-based store and polled by the PIM UI.
    """
    try:
        body = request.data
        custom_prompt = body.get("custom_prompt", "")
        dealer_code = body.get("dealer_code", "")
        target_brand = body.get("target_brand", "")
        force_not_matched = body.get("force_not_matched", False)

        # Try HTTP token first (API clients), fallback to service token (PIM UI)
        token = extract_token_from_http_request(request)
        if not token:
            from contextcore.tokens import mint_service_token
            from django.conf import settings

            tenant_id = getattr(settings, "CU_TENANT_ID", "traverse")
            token = mint_service_token(
                token_id="commerce-matcher-view",
                permissions=("agent:execute", "router:invoke", "dispatcher:execute"),
                allowed_tenants=(tenant_id,),
                ttl_s=3600,
            )
        else:
            tenant_id = token.allowed_tenants[0] if token.allowed_tenants else "traverse"

        def _run_in_background():
            import asyncio

            async def _execute_graph():
                from contextcore.sdk import RouterClient

                async with RouterClient(token=token) as client:
                    from django.conf import settings

                    resp = await client.execute_agent(
                        graph_name="rlm_bulk_matcher",
                        payload={
                            "dealer_code": dealer_code,
                            "target_brand": target_brand,
                            "custom_prompt": custom_prompt,
                            "force_not_matched": force_not_matched,
                            "rlm_model": getattr(settings, "CONTEXTROUTER_MATCHER_MODEL", "mercury-2"),
                            "rlm_reasoning": getattr(settings, "CONTEXTROUTER_MATCHER_MODEL_REASONING", "none"),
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
