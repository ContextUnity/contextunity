"""Deterministic Phase 3 fixture generator (seed 43).

Produces a synthetic fixture set for Phase 3 M00:
- conversations (for auto-extract)
- documentation_sources (proto, config, [DOC:type] comments)
- braincells (10k scale, reduced for committed small set)
- embedding_enrichment (states + DLQ-0 for failed)
- federated_bindings
- models.yml (minimal test catalog for M05 CheapestViable)
- conversation_records, tenants, faults

Every value derived from seeded random + uuid5 for reproducibility.
Run as script to regenerate/check the committed golden set or generated
scale/parity sets:

    uv run python tests/fixtures/phase3/generate_phase3_fixtures.py --profile=golden --check
    uv run python tests/fixtures/phase3/generate_phase3_fixtures.py --profile=golden --ensure
    uv run python tests/fixtures/phase3/generate_phase3_fixtures.py --profile=scale --ensure

See planner/roadmap/phase-03/tasks/phase-3-fixtures-seed.md and phase-03.md §9.
"""

from __future__ import annotations

import hashlib
import json
import random
import sys
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path

from contextunity.core.braincell_identity import (
    BrainCellIdentityInput,
    canonical_braincell_content_hash,
)
from contextunity.core.narrowing import json_dict_list_as_json
from contextunity.core.parsing import json_loads
from contextunity.core.types import JsonArray, JsonDict, JsonValue, is_json_dict

SEED = 43

TENANTS = ("acme_backend", "commerce-pim", "contextmed", "_test")

BASE_TIMESTAMP = datetime(2026, 1, 1, tzinfo=UTC)

COMMITTED_CONVS_PER_TENANT = 20
COMMITTED_CELLS_PER_TENANT = 50
PARITY_CONVS_PER_TENANT = 50
PARITY_CELLS_PER_TENANT = 250
SCALE_CONVS_TOTAL = 500
SCALE_CELLS_TOTAL = 10_000

FIXTURE_DIR = Path(__file__).parent
GENERATED_DIR = FIXTURE_DIR / "generated"
PROFILE_SIZES: dict[str, tuple[int, int, bool]] = {
    "golden": (COMMITTED_CONVS_PER_TENANT, COMMITTED_CELLS_PER_TENANT, True),
    "parity": (PARITY_CONVS_PER_TENANT, PARITY_CELLS_PER_TENANT, False),
    "scale": (SCALE_CONVS_TOTAL // len(TENANTS), SCALE_CELLS_TOTAL // len(TENANTS), False),
}
DATA_FILE_NAMES = (
    "conversations_seed_43.json",
    "braincells_seed_43.json",
    "embedding_enrichment_seed_43.json",
    "federated_bindings_seed_43.json",
    "conversation_records_seed_43.json",
    "tenants_seed_43.json",
    "faults_seed_43.json",
    "models.yml",
    "fixtures_manifest_seed_43.json",
)


def _deterministic_uuid(namespace: str, index: int) -> str:
    return str(uuid.uuid5(uuid.NAMESPACE_URL, f"contextunity.phase3.{namespace}.{index}"))


def _content_hash(content: str) -> str:
    return f"sha256:{hashlib.sha256(content.encode('utf-8')).hexdigest()}"


def _braincell_content_hash(
    *,
    tenant_id: str,
    cell_kind: str,
    source_type: str,
    content: str,
) -> str:
    return canonical_braincell_content_hash(
        identity=BrainCellIdentityInput(source_type=source_type),
        tenant_id=tenant_id,
        user_id=None,
        cell_kind=cell_kind,
        content=content,
    )


def generate_conversations(tenant_id: str, count: int, rng: random.Random) -> list[JsonDict]:
    sessions: list[JsonDict] = []
    for i in range(count):
        sid = _deterministic_uuid(f"{tenant_id}.conv", i)
        messages: JsonArray = [
            {"role": "user", "content": f"I prefer {tenant_id} fact {i % 5} for feature {i}."},
            {"role": "assistant", "content": f"Response with fact {i % 5}."},
        ]
        if i % 3 == 0:
            messages.append({"role": "user", "content": "Also my email is test@example.com"})
        session: JsonDict = {
            "id": sid,
            "tenant_id": tenant_id,
            "messages": messages,
            "graph_run_id": _deterministic_uuid(f"{tenant_id}.run", i),
            "timestamp": BASE_TIMESTAMP.isoformat(),
            "metadata": {"phase": 3, "seed": SEED, "index": i},
        }
        sessions.append(session)
    return sessions


def generate_documentation_sources() -> JsonDict:
    return {
        "demo.proto": 'syntax = "proto3";\n\nservice DemoService {\n  rpc Ping(PingRequest) returns (PingResponse);\n}\n\nmessage PingRequest {\n  string id = 1;\n}\n\nmessage PingResponse {\n  bool success = 1;\n}',
        "sample_config.yml": "feature:\n  enabled: true\n  phase: 3\n",
        "code_with_docs.py": '# [DOC:api] Sample documented API\n\ndef demo() -> str:\n    return "ok"\n',
    }


def generate_braincells(tenant_id: str, count: int, rng: random.Random) -> list[JsonDict]:
    cells: list[JsonDict] = []
    cell_kinds = ["fact", "preference", "entity", "summary"]
    source_types = ["auto_extract", "manual", "documentation"]
    for i in range(count):
        cid = _deterministic_uuid(f"{tenant_id}.cell", i)
        content = f"Deterministic {cell_kinds[i % len(cell_kinds)]} {i} for {tenant_id}"
        cell_kind = cell_kinds[i % len(cell_kinds)]
        source_type = source_types[i % len(source_types)]
        cell: JsonDict = {
            "id": cid,
            "tenant_id": tenant_id,
            "cell_kind": cell_kind,
            "content": content,
            "metadata": {"phase": 3, "seed": SEED, "index": i},
            "source_type": source_type,
            "content_hash": _braincell_content_hash(
                tenant_id=tenant_id,
                cell_kind=cell_kind,
                source_type=source_type,
                content=content,
            ),
            "scope_path": f"{tenant_id}.phase3",
            "confidence": 0.5 + (i % 5) * 0.1,
            "visibility": "tenant",
        }
        cells.append(cell)
    return cells


def generate_embedding_enrichment(
    count: int = 20, cells_per_tenant: int = COMMITTED_CELLS_PER_TENANT
) -> list[JsonDict]:
    states = ["pending", "ready", "failed", "skipped"]
    items: list[JsonDict] = []
    for i in range(count):
        status = states[i % len(states)]
        tenant_id = TENANTS[i % len(TENANTS)]
        item: JsonDict = {
            "id": _deterministic_uuid("emb", i),
            "cell_id": _deterministic_uuid(f"{tenant_id}.cell", i % cells_per_tenant),
            "tenant_id": tenant_id,
            "embedding_status": status,
            "content_hash": _content_hash(f"embedding:{tenant_id}:{i}"),
            "profile": "default",
            "attempt": 0 if status == "pending" else 1,
            "lease_id": None,
            "idempotency_key": f"{tenant_id}:{_deterministic_uuid(f'{tenant_id}.cell', i % cells_per_tenant)}:default",
            "terminal_event_id": f"{_deterministic_uuid('emb', i)}:failed" if status == "failed" else None,
            "metadata": {
                "phase": 3,
                "seed": SEED,
                "embedding_model": "mock-embed-small",
                "payload_ref": _content_hash(f"embedding:{tenant_id}:{i}"),
            },
        }
        if status == "failed":
            item["dlq_event"] = "embedding_generation_failed"
            item["error_code"] = "embedding.rate_limited"
            item["retryable"] = True
        items.append(item)
    return items


def generate_federated_bindings() -> list[JsonDict]:
    successful_binding: JsonDict = {
        "conversation_id": _deterministic_uuid("commerce-pim.conv", 1),
        "conversation_record_id": _deterministic_uuid("commerce-pim.conversation_record", 1),
        "graph_id": "commerce_enrichment",
        "graph_run_id": _deterministic_uuid("commerce-pim.run", 1),
        "node_id": "export_products",
        "binding": "federated:search",
        "graph_scoped": True,
        "success": True,
        "tool_result": {"status": "ok", "duration_ms": 42},
        "metadata": {"phase": 3, "tenant_id": "commerce-pim"},
    }
    failed_binding: JsonDict = {
        "conversation_id": _deterministic_uuid("contextmed.conv", 2),
        "conversation_record_id": _deterministic_uuid("contextmed.conversation_record", 2),
        "graph_id": "clinical_retrieval",
        "graph_run_id": _deterministic_uuid("contextmed.run", 2),
        "node_id": "medical_sql",
        "binding": "federated:tool",
        "graph_scoped": True,
        "success": False,
        "fault": "federated_fault",
        "tool_result": {
            "status": "error",
            "error_code": "federated.timeout",
            "retryable": True,
            "duration_ms": 5000,
        },
        "metadata": {"phase": 3, "tenant_id": "contextmed"},
    }
    return [successful_binding, failed_binding]


def generate_conversation_records(tenant_id: str, count: int = 12) -> list[JsonDict]:
    conversation_records: list[JsonDict] = []
    for i in range(count):
        old = i >= count // 2
        content = f"{'Old' if old else 'Recent'} conversation record {i} for {tenant_id}"
        idempotency_key = f"phase3:{tenant_id}:{i}"
        conversation_record: JsonDict = {
            "record_id": _deterministic_uuid(f"{tenant_id}.conversation_record", i),
            "tenant_id": tenant_id,
            "user_id": f"user-{i % 3}",
            "session_id": _deterministic_uuid(f"{tenant_id}.session", i % 4),
            "role": "user" if i % 2 == 0 else "assistant",
            "kind": "message",
            "graph_run_id": _deterministic_uuid(f"{tenant_id}.run", i),
            "age_bucket": "old" if old else "recent",
            "source_hash": _content_hash(f"conversation_record:{tenant_id}:{i}"),
            "content": content,
            "content_hash": _content_hash(content),
            "metadata_version": 1,
            "idempotency_key": idempotency_key,
            "metadata": {"phase": 3, "seed": SEED, "index": i},
            "created_at": (BASE_TIMESTAMP - timedelta(days=60 if old else 1)).isoformat(),
        }
        conversation_records.append(conversation_record)
    return conversation_records


def generate_tenants() -> list[JsonDict]:
    tenants: list[JsonDict] = []
    for tenant_id in TENANTS:
        tenant: JsonDict = {
            "tenant_id": tenant_id,
            "kind": "system" if tenant_id.startswith("_") else "project",
            "docs_authority": tenant_id == "_test",
            "metadata": {"phase": 3, "seed": SEED},
        }
        tenants.append(tenant)
    tenants.append(
        {
            "tenant_id": "_doc",
            "kind": "documentation",
            "docs_authority": True,
            "metadata": {"phase": 3, "seed": SEED},
        }
    )
    return tenants


def generate_faults() -> list[JsonDict]:
    return [
        {
            "fault": "pii",
            "tenant_id": "acme_backend",
            "source_ref": _deterministic_uuid("acme_backend.conv", 0),
            "expected_event": "policy_rejection",
        },
        {
            "fault": "invalid_doc_metadata",
            "tenant_id": "_doc",
            "source_ref": "documentation_sources/code_with_docs.py",
            "expected_event": "docs_ingest_failed",
        },
        {
            "fault": "model_budget_exceeded",
            "tenant_id": "commerce-pim",
            "source_ref": "models.yml#mock/premium",
            "expected_event": "model_selection_failed",
        },
        {
            "fault": "brain_unavailable",
            "tenant_id": "contextmed",
            "source_ref": _deterministic_uuid("contextmed.run", 3),
            "expected_event": "auto_extract_failed",
        },
        {
            "fault": "embedding_failed",
            "tenant_id": "contextmed",
            "source_ref": _deterministic_uuid("emb", 2),
            "expected_event": "embedding_generation_failed",
        },
        {
            "fault": "federated_fault",
            "tenant_id": "contextmed",
            "source_ref": "federated:tool",
            "expected_event": "model_selection_failed",
        },
        {
            "fault": "reference_mismatch",
            "tenant_id": "acme_backend",
            "source_ref": "missing-source-ref",
            "expected_event": "braincell_write_failed",
        },
        {
            "fault": "tenant_mismatch",
            "tenant_id": "commerce-pim",
            "source_ref": _deterministic_uuid("contextmed.conv", 1),
            "expected_event": "policy_rejection",
        },
    ]


def generate_models_yml() -> str:
    return """version: 1
models:
  - id: mock/cheap-fast
    provider: mock
    input_cost_per_1k: 0.0001
    output_cost_per_1k: 0.0002
    latency_class: low
    context_limit: 8000
    quality_floor: 0.6
    allowed_tenants: ["*"]
    allowed_features: ["*"]
    capabilities: ["extract", "summarize"]
    policy_class: standard
  - id: mock/balanced
    provider: mock
    input_cost_per_1k: 0.001
    output_cost_per_1k: 0.002
    latency_class: medium
    context_limit: 32000
    quality_floor: 0.75
    allowed_tenants: ["*"]
    allowed_features: ["*"]
    capabilities: ["extract", "summarize", "reason"]
    policy_class: standard
  - id: mock/premium
    provider: mock
    input_cost_per_1k: 0.01
    output_cost_per_1k: 0.03
    latency_class: high
    context_limit: 128000
    quality_floor: 0.9
    allowed_tenants: ["*"]
    allowed_features: ["*"]
    capabilities: ["extract", "summarize", "reason", "long_context"]
    policy_class: restricted
"""


def build_phase3_fixture_set(
    seed: int = SEED,
    small: bool = True,
    *,
    conversations_per_tenant: int | None = None,
    cells_per_tenant: int | None = None,
    profile: str | None = None,
) -> JsonDict:
    rng = random.Random(seed)
    conv_count = conversations_per_tenant or (
        COMMITTED_CONVS_PER_TENANT if small else SCALE_CONVS_TOTAL // len(TENANTS)
    )
    cell_count = cells_per_tenant or (COMMITTED_CELLS_PER_TENANT if small else SCALE_CELLS_TOTAL // len(TENANTS))

    conversations: JsonDict = {}
    braincells: JsonDict = {}
    conversation_records: JsonDict = {}
    data: JsonDict = {
        "seed": seed,
        "profile": profile or ("golden" if small else "scale"),
        "generated_by": "tests.fixtures.phase3.generate_phase3_fixtures",
        "conversations": conversations,
        "documentation_sources": generate_documentation_sources(),
        "braincells": braincells,
        "embedding_enrichment": json_dict_list_as_json(generate_embedding_enrichment(cells_per_tenant=cell_count)),
        "federated_bindings": json_dict_list_as_json(generate_federated_bindings()),
        "models_yml": generate_models_yml(),
        "conversation_records": conversation_records,
        "tenants": json_dict_list_as_json(generate_tenants()),
        "faults": json_dict_list_as_json(generate_faults()),
    }

    for tenant in TENANTS:
        conversations[tenant] = json_dict_list_as_json(generate_conversations(tenant, conv_count, rng))
        braincells[tenant] = json_dict_list_as_json(generate_braincells(tenant, cell_count, rng))
        conversation_records[tenant] = json_dict_list_as_json(generate_conversation_records(tenant))

    return data


def _profile_output_dir(profile: str) -> Path:
    if profile == "golden":
        return FIXTURE_DIR
    return GENERATED_DIR / profile


def _json_text(value: JsonValue, *, committed: bool) -> str:
    if committed:
        return json.dumps(value, indent=2, sort_keys=True) + "\n"
    return json.dumps(value, separators=(",", ":"), sort_keys=True) + "\n"


def _sha256_file(path: Path) -> str:
    return "sha256:" + hashlib.sha256(path.read_bytes()).hexdigest()


def _sha256_text(value: str) -> str:
    return "sha256:" + hashlib.sha256(value.encode()).hexdigest()


def _counts(data: JsonDict) -> JsonDict:
    conversations = data["conversations"]
    braincells = data["braincells"]
    conversation_records = data["conversation_records"]
    tenants = data["tenants"]
    if (
        not isinstance(conversations, dict)
        or not isinstance(braincells, dict)
        or not isinstance(conversation_records, dict)
    ):
        raise ValueError("Phase 3 generated fixture shape is invalid")
    return {
        "tenants": len(tenants) if isinstance(tenants, list) else 0,
        "conversations_total": sum(len(v) for v in conversations.values() if isinstance(v, list)),
        "braincells_total": sum(len(v) for v in braincells.values() if isinstance(v, list)),
        "conversation_records_total": sum(len(v) for v in conversation_records.values() if isinstance(v, list)),
        "embedding_enrichment_total": len(data["embedding_enrichment"])
        if isinstance(data["embedding_enrichment"], list)
        else 0,
        "federated_bindings_total": len(data["federated_bindings"])
        if isinstance(data["federated_bindings"], list)
        else 0,
        "faults_total": len(data["faults"]) if isinstance(data["faults"], list) else 0,
    }


def build_fixture_manifest(profile: str, output_dir: Path, data: JsonDict) -> JsonDict:
    files: dict[str, JsonValue] = {}
    for name in DATA_FILE_NAMES:
        if name == "fixtures_manifest_seed_43.json":
            continue
        path = output_dir / name
        if path.exists():
            files[name] = {"bytes": path.stat().st_size, "sha256": _sha256_file(path)}
    return {
        "schema": "contextunity.phase3.fixtures/v1",
        "profile": profile,
        "seed": SEED,
        "generated_by": "tests.fixtures.phase3.generate_phase3_fixtures",
        "counts": _counts(data),
        "files": files,
    }


def _expected_profile_data(profile: str) -> tuple[JsonDict, bool]:
    if profile not in PROFILE_SIZES:
        raise ValueError(f"unknown Phase 3 fixture profile: {profile}")
    conv_count, cell_count, committed = PROFILE_SIZES[profile]
    return (
        build_phase3_fixture_set(
            seed=SEED,
            conversations_per_tenant=conv_count,
            cells_per_tenant=cell_count,
            profile=profile,
            small=committed,
        ),
        committed,
    )


def _expected_file_texts(data: JsonDict, *, committed: bool) -> dict[str, str]:
    return {
        "conversations_seed_43.json": _json_text(data["conversations"], committed=committed),
        "models.yml": str(data["models_yml"]),
        "braincells_seed_43.json": _json_text(data["braincells"], committed=committed),
        "embedding_enrichment_seed_43.json": _json_text(data["embedding_enrichment"], committed=committed),
        "federated_bindings_seed_43.json": _json_text(data["federated_bindings"], committed=committed),
        "conversation_records_seed_43.json": _json_text(data["conversation_records"], committed=committed),
        "tenants_seed_43.json": _json_text(data["tenants"], committed=committed),
        "faults_seed_43.json": _json_text(data["faults"], committed=committed),
    }


def _load_manifest(path: Path) -> JsonDict:
    value = json_loads(path.read_text())
    if not is_json_dict(value):
        raise ValueError(f"Phase 3 fixture manifest is not a JSON object: {path}")
    return value


def write_phase3_fixture_profile(profile: str) -> Path:
    output_dir = _profile_output_dir(profile)
    output_dir.mkdir(parents=True, exist_ok=True)
    out, committed = _expected_profile_data(profile)
    (output_dir / "conversations_seed_43.json").write_text(_json_text(out["conversations"], committed=committed))
    (output_dir / "models.yml").write_text(str(out["models_yml"]))
    (output_dir / "braincells_seed_43.json").write_text(_json_text(out["braincells"], committed=committed))
    (output_dir / "embedding_enrichment_seed_43.json").write_text(
        _json_text(out["embedding_enrichment"], committed=committed)
    )
    (output_dir / "federated_bindings_seed_43.json").write_text(
        _json_text(out["federated_bindings"], committed=committed)
    )
    (output_dir / "conversation_records_seed_43.json").write_text(
        _json_text(out["conversation_records"], committed=committed)
    )
    (output_dir / "tenants_seed_43.json").write_text(_json_text(out["tenants"], committed=committed))
    (output_dir / "faults_seed_43.json").write_text(_json_text(out["faults"], committed=committed))

    # Ensure docs sources dir
    docs_dir = output_dir / "documentation_sources"
    docs_dir.mkdir(exist_ok=True)
    for existing in docs_dir.iterdir():
        if existing.is_file():
            existing.unlink()
    docs = out["documentation_sources"]
    if not isinstance(docs, dict):
        raise ValueError("documentation_sources must be a mapping")
    for name, content in docs.items():
        if not isinstance(content, str):
            raise ValueError(f"documentation_sources/{name} must be text")
        (docs_dir / name).write_text(content)
    manifest = build_fixture_manifest(profile, output_dir, out)
    (output_dir / "fixtures_manifest_seed_43.json").write_text(_json_text(manifest, committed=True))
    return output_dir


def check_phase3_fixture_profile(profile: str) -> list[str]:
    output_dir = _profile_output_dir(profile)
    problems = [name for name in DATA_FILE_NAMES if not (output_dir / name).exists()]
    docs_dir = output_dir / "documentation_sources"
    if not docs_dir.exists() or not any(docs_dir.iterdir()):
        problems.append("documentation_sources/*")
    # M00 completeness: BrainSynapse seed is Phase 2 shared dependency (not regenerated as 43).
    phase2_synapses = FIXTURE_DIR.parent / "phase2" / "synapses_seed_42.json"
    if not phase2_synapses.exists():
        problems.append("phase2/synapses_seed_42.json")
    if problems:
        return problems

    expected, committed = _expected_profile_data(profile)
    expected_texts = _expected_file_texts(expected, committed=committed)
    try:
        manifest = _load_manifest(output_dir / "fixtures_manifest_seed_43.json")
    except ValueError as exc:
        return [str(exc)]

    expected_counts = _counts(expected)
    if manifest.get("schema") != "contextunity.phase3.fixtures/v1":
        problems.append("fixtures_manifest_seed_43.json:schema")
    if manifest.get("profile") != profile:
        problems.append("fixtures_manifest_seed_43.json:profile")
    if manifest.get("seed") != SEED:
        problems.append("fixtures_manifest_seed_43.json:seed")
    if manifest.get("counts") != expected_counts:
        problems.append("fixtures_manifest_seed_43.json:counts")

    files = manifest.get("files")
    if not isinstance(files, dict):
        problems.append("fixtures_manifest_seed_43.json:files")
    else:
        for name, text in expected_texts.items():
            path = output_dir / name
            if path.read_text() != text:
                problems.append(f"{name}:content")
            entry = files.get(name)
            expected_entry: JsonDict = {"bytes": len(text.encode()), "sha256": _sha256_text(text)}
            if entry != expected_entry:
                problems.append(f"fixtures_manifest_seed_43.json:files.{name}")

    docs = expected["documentation_sources"]
    if not isinstance(docs, dict):
        problems.append("documentation_sources:expected-shape")
    else:
        expected_doc_names = set(docs)
        actual_doc_names = {path.name for path in docs_dir.iterdir() if path.is_file()}
        if actual_doc_names != expected_doc_names:
            problems.append("documentation_sources:names")
        for name, content in docs.items():
            path = docs_dir / name
            if not isinstance(content, str) or not path.exists() or path.read_text() != content:
                problems.append(f"documentation_sources/{name}:content")

    return problems


def ensure_phase3_fixture_profile(profile: str) -> Path:
    missing = check_phase3_fixture_profile(profile)
    if missing:
        return write_phase3_fixture_profile(profile)
    return _profile_output_dir(profile)


def _main(argv: list[str]) -> int:
    profile = "golden"
    mode = "ensure"
    for arg in argv:
        if arg.startswith("--profile="):
            profile = arg.split("=", 1)[1]
        elif arg == "--profile":
            raise SystemExit("--profile requires --profile=<golden|parity|scale>")
        elif arg in {"--check", "--ensure", "--write"}:
            mode = arg.removeprefix("--")
        else:
            raise SystemExit(f"unknown argument: {arg}")
    if mode == "check":
        missing = check_phase3_fixture_profile(profile)
        if missing:
            print(f"Phase 3 {profile} fixtures incomplete: {', '.join(missing)}")
            return 1
        print(f"Phase 3 {profile} fixtures present.")
        return 0
    if mode == "ensure":
        output_dir = ensure_phase3_fixture_profile(profile)
    else:
        output_dir = write_phase3_fixture_profile(profile)
    print(f"Phase 3 {profile} fixtures ready at {output_dir}")
    return 0


if __name__ == "__main__":
    raise SystemExit(_main(sys.argv[1:]))
