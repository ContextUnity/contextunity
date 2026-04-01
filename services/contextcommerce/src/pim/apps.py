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

        router_url = getattr(settings, "CONTEXTROUTER_GRPC_URL", "") or env("CONTEXTROUTER_GRPC_URL", default="")
        if not router_url:
            # Fallback: try SharedConfig
            try:
                from contextcore.config import get_core_config

                router_url = get_core_config().router_url
            except Exception:
                pass
        if not router_url:
            logger.warning("CONTEXTROUTER_GRPC_URL not set — skipping Router registration")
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

        router_url = getattr(settings, "CONTEXTROUTER_GRPC_URL", "")

        try:
            from contextcore import context_unit_pb2, router_pb2_grpc
            from contextcore.sdk.models import SecurityScopes
            from contextcore.signing import get_signing_backend
            from contextcore.token_utils import create_grpc_metadata_with_token
            from contextcore.tokens import ContextToken
        except ImportError:
            logger.warning("contextcore not installed — Commerce cannot register with Router.")
            return

        # Project identity comes from manifest (set during bootstrap)
        from contextcore.sdk.identity import get_tenant_id

        project_id = get_tenant_id()
        if not project_id:
            logger.warning("tenant_id not found — Commerce cannot register with Router.")
            return

        def _get_reasoning(model: str, setting_name: str) -> str:
            res = getattr(settings, setting_name, "")
            if res:
                return str(res).lower()
            if "gpt-5-mini" in model:
                return "minimal"
            return "none"

        gardener_model = getattr(settings, "CONTEXTROUTER_GARDENER_MODEL", "openai/gpt-5-mini")

        fb_models_str = getattr(settings, "CONTEXTROUTER_FALLBACK_MODELS", "")
        fallback_models = [m.strip() for m in fb_models_str.split(",") if m.strip()]

        payload = {
            "project_id": project_id,
            "fallback_keys": fallback_models,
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
                # ── Gardener v2: Normalization ──
                {
                    "name": "export_normalized_examples",
                    "type": "commerce",
                    "description": "Export already-normalized products as few-shot examples (source-isolated)",
                    "config": {"project_id": project_id},
                },
                {
                    "name": "export_products_for_normalization",
                    "type": "commerce",
                    "description": "Export products needing normalization by brand/source",
                    "config": {"project_id": project_id},
                },
                {
                    "name": "update_normalized_products",
                    "type": "commerce",
                    "description": "Write normalization results back to products",
                    "config": {"project_id": project_id},
                },
            ],
            # ── Graph: Gardener (template-based, model from config) ──
            "graph": {
                "name": "gardener",
                "template": "gardener",
                "config": {
                    "model_key": gardener_model,
                    "reasoning_effort": _get_reasoning(gardener_model, "CONTEXTROUTER_GARDENER_MODEL_REASONING"),
                    "fallback_keys": fallback_models,
                },
            },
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
            metadata = create_grpc_metadata_with_token(token, backend=get_signing_backend())

            channel = create_channel_sync(router_url)
            try:
                stub = router_pb2_grpc.RouterServiceStub(channel)
                unit = ContextUnit(
                    payload={"bundle": payload},
                    provenance=["contextcommerce:register_manifest"],
                )
                pb = unit.to_protobuf(context_unit_pb2)
                response = stub.RegisterManifest(pb, metadata=metadata, wait_for_ready=True, timeout=15)

                result = dict(response.payload)
                tool_names = [t["name"] for t in payload["tools"]]
                secret = str(result.get("stream_secret", ""))
                shield_url = str(result.get("shield_url", ""))

                logger.info(
                    "Registered ContextCommerce BiDi tools | tools=[%s] shield=%s",
                    ", ".join(tool_names),
                    shield_url or "none",
                )

                # ── Auto-sync API keys to Shield ──
                try:
                    keys_to_sync: list[tuple[str, str]] = []

                    # Collect per-task model keys
                    task_key_map = {
                        "CONTEXTROUTER_MATCHER_MODEL": "CONTEXTROUTER_MATCHER_MODEL_KEY",
                        "CONTEXTROUTER_GARDENER_MODEL": "CONTEXTROUTER_GARDENER_MODEL_KEY",
                        "CONTEXTROUTER_ENRICHMENT_MODEL": "CONTEXTROUTER_ENRICHMENT_MODEL_KEY",
                        "CONTEXTROUTER_WIKI_MODEL": "CONTEXTROUTER_WIKI_MODEL_KEY",
                        "CONTEXTROUTER_GENERATION_MODEL": "CONTEXTROUTER_GENERATION_MODEL_KEY",
                    }
                    for model_setting, key_setting in task_key_map.items():
                        model_name = getattr(settings, model_setting, "")
                        api_key = getattr(settings, key_setting, "")
                        if model_name and api_key:
                            role = model_setting.replace("CONTEXTROUTER_", "").lower()
                            keys_to_sync.append((role, api_key))

                    if keys_to_sync and shield_url:
                        from contextcore import shield_pb2_grpc
                        from contextcore.tokens import mint_service_token

                        shield_token = mint_service_token(
                            "commerce-shield-sync",
                            permissions=("shield:put_secret", "shield:secrets:write"),
                        )
                        shield_metadata = create_grpc_metadata_with_token(shield_token, backend=get_signing_backend())

                        shield_channel = create_channel_sync(shield_url)
                        try:
                            shield_stub = shield_pb2_grpc.ShieldServiceStub(shield_channel)
                            synced_roles: set[str] = set()

                            for role, api_key in keys_to_sync:
                                if role in synced_roles:
                                    continue
                                shield_path = f"{project_id}/api_keys/{role}"
                                try:
                                    unit = ContextUnit(
                                        payload={
                                            "path": shield_path,
                                            "value": api_key,
                                            "tenant_id": project_id,
                                            "created_by": "commerce:app_ready",
                                            "tags": {"type": "llm_api_key", "role": role},
                                        },
                                        provenance=["contextcommerce:sync_api_to_shield"],
                                        security=SecurityScopes(write=["secrets:write"]),
                                    )
                                    shield_stub.PutSecret(unit.to_protobuf(context_unit_pb2), metadata=shield_metadata)
                                    synced_roles.add(role)
                                    logger.info("Auto-synced API key to Shield: %s", shield_path)
                                except Exception as e:
                                    logger.warning("Failed to sync key for %s: %s", role, e)
                        finally:
                            shield_channel.close()
                except Exception as e:
                    logger.warning("Failed to auto-sync API keys to Shield: %s", e)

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
