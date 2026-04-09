import threading
import time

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

        from django.conf import settings

        from cu.commerce.pim.router_dispatch import get_or_mint_token

        token, tenant_id = get_or_mint_token(request, token_id="commerce-matcher")

        def _run_in_background():
            import asyncio

            async def _execute_graph():
                from cu.core.sdk import RouterClient

                async with RouterClient(token=token) as client:
                    resp = await client.execute_agent(
                        graph_name="rlm_bulk_matcher",
                        payload={
                            "dealer_code": dealer_code,
                            "target_brand": target_brand,
                            "custom_prompt": custom_prompt,
                            "force_not_matched": force_not_matched,
                            "rlm_model": getattr(settings, "CU_ROUTER_MATCHER_MODEL", "mercury-2"),
                            "rlm_reasoning": getattr(settings, "CU_ROUTER_MATCHER_MODEL_REASONING", "none"),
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
                    from cu.commerce.mcp.tools._matcher_progress import append_event, get_latest_run_id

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
