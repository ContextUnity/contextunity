"""Typed loader for the contract-neutral Phase 4 seed-44 scenario corpus."""

from __future__ import annotations

import hashlib
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from contextunity.core.parsing import json_loads
from contextunity.core.types import JsonDict, is_json_dict

from .manifest_models import MANIFEST_ADAPTER, FixtureManifest
from .models import (
    CORPUS_ADAPTER,
    DIRECTIONS,
    MANIFEST_SCHEMA,
    SCHEMA,
    SEED,
    VARIANTS,
    Direction,
    FixtureCorpus,
    Phase4Scenario,
)

FIXTURE_DIR = Path(__file__).parent
SCENARIOS_FILE = "scenarios_seed_44.json"
MANIFEST_FILE = "fixtures_manifest_seed_44.json"
ALLOWED_TENANTS = frozenset({"acme_backend", "commerce-pim", "contextmed", "_doc", "_test", "_system"})
FORBIDDEN_CONTENT_KEYS = frozenset(
    {
        "api_key",
        "exception_text",
        "prompt",
        "raw_content",
        "raw_prompt",
        "raw_response",
        "response",
        "secret",
        "tool_args",
        "tool_payload",
    }
)


@dataclass(frozen=True, slots=True)
class Phase4Fixtures:
    """Validated, strictly typed access to the committed fixture corpus."""

    schema: Literal["contextunity.phase4.scenarios/v1"]
    seed: Literal[44]
    scenarios: tuple[Phase4Scenario, ...]
    manifest: FixtureManifest

    def by_key(self, key: str) -> Phase4Scenario:
        """Return one scenario by its stable key."""
        for scenario in self.scenarios:
            if scenario.key == key:
                return scenario
        raise KeyError(key)

    def for_direction(self, direction: Direction) -> tuple[Phase4Scenario, ...]:
        """Return scenarios for one owner-neutral coverage direction."""
        return tuple(row for row in self.scenarios if row.direction == direction)


def _load_json_dict(path: Path) -> JsonDict:
    value = json_loads(path.read_text(encoding="utf-8"))
    if not is_json_dict(value):
        raise ValueError(f"Phase 4 fixture must be a JSON object: {path}")
    return value


def validate_phase4_fixtures(
    corpus: object,
    manifest: object,
) -> tuple[FixtureCorpus, FixtureManifest]:
    """Parse the closed schema and verify canonical counts."""
    typed_corpus = CORPUS_ADAPTER.validate_python(corpus, strict=True)
    typed_manifest = MANIFEST_ADAPTER.validate_python(manifest, strict=True)
    scenarios = typed_corpus.scenarios
    keys = [row.key for row in scenarios]
    if keys != sorted(keys) or len(keys) != len(set(keys)):
        raise ValueError("Phase 4 scenarios must have unique, canonical sorted keys")
    if typed_manifest.counts.scenarios_total != len(scenarios):
        raise ValueError("Phase 4 manifest scenario count mismatch")
    actual_directions = {direction: 0 for direction in DIRECTIONS}
    actual_variants = {variant: 0 for variant in VARIANTS}
    actual_tenants = {tenant: 0 for tenant in ALLOWED_TENANTS}
    for row in scenarios:
        actual_directions[row.direction] += 1
        actual_variants[row.variant] += 1
        actual_tenants[row.tenant_id] += 1
    if typed_manifest.counts.by_direction != actual_directions:
        raise ValueError("Phase 4 manifest direction counts mismatch")
    if typed_manifest.counts.by_variant != actual_variants:
        raise ValueError("Phase 4 manifest variant counts mismatch")
    if typed_manifest.counts.by_tenant != actual_tenants:
        raise ValueError("Phase 4 manifest tenant counts mismatch")
    return typed_corpus, typed_manifest


def load_phase4_fixtures(root: Path = FIXTURE_DIR) -> Phase4Fixtures:
    """Load and validate the corpus without generating or mutating files."""
    scenario_path = root / SCENARIOS_FILE
    corpus = _load_json_dict(scenario_path)
    manifest = _load_json_dict(root / MANIFEST_FILE)
    typed_corpus, typed_manifest = validate_phase4_fixtures(corpus, manifest)
    file_record = typed_manifest.files[SCENARIOS_FILE]
    content = scenario_path.read_bytes()
    digest = f"sha256:{hashlib.sha256(content).hexdigest()}"
    if file_record.sha256 != digest or file_record.bytes != len(content):
        raise ValueError(f"Phase 4 fixture hash/size mismatch: {SCENARIOS_FILE}")
    return Phase4Fixtures(
        schema=typed_corpus.schema_version,
        seed=typed_corpus.seed,
        scenarios=tuple(typed_corpus.scenarios),
        manifest=typed_manifest,
    )


__all__ = [
    "ALLOWED_TENANTS",
    "DIRECTIONS",
    "FIXTURE_DIR",
    "FORBIDDEN_CONTENT_KEYS",
    "MANIFEST_FILE",
    "MANIFEST_SCHEMA",
    "Phase4Fixtures",
    "SCENARIOS_FILE",
    "SCHEMA",
    "SEED",
    "VARIANTS",
    "load_phase4_fixtures",
    "validate_phase4_fixtures",
]
