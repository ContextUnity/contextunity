import asyncio
import json
import os
import tempfile

from django.core.management.base import BaseCommand
from modules.matcher.activities import (
    execute_duckdb_match,
    execute_router_rlm_match,
)

STATE_FILE = os.path.join(tempfile.gettempdir(), "matcher_state.json")


class Command(BaseCommand):
    help = "Run specific stages of the matcher pipeline manually for debugging."

    def add_arguments(self, parser):
        parser.add_argument(
            "--stage",
            type=str,
            choices=["export", "duckdb", "save", "rlm", "all"],
            default="all",
            help="Which stage to run.",
        )
        parser.add_argument(
            "--tenant",
            type=str,
            default="traverse",
            help="Tenant ID.",
        )
        parser.add_argument(
            "--dealer",
            type=str,
            default="",
            help="Dealer Code (optional).",
        )
        parser.add_argument(
            "--brand",
            type=str,
            default="",
            help="Brand Name to match (optional).",
        )

    def handle(self, *args, **options):
        stage = options["stage"]
        tenant_id = options["tenant"]
        dealer_code = options["dealer"]
        brand = options["brand"]

        self.stdout.write(self.style.SUCCESS(f"Starting matcher stage: {stage} for tenant {tenant_id}"))

        try:
            asyncio.run(self.run_stages(stage, tenant_id, dealer_code, brand))
        except Exception as e:
            self.stderr.write(self.style.ERROR(f"Error running stage: {e}"))

    async def run_stages(self, stage, tenant_id, dealer_code, brand):
        state = self.load_state()

        if stage in ["all", "export"]:
            self.stdout.write("Running: export_catalogs_as_parquet")
            from cu.commerce.mcp.tools import registry

            export_tool = registry.tools.get("export_catalogs_as_parquet")
            result = await export_tool(dealer=dealer_code, brand=brand)
            self.stdout.write(json.dumps(result, indent=2))
            state.update(result)
            self.save_state(state)
            if stage != "all":
                return

        if stage in ["all", "duckdb"]:
            self.stdout.write("Running: execute_duckdb_match")
            if "unmatched_url" not in state:
                raise ValueError("No unmatched_url in state. Run 'export' stage first.")
            result = await execute_duckdb_match(
                tenant_id, state["unmatched_url"], state["canonical_url"], state["leftovers_put_url"]
            )
            self.stdout.write(json.dumps({k: v for k, v in result.items() if k != "duckdb_matches"}, indent=2))
            self.stdout.write(f"Lines of duckdb_matches: {len(result.get('duckdb_matches', []))}")
            state["duckdb_matches"] = result.get("duckdb_matches", [])
            self.save_state(state)
            if stage != "all":
                return

        if stage in ["all", "save"]:
            self.stdout.write("Running: save_exact_matches")
            if "duckdb_matches" not in state:
                raise ValueError("No duckdb_matches in state. Run 'duckdb' stage first.")
            matches = state["duckdb_matches"]
            if not matches:
                self.stdout.write("No exact matches to save.")
                if stage != "all":
                    return

            from cu.commerce.mcp.tools import registry

            bulk_link_products = registry.tools.get("bulk_link_products")

            matches_payload = [
                {
                    "dealer_product_id": m.get("supplier_id"),
                    "oscar_product_id": m.get("site_id"),
                    "confidence": 1.0,
                    "notes": "DuckDB exact match (EAN/barcode)",
                }
                for m in matches
            ]
            result = await bulk_link_products(matches=matches_payload, mode="exact")
            self.stdout.write(json.dumps(result, indent=2))
            if stage != "all":
                return

        if stage in ["all", "rlm"]:
            self.stdout.write("Running: execute_router_rlm_match")
            if "leftovers_get_url" not in state:
                raise ValueError("No leftovers_get_url in state. Run 'export' stage first.")
            result = await execute_router_rlm_match(
                tenant_id,
                state["leftovers_get_url"],
                state.get("s3_key_leftovers", ""),
                state.get("bucket_name", ""),
                "",
                dealer_code=dealer_code,
                target_brand=brand,
            )
            self.stdout.write(json.dumps(result, indent=2))

    def load_state(self):
        if os.path.exists(STATE_FILE):
            try:
                with open(STATE_FILE, "r") as f:
                    return json.load(f)
            except Exception:
                pass
        return {}

    def save_state(self, state):
        with open(STATE_FILE, "w") as f:
            json.dump(state, f)
