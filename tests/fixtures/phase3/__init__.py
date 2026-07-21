"""Phase 3 M00 shared fixtures (seed 43).

Provides loader for deterministic data used by M01-M08 and M10.

Example:
    from contextunity.tests.fixtures.phase3 import load_phase3_fixtures
    fixtures = load_phase3_fixtures()
    convs = fixtures["conversations"]["acme_backend"]
"""

from __future__ import annotations

from pathlib import Path

from contextunity.core.parsing import json_loads
from contextunity.core.types import JsonDict, JsonValue, is_json_value

FIXTURE_DIR = Path(__file__).parent
GENERATED_DIR = FIXTURE_DIR / "generated"


def _profile_dir(profile: str) -> Path:
    if profile == "golden":
        return FIXTURE_DIR
    return GENERATED_DIR / profile


def _load_json_value(path: Path) -> JsonValue:
    value = json_loads(path.read_text())
    if not is_json_value(value):
        raise ValueError(f"Phase 3 fixture is not JSON-compatible: {path}")
    return value


def ensure_phase3_fixtures(profile: str = "golden") -> Path:
    """Ensure the requested Phase 3 fixture profile exists; generate if incomplete."""
    from .generate_phase3_fixtures import ensure_phase3_fixture_profile

    return ensure_phase3_fixture_profile(profile)


def load_phase3_fixtures(profile: str = "golden", *, ensure: bool = False) -> JsonDict:
    """Load Phase 3 fixtures for a profile.

    ``golden`` is the small committed set. ``parity`` and ``scale`` are generated
    under ``tests/fixtures/phase3/generated/`` and should be created with
    ``ensure=True`` or the generator CLI before use.
    """
    root = ensure_phase3_fixtures(profile) if ensure else _profile_dir(profile)
    convs = _load_json_value(root / "conversations_seed_43.json")
    braincells = _load_json_value(root / "braincells_seed_43.json")
    emb = _load_json_value(root / "embedding_enrichment_seed_43.json")
    fed = _load_json_value(root / "federated_bindings_seed_43.json")
    conversation_records = _load_json_value(root / "conversation_records_seed_43.json")
    tenants = _load_json_value(root / "tenants_seed_43.json")
    faults = _load_json_value(root / "faults_seed_43.json")
    models = (root / "models.yml").read_text()

    docs_dir = root / "documentation_sources"
    docs: dict[str, JsonValue] = {}
    if docs_dir.exists():
        for p in docs_dir.iterdir():
            if p.is_file():
                docs[p.name] = p.read_text()

    return {
        "conversations": convs,
        "braincells": braincells,
        "embedding_enrichment": emb,
        "federated_bindings": fed,
        "conversation_records": conversation_records,
        "tenants": tenants,
        "faults": faults,
        "models_yml": models,
        "documentation_sources": docs,
        "manifest": _load_json_value(root / "fixtures_manifest_seed_43.json")
        if (root / "fixtures_manifest_seed_43.json").exists()
        else {},
        # BrainSynapse: Phase 3 M00 reuses Phase 2 committed seed (required).
        "synapses": _load_phase2_synapses(),
    }


def _load_phase2_synapses() -> JsonValue:
    """Load Phase 2 synapses seed — required for Phase 3 M00 completeness."""
    path = FIXTURE_DIR.parent / "phase2" / "synapses_seed_42.json"
    if not path.exists():
        raise FileNotFoundError(
            f"Phase 3 M00 requires Phase 2 synapses fixture at {path}. "
            "Regenerate with: uv run python tests/fixtures/phase2/generate_synapses_seed.py"
        )
    return _load_json_value(path)
