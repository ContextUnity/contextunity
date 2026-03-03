from __future__ import annotations


def register(mcp):
    """Register product match progress tools."""

    @mcp.tool(tags={"products", "matcher"})
    async def report_matcher_progress(
        run_id: str = "",
        event: str = "info",
        stage: str = "",
        brand: str = "",
        status: str = "",
        message: str = "",
        suppliers: int = 0,
        site: int = 0,
        matched: int = 0,
        elapsed_ms: int = 0,
        brands_done: int = 0,
        brands_total: int = 0,
        tokens: int = 0,
        extra: str = "",
    ) -> dict:
        """Report matcher progress event. Called by Router node during brand-by-brand matching.

        Events are stored persistently and polled by the PIM UI.
        """
        import time

        from src.mcp.tools._matcher_progress import append_event

        ev = {
            "ts": time.time(),
            "run_id": run_id,
            "event": event,
            "stage": stage,
            "brand": brand,
            "status": status,
            "message": message,
            "suppliers": suppliers,
            "site": site,
            "matched": matched,
            "elapsed_ms": elapsed_ms,
            "brands_done": brands_done,
            "brands_total": brands_total,
            "tokens": tokens,
            "extra": extra,
        }
        append_event(run_id, ev)
        return {"ok": True}

    @mcp.tool(tags={"products", "matcher"})
    async def check_matcher_abort(run_id: str = "") -> dict:
        """Check if a matcher run should be aborted.

        Args:
            run_id: The run ID to check. If empty, checks the latest run.

        Returns:
            dict with boolean 'aborted'.
        """
        from src.mcp.tools._matcher_progress import get_latest_run_id, is_aborted

        rid = run_id or get_latest_run_id()
        if not rid:
            return {"aborted": False}

        return {"aborted": is_aborted(rid)}
