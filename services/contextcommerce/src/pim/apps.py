import os
import tempfile

from contextcore import get_context_unit_logger
from django.apps import AppConfig

logger = get_context_unit_logger(__name__)


class PimConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "src.pim"
    verbose_name = "PIM"

    def ready(self):
        """Register tools with ContextRouter on startup."""
        import threading

        import environ
        from django.conf import settings

        env = environ.Env()

        # In dev (runserver), only run in the autoreload child (RUN_MAIN=true).
        # Under Gunicorn there's no autoreload — always run.
        is_gunicorn = "gunicorn" in env("SERVER_SOFTWARE", default="")
        is_dev_child = env("RUN_MAIN", default="") == "true"
        if not is_gunicorn and not is_dev_child:
            return

        # Under Gunicorn with multiple workers, only one should register.
        if is_gunicorn:
            import fcntl

            lock_path = os.path.join(tempfile.gettempdir(), ".contextcommerce_register.lock")
            try:
                self._lock_fd = open(lock_path, "w")
                fcntl.flock(self._lock_fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except OSError:
                return

        router_url = getattr(settings, "CONTEXT_ROUTER_URL", "") or env("CONTEXT_ROUTER_URL", default="")
        if not router_url:
            # Fallback: try SharedConfig
            try:
                from contextcore.config import get_core_config

                router_url = get_core_config().router_url
            except Exception:
                pass
        if not router_url:
            logger.warning("CONTEXT_ROUTER_URL not set — skipping Router registration")
            return

        thread = threading.Thread(
            target=self._register_with_router,
            daemon=True,
        )
        thread.start()

    def _register_with_router(self):
        """Background thread: register tools and open bidi stream."""
        import time

        from django.conf import settings

        router_url = getattr(settings, "CONTEXT_ROUTER_URL", "") or os.environ.get("CONTEXT_ROUTER_URL", "")

        try:
            from contextcore import context_unit_pb2, router_pb2_grpc
            from contextcore.sdk.models import SecurityScopes
            from contextcore.token_utils import create_grpc_metadata_with_token
            from contextcore.tokens import ContextToken
        except ImportError:
            logger.warning("contextcore not installed — Commerce cannot register with Router.")
            return

        # Built-in fallback project_id for Traverse (temporary until dynamic handling)
        project_id = getattr(settings, "CU_TENANT_ID", "traverse")

        payload = {
            "project_id": project_id,
            "tools": [
                # ── Matcher tools ──
                {
                    "name": "bulk_link_products",
                    "type": "commerce",
                    "description": "Approve match candidates programmatically",
                    "config": {"project_id": project_id},
                },
                {
                    "name": "export_unmatched_products",
                    "type": "commerce",
                    "description": "Export supplier products pending matching",
                    "config": {"project_id": project_id},
                },
                {
                    "name": "export_catalogs_as_parquet",
                    "type": "commerce",
                    "description": "Export catalogs to S3 as Parquet, return Presigned URLs",
                    "config": {"project_id": project_id},
                },
                {
                    "name": "export_site_products",
                    "type": "commerce",
                    "description": "Export canonical Site products (Oscar) for RLM matching",
                    "config": {"project_id": project_id},
                },
                {
                    "name": "export_taxonomies",
                    "type": "commerce",
                    "description": "Export taxonomies (colors, sizes, brands) for RLM",
                    "config": {"project_id": project_id},
                },
                {
                    "name": "export_manual_matches",
                    "type": "commerce",
                    "description": "Export manual/approved matches for few-shot learning",
                    "config": {"project_id": project_id},
                },
                {
                    "name": "export_matcher_brands",
                    "type": "commerce",
                    "description": "Return distinct Oscar brands for brand-by-brand matching",
                    "config": {"project_id": project_id},
                },
                {
                    "name": "report_matcher_progress",
                    "type": "commerce",
                    "description": "Report matcher progress for live UI updates",
                    "config": {"project_id": project_id},
                },
                {
                    "name": "heuristic_semantic_match",
                    "type": "commerce",
                    "description": "Fast heuristic exact/fuzzy match before RLM",
                    "config": {"project_id": project_id},
                },
                # ── Harvester tools ──
                {
                    "name": "fetch_vendor_data",
                    "type": "commerce",
                    "description": "Fetch raw data from vendor source",
                    "config": {"project_id": project_id},
                },
                {
                    "name": "transform_raw_data",
                    "type": "commerce",
                    "description": "Transform raw vendor data using supplier-specific transformer",
                    "config": {"project_id": project_id},
                },
                {
                    "name": "save_to_catalog",
                    "type": "commerce",
                    "description": "Save transformed products to Commerce catalog (DealerProduct)",
                    "config": {"project_id": project_id},
                },
                # ── Gardener tools ──
                {
                    "name": "poll_pending_products",
                    "type": "commerce",
                    "description": "Poll for products needing enrichment",
                    "config": {"project_id": project_id},
                },
                {
                    "name": "update_product_enrichment",
                    "type": "commerce",
                    "description": "Update product enrichment results",
                    "config": {"project_id": project_id},
                },
            ],
            # Workflow metadata — Worker discovers these at startup
            "workflows": [
                {
                    "name": "HarvestWorkflow",
                    "queue": "harvest-tasks",
                    "activities": ["fetch_vendor_data", "transform_raw_data", "save_to_catalog"],
                },
                {
                    "name": "GardenerWorkflow",
                    "queue": "gardener-tasks",
                    "activities": ["poll_pending_products", "call_gardener_graph", "update_product_enrichment"],
                },
                {
                    "name": "ProductMatchingWorkflow",
                    "queue": "matcher-tasks",
                    "activities": [
                        "export_catalogs",
                        "execute_duckdb_match",
                        "save_exact_matches",
                        "execute_router_rlm_match",
                    ],
                },
            ],
        }

        def do_register():
            from contextcore import ContextUnit
            from contextcore.grpc_utils import create_channel_sync

            token = ContextToken(
                token_id="commerce-service",  # nosec B106 — service identity, not a password
                permissions=(
                    "tools:register",
                    f"tools:register:{project_id}",
                ),
                allowed_tenants=(project_id,),
                exp_unix=time.time() + 300,
            )
            metadata = create_grpc_metadata_with_token(token)

            channel = create_channel_sync(router_url)
            try:
                stub = router_pb2_grpc.RouterServiceStub(channel)
                unit = ContextUnit(
                    payload=payload,
                    provenance=["contextcommerce:register_tools"],
                    security=SecurityScopes(write=[f"tools:register:{project_id}"]),
                )
                pb = unit.to_protobuf(context_unit_pb2)
                response = stub.RegisterTools(pb, metadata=metadata, wait_for_ready=True, timeout=15)

                result = dict(response.payload)
                tool_names = [t["name"] for t in payload["tools"]]
                secret = str(result.get("stream_secret", ""))

                logger.info("Registered ContextCommerce BiDi tools | tools=[%s]", ", ".join(tool_names))
                return secret
            finally:
                channel.close()

        logger.info("Registering Commerce BiDi tools with Router at %s...", router_url)
        try:
            stream_secret = do_register()
        except Exception as e:
            logger.error("Registration failed: %s", e)
            return

        if not stream_secret:
            logger.warning("No stream_secret returned — stream auth will fail.")

        try:
            from src.mcp.stream_executor import start_executor_stream

            tool_names = [t["name"] for t in payload["tools"]]

            start_executor_stream(
                router_url=router_url,
                project_id=project_id,
                tool_names=tool_names,
                register_fn=do_register,
                stream_secret=stream_secret,
            )
        except Exception as e:
            logger.warning("Stream executor failed to start: %s", e)
