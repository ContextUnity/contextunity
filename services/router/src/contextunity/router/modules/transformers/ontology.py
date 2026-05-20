"""Transformer: taxonomy.json -> ontology.json (schema-first)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from contextunity.brain.ingestion.rag.config import get_assets_paths, load_config
from contextunity.brain.ingestion.rag.graph.builder import ALLOWED_RELATION_LABELS
from contextunity.brain.ingestion.rag.settings import RagIngestionConfig
from contextunity.core import get_contextunit_logger

from contextunity.router.core import BaseTransformer, ContextUnit

logger = get_contextunit_logger(__name__)

_DEFAULT_ENTITY_TYPES: list[str] = [
    "Concept",
    "Principle",
    "Practice",
    "Person",
    "Resource",
    "Event",
]


def build_ontology_from_taxonomy(*, config: RagIngestionConfig, overwrite: bool = True) -> Path:
    """Generate ``ontology.json`` containing entity type and relation label whitelists
    derived from the graph builder's ``ALLOWED_RELATION_LABELS``.

    Skips writing if the file already exists and *overwrite* is ``False``.
    Returns the output path.
    """
    paths = get_assets_paths(config)
    taxonomy_path = paths["taxonomy"]
    ontology_path = paths["ontology"]

    if ontology_path.exists() and not overwrite:
        return ontology_path

    # Allowed labels should stay aligned with graph extraction whitelist.
    allowed_labels = sorted(list(ALLOWED_RELATION_LABELS))

    # Conservative: only a subset is used as runtime facts to avoid noisy spam.
    runtime_fact_labels = [
        "CAUSES",
        "LEADS_TO",
        "ENABLES",
        "REQUIRES",
        "SUPPORTS",
        "OPPOSES",
        "PREVENTS",
        "RESULTS_IN",
        "IS_A",
        "IS_PART_OF",
        "INCLUDES",
        "EXAMPLE_OF",
        "APPLIES_TO",
        "IS_ABOUT",
    ]
    runtime_fact_labels = [x for x in runtime_fact_labels if x in ALLOWED_RELATION_LABELS]

    payload = {
        "version": "1.0",
        "entity_types": _DEFAULT_ENTITY_TYPES,
        "relations": {
            "allowed_labels": allowed_labels,
            "runtime_fact_labels": runtime_fact_labels,
            "notes": "Graph storage is currently undirected; labels may be directional but are treated as hints.",
        },
        "constraints": {
            "max_entity_label_chars": 120,
            "min_entity_label_chars": 2,
        },
        "inputs": {
            "taxonomy_path": str(taxonomy_path),
        },
    }

    ontology_path.parent.mkdir(parents=True, exist_ok=True)
    ontology_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    logger.info("ontology: wrote %s", ontology_path)
    return ontology_path


class OntologyTransformer(BaseTransformer):
    """Ingestion stage transformer: taxonomy.json -> ontology.json."""

    name = "ingestion.ontology"

    def __init__(self) -> None:
        """Initialize the ``RagIngestionConfig`` slot — populated later via ``configure()``."""
        super().__init__()
        self._config: RagIngestionConfig | None = None

    def configure(self, params: dict[str, Any] | None) -> None:
        """Extract ``RagIngestionConfig`` from *params* for later use in ``transform``."""
        super().configure(params)
        cfg = (params or {}).get("config")
        if isinstance(cfg, RagIngestionConfig):
            self._config = cfg
        elif isinstance(cfg, dict):
            self._config = RagIngestionConfig.model_validate(cfg)
        else:
            self._config = None

    async def transform(self, unit: ContextUnit) -> ContextUnit:
        """Resolve ingestion config (payload → metadata → self._config → default),
        run ``build_ontology_from_taxonomy``, and store the output path in ``metadata.ontology_path``.
        """
        unit.provenance.append(self.name)

        payload = unit.payload or {}
        if not isinstance(payload, dict):
            payload = {}
        metadata = payload.get("metadata", {}) if isinstance(payload.get("metadata"), dict) else {}

        cfg = None
        if isinstance(payload.get("content"), RagIngestionConfig):
            cfg = payload.get("content")
        elif isinstance(payload.get("content"), dict):
            cfg = RagIngestionConfig.model_validate(payload.get("content"))
        elif isinstance(metadata.get("ingestion_config"), RagIngestionConfig):
            cfg = metadata["ingestion_config"]
        elif isinstance(metadata.get("ingestion_config"), dict):
            cfg = RagIngestionConfig.model_validate(metadata["ingestion_config"])
        elif isinstance(metadata.get("config"), RagIngestionConfig):
            cfg = metadata["config"]
        elif isinstance(metadata.get("config"), dict):
            cfg = RagIngestionConfig.model_validate(metadata["config"])
        if cfg is None and self._config is not None:
            cfg = self._config
        if cfg is None:
            cfg = load_config()

        overwrite = bool(metadata.get("overwrite", self.params.get("overwrite", True)))
        out = build_ontology_from_taxonomy(config=cfg, overwrite=overwrite)
        metadata["ontology_path"] = str(out)
        payload["metadata"] = metadata
        unit.payload = payload
        return unit


__all__ = ["build_ontology_from_taxonomy", "OntologyTransformer"]
