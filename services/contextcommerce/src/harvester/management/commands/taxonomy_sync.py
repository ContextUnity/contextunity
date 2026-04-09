"""
Universal taxonomy sync command.
Iterates over YAML files in a directory and upserts them to ContextBrain as dictionaries.
"""

import asyncio
from pathlib import Path

import yaml
from contextcore.sdk import BrainClient, ContextUnit
from django.core.management.base import BaseCommand


class Command(BaseCommand):
    help = "Sync dictionaries from YAML files to ContextBrain"

    def add_arguments(self, parser):
        parser.add_argument("--dir", type=str, help="Directory containing YAML files")

    def handle(self, *args, **options):
        asyncio.run(self._async_handle(*args, **options))

    async def _async_handle(self, *args, **options):
        # 1. Determine directory (env var or argument)
        from django.conf import settings

        raw_dir = options.get("dir") or getattr(settings, "HARVESTER_METADATA_DIR", "")
        if not raw_dir:
            self.stdout.write(
                self.style.ERROR("Metadata directory not specified (use --dir or HARVESTER_METADATA_DIR)")
            )
            return

        metadata_dir = Path(raw_dir).resolve()
        if not metadata_dir.exists():
            self.stdout.write(self.style.ERROR(f"Directory not found: {metadata_dir}"))
            return

        from core.brain_token import get_brain_service_token

        client = BrainClient(token=get_brain_service_token())

        # 2. Iterate over all YAML files
        yaml_files = list(metadata_dir.glob("*.yaml")) + list(metadata_dir.glob("*.yml"))
        if not yaml_files:
            self.stdout.write(self.style.WARNING(f"No YAML files found in {metadata_dir}"))
            return

        for file_path in yaml_files:
            taxonomy_key = file_path.stem  # e.g. 'categories', 'colors'
            self.stdout.write(f"Syncing taxonomy '{taxonomy_key}' from {file_path.name}...")

            try:
                with open(file_path, "r", encoding="utf-8") as f:
                    data = yaml.safe_load(f)

                # --- NEW: Domain-specific parsing in Commerce ---

                # 1. Categories (Hierarchical)
                if taxonomy_key == "categories" or "taxonomy" in data:
                    cats = data.get("categories", data.get("taxonomy", {}).get("categories", {}))

                    async def sync_node(node_key, node_data, parent_path=""):
                        path = f"{parent_path}.{node_key}" if parent_path else node_key
                        keywords = list(node_data.get("keywords", []))
                        if "name_ua" in node_data:
                            keywords.append(node_data["name_ua"])
                        if "name_en" in node_data:
                            keywords.append(node_data["name_en"])

                        metadata = {
                            "name_en": node_data.get("name_en"),
                            "attributes": node_data.get("attributes", []),
                        }
                        # Add patterns if present
                        if "patterns" in node_data:
                            metadata["patterns"] = node_data["patterns"]

                        unit = ContextUnit(
                            modality="taxonomy",
                            payload={
                                "domain": "categories",
                                "path": path,
                                "name": node_data.get("name_ua", node_key),
                                "keywords": list(set(keywords)),
                                "metadata": metadata,
                            },
                            provenance=["commerce:taxonomy_sync:categories"],
                        )
                        result = await client.upsert_taxonomy(unit)

                        for c_key, c_val in node_data.get("children", {}).items():
                            await sync_node(c_key, c_val, path)
                        return result

                    last_res = await sync_node(next(iter(cats)), cats[next(iter(cats))])
                    result_id = last_res.unit_id

                # 2. Colors (Flat with synonyms)
                elif taxonomy_key == "colors" or "color_taxonomy" in data:
                    colors = data.get("colors", data.get("color_taxonomy", {}).get("colors", {}))
                    for c_key, c_val in colors.items():
                        metadata = {"name_en": c_val.get("name_en")}
                        # Capture regex patterns from YAML
                        if "patterns" in c_val:
                            metadata["patterns"] = c_val["patterns"]

                        unit = ContextUnit(
                            modality="taxonomy",
                            payload={
                                "domain": "colors",
                                "path": c_key,
                                "name": c_val.get("name_uk", c_key),
                                "keywords": list(c_val.get("synonyms", [])),
                                "metadata": metadata,
                            },
                            provenance=["commerce:taxonomy_sync:colors"],
                        )
                        res = await client.upsert_taxonomy(unit)
                        result_id = res.unit_id

                # 3. Sizes or generic
                else:
                    items = data.get(taxonomy_key, data)
                    if isinstance(items, dict):
                        for k, v in items.items():
                            name = v.get("name", k) if isinstance(v, dict) else str(v)
                            meta = v if isinstance(v, dict) else {"value": v}
                            unit = ContextUnit(
                                modality="taxonomy",
                                payload={
                                    "domain": taxonomy_key,
                                    "path": str(k),
                                    "name": name,
                                    "keywords": [name, str(k)],
                                    "metadata": meta,
                                },
                                provenance=[f"commerce:taxonomy_sync:{taxonomy_key}"],
                            )
                            res = await client.upsert_taxonomy(unit)
                            result_id = res.unit_id
                    elif isinstance(items, list):
                        for item in items:
                            val = str(item)
                            unit = ContextUnit(
                                modality="taxonomy",
                                payload={
                                    "domain": taxonomy_key,
                                    "path": val,
                                    "name": val,
                                    "keywords": [val],
                                    "metadata": {},
                                },
                                provenance=[f"commerce:taxonomy_sync:{taxonomy_key}"],
                            )
                            res = await client.upsert_taxonomy(unit)
                            result_id = res.unit_id

                # --- Update local registry (ORM in Async) ---
                from asgiref.sync import sync_to_async
                from django.utils import timezone

                from src.harvester.models import Taxonomy

                @sync_to_async
                def _update_registry(key, uid):
                    Taxonomy.objects.update_or_create(
                        key=key,
                        defaults={
                            "name": key.replace("_", " ").title(),
                            "brain_unit_id": str(uid),
                            "last_sync_at": timezone.now(),
                        },
                    )

                await _update_registry(taxonomy_key, result_id)
                self.stdout.write(self.style.SUCCESS(f"✓ '{taxonomy_key}' synced."))

            except Exception as e:
                import traceback

                self.stdout.write(self.style.ERROR(f"✗ Failed to sync {taxonomy_key}: {e}"))
                self.stdout.write(traceback.format_exc())
