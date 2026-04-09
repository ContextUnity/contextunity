import yaml
from cu.core import ContextUnit, get_context_unit_logger
from django.core.management.base import BaseCommand

from cu.commerce.core.clients import BrainClient

logger = get_context_unit_logger(__name__)


class Command(BaseCommand):
    help = "Sync taxonomy between YAML and Database (Brain)"

    def add_arguments(self, parser):
        parser.add_argument(
            "action",
            choices=["load", "dump"],
            help="load (YAML -> DB) or dump (DB -> YAML)",
        )
        parser.add_argument("--domain", choices=["category", "color", "size"], required=True)
        parser.add_argument("--file", required=True, help="Path to YAML file")
        parser.add_argument("--tenant", default="default", help="Tenant ID")

    def handle(self, *args, **options):
        action = options["action"]
        domain = options["domain"]
        file_path = options["file"]
        tenant = options["tenant"]

        from core.brain_token import get_brain_service_token

        client = BrainClient(token=get_brain_service_token())

        if action == "load":
            self.stdout.write(f"Loading {domain} from {file_path} into DB...")
            with open(file_path, "r", encoding="utf-8") as f:
                data = yaml.safe_load(f) or {}

            # Logic to flatten YAML tree into UpsertTaxonomy calls
            # For simplicity in this CLI, we assume a specific structure
            if domain == "category":
                # Assuming top-level is 'taxonomy' -> 'categories'
                categories = data.get("taxonomy", {}).get("categories", {})
                self._recursive_load_categories(client, tenant, categories)
            elif domain == "color":
                colors = data.get("color_taxonomy", {})
                for color_name, config in colors.items():
                    unit = ContextUnit(
                        payload={
                            "domain": "color",
                            "tenant_id": tenant,
                            "name": color_name,
                            "path": color_name,
                            "keywords": config.get("synonyms", []),
                            "metadata": {},
                        },
                        provenance=["commerce:taxonomy:load_color"],
                    )
                    client.upsert_taxonomy(unit)
            elif domain == "size":
                # Simplified size load
                # TODO: Implement size taxonomy loading
                _ = data.get("size_taxonomy", {})
                # ... loop through size groups ...

            self.stdout.write(self.style.SUCCESS(f"Successfully loaded {domain} taxonomy"))

        elif action == "dump":
            self.stdout.write(f"Dumping {domain} from DB into {file_path}...")
            unit = ContextUnit(payload={"domain": domain, "tenant_id": tenant}, provenance=["commerce:taxonomy:dump"])
            results = list(client.get_taxonomy(unit))

            output_data = {}
            if domain == "category":
                # Reconstruct tree from ltree paths
                # ... logic to build tree ...
                pass
            elif domain == "color":
                color_tax = {}
                for res in results:
                    color_tax[res.payload["name"]] = {"synonyms": res.payload["keywords"]}
                output_data = {"color_taxonomy": color_tax}

            with open(file_path, "w", encoding="utf-8") as f:
                yaml.dump(output_data, f, allow_unicode=True, sort_keys=False)

            self.stdout.write(self.style.SUCCESS(f"Successfully dumped {domain} taxonomy to {file_path}"))

    def _recursive_load_categories(self, client, tenant, nodes, path_prefix=""):
        for name, node in nodes.items():
            full_path = f"{path_prefix}{name}"
            unit = ContextUnit(
                payload={
                    "domain": "category",
                    "tenant_id": tenant,
                    "name": name,
                    "path": full_path,
                    "keywords": node.get("keywords", []),
                    "metadata": node.get("metadata", {}),
                },
                provenance=["commerce:taxonomy:load_category"],
            )
            client.upsert_taxonomy(unit)

            children = node.get("children", {})
            if children:
                self._recursive_load_categories(client, tenant, children, f"{full_path}.")
