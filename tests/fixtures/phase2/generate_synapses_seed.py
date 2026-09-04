"""Deterministic BrainSynapse fixture generator (seed 42).

Produces a synthetic Synapse / conversation_record / cell / PassByRef-reference fixture
set for tests to load against instead of hand-rolling data. Every value is
derived from a single seeded ``random.Random`` instance walked in a fixed
tenant/record order plus deterministic ``uuid5``-derived ids — re-running
``build_phase2_fixture_set(seed=42)`` reproduces byte-identical output.

Run as a script to (re)write ``synapses_seed_42.json`` next to this file:

    python tests/fixtures/phase2/generate_synapses_seed.py
"""

from __future__ import annotations

import hashlib
import json
import random
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path

from contextunity.core.types import JsonArray, JsonDict

SEED = 42

# `_doc` is intentionally never a Synapse tenant — it is reserved for
# documentation BrainCells only, never production learning.
TENANTS = ("acme_backend", "commerce-pim", "contextmed", "_test")

NODE_ROLES = ("planner", "worker", "terminal", "router")
FAULT_CLASSES = ("agent_fault", "infra_fault", "upstream_fault", "policy_fault", "reference_fault")
STATUSES = (
    "active",
    "confirmed",
    "outdated",
    "archived",
    "contradicted",
    "superseded",
    "merged",
    "deleted",
)
ACTION_TYPES = ("plan", "tool_call", "llm_prompt", "route", "final_response")

BASE_TIMESTAMP = datetime(2026, 1, 1, tzinfo=UTC)

MIN_GRAPH_RUNS_PER_TENANT = 50
MIN_PER_FAULT_CLASS = 20

# `build_phase2_fixture_set()` defaults to 10k/500/100 per tenant so
# performance benchmarks can call it directly against a live Postgres
# instance. At that scale the JSON is ~35 MB, which is too heavy to commit as
# a static file every test suite run loads for ordinary correctness tests —
# so the *committed* fixture below uses a much smaller scale that still
# satisfies every structural minimum (>= 50 graph runs/tenant, >= 20
# rows/fault-class, all node roles, all reference cases).
COMMITTED_SYNAPSES_PER_TENANT = 300
COMMITTED_CONVERSATION_RECORDS_PER_TENANT = 50
COMMITTED_CELLS_PER_TENANT = 20

FIXTURE_PATH = Path(__file__).with_name("synapses_seed_42.json")


def _deterministic_uuid(namespace: str, index: int) -> str:
    return str(uuid.uuid5(uuid.NAMESPACE_URL, f"contextunity.phase2.{namespace}.{index}"))


def _content_hash(content: str) -> str:
    return f"sha256:{hashlib.sha256(content.encode('utf-8')).hexdigest()}"


def generate_synapses(tenant_id: str, count: int, rng: random.Random) -> list[JsonDict]:
    """Generate ``count`` deterministic Synapse rows for one tenant.

    Guarantees, per tenant: at least ``MIN_GRAPH_RUNS_PER_TENANT`` distinct
    ``graph_run_id`` groups spanning all four node roles with a known
    (success/failure) outcome, and at least ``MIN_PER_FAULT_CLASS`` rows for
    every fault class.
    """
    run_count = max(MIN_GRAPH_RUNS_PER_TENANT, count // 100)
    reserved = len(FAULT_CLASSES) * MIN_PER_FAULT_CLASS
    if count < reserved + run_count:
        raise ValueError(
            f"count={count} too small for tenant {tenant_id!r}: "
            f"needs >= {reserved + run_count} rows to satisfy fault-class and graph-run minimums"
        )

    run_ids = [_deterministic_uuid(f"{tenant_id}.run", i) for i in range(run_count)]
    run_outcomes = {run_id: rng.choice(("success", "failure")) for run_id in run_ids}

    rows: list[JsonDict] = []
    created_at = BASE_TIMESTAMP

    for i in range(count):
        run_id = run_ids[i % run_count]
        node_role = NODE_ROLES[i % len(NODE_ROLES)]
        action_type = ACTION_TYPES[i % len(ACTION_TYPES)]
        outcome = run_outcomes[run_id]

        # First `reserved` rows guarantee >= MIN_PER_FAULT_CLASS per class;
        # the remainder stay unfaulted (the common case in real traffic).
        fault_class = FAULT_CLASSES[i % len(FAULT_CLASSES)] if i < reserved else None

        if fault_class == "agent_fault":
            q_action = round(rng.uniform(0.1, 0.4), 4)
        else:
            q_action = round(rng.uniform(0.5, 0.9), 4)
        q_hypothesis = round(rng.uniform(0.4, 0.9), 4)
        q_relevance = round(rng.uniform(0.4, 0.9), 4)
        q_composite = round(q_action * 0.5 + q_hypothesis * 0.3 + q_relevance * 0.2, 4)

        created_at = created_at + timedelta(seconds=rng.randint(1, 30))
        status = STATUSES[i % len(STATUSES)] if i % 11 == 0 else "active"

        rows.append(
            {
                "id": _deterministic_uuid(f"{tenant_id}.synapse", i),
                "tenant_id": tenant_id,
                "agent_id": f"agent-{i % 7}",
                "graph_name": "phase2-fixture-graph",
                "graph_run_id": run_id,
                "node_id": f"{node_role}-node-{i % run_count}",
                "node_name": f"{node_role}_{action_type}",
                "node_role": node_role,
                "action_type": action_type,
                "action_data": {"index": i, "seed": SEED},
                "action_data_ref": None,
                "context_summary": f"fixture synapse {i} for {tenant_id}",
                "thought_trace_ref": None,
                "content_hash": None,
                "client_id": None,
                "fault_class": fault_class,
                "status": status,
                "q_action": q_action,
                "q_hypothesis": q_hypothesis,
                "q_relevance": q_relevance,
                "q_composite": q_composite,
                "scope_path": f"{tenant_id.replace('-', '_')}.fixture.{node_role}",
                "metadata": {
                    "phase": 2,
                    "source": "phase2_fixture_generator",
                    "seed": SEED,
                    "provenance": ["tests.fixtures.phase2.generate_synapses_seed"],
                    "fixture": True,
                    "run_outcome": outcome,
                },
                "created_at": created_at.isoformat(),
                "updated_at": created_at.isoformat(),
            }
        )

    return rows


def generate_conversation_records(tenant_id: str, count: int, rng: random.Random) -> list[JsonDict]:
    rows: list[JsonDict] = []
    created_at = BASE_TIMESTAMP
    for i in range(count):
        created_at = created_at + timedelta(minutes=rng.randint(1, 15))
        content = f"fixture conversation record {i} for {tenant_id}"
        rows.append(
            {
                "record_id": _deterministic_uuid(f"{tenant_id}.conversation_record", i),
                "tenant_id": tenant_id,
                "user_id": f"user-{i % 25}",
                "session_id": _deterministic_uuid(f"{tenant_id}.session", i % 50),
                "role": "user" if i % 2 == 0 else "assistant",
                "kind": "message",
                "content": content,
                "content_hash": _content_hash(content),
                "source_hash": _content_hash(f"phase2:{tenant_id}:{i}"),
                "graph_run_id": _deterministic_uuid(f"{tenant_id}.run", i % 50),
                "metadata_version": 1,
                "idempotency_key": f"phase2:{tenant_id}:{i}",
                "metadata": {
                    "phase": 2,
                    "source": "phase2_fixture_generator",
                    "seed": SEED,
                    "fixture": True,
                },
                "created_at": created_at.isoformat(),
            }
        )
    return rows


def generate_cells(tenant_id: str, count: int, rng: random.Random) -> list[JsonDict]:
    rows: list[JsonDict] = []
    for i in range(count):
        rows.append(
            {
                "id": _deterministic_uuid(f"{tenant_id}.cell", i),
                "tenant_id": tenant_id,
                "content": f"fixture cell {i} for {tenant_id}",
                "source_type": "knowledge",
                "metadata": {
                    "phase": 2,
                    "source": "phase2_fixture_generator",
                    "seed": SEED,
                    "fixture": True,
                    "index": i,
                },
            }
        )
        rng.random()  # advance the shared generator so cell generation participates in determinism
    return rows


def generate_reference_fixtures(rng: random.Random) -> list[JsonDict]:
    """PassByRef envelopes covering the five resolution outcomes.

    Shape matches ``contextunity.core.passbyref.PassByRefEnvelope`` plus a
    ``case`` discriminator consumed by fault-classification tests.
    """
    valid_content = "fixture blackboard content — valid reference"
    stale_content = "fixture blackboard content — expired reference"
    origin_tenant = "acme_backend"
    _ = rng.random()  # keep reference-fixture generation participating in the shared rng stream

    return [
        {
            "case": "valid",
            "memory_ref": _deterministic_uuid("reference.valid", 0),
            "ref_kind": "blackboard",
            "content_hash": _content_hash(valid_content),
            "expires_at": (BASE_TIMESTAMP + timedelta(hours=1)).isoformat(),
            "origin_tenant_id": origin_tenant,
        },
        {
            "case": "expired",
            "memory_ref": _deterministic_uuid("reference.expired", 0),
            "ref_kind": "blackboard",
            "content_hash": _content_hash(stale_content),
            "expires_at": (BASE_TIMESTAMP - timedelta(hours=1)).isoformat(),
            "origin_tenant_id": origin_tenant,
        },
        {
            "case": "missing",
            "memory_ref": _deterministic_uuid("reference.missing", 0),
            "ref_kind": "blackboard",
            "content_hash": _content_hash("fixture content that was never written"),
            "expires_at": None,
            "origin_tenant_id": origin_tenant,
        },
        {
            "case": "tenant_mismatched",
            "memory_ref": _deterministic_uuid("reference.tenant_mismatched", 0),
            "ref_kind": "blackboard",
            "content_hash": _content_hash(valid_content),
            "expires_at": None,
            "origin_tenant_id": "commerce-pim",  # resolver will be called with acme_backend
        },
        {
            "case": "hash_mismatched",
            "memory_ref": _deterministic_uuid("reference.hash_mismatched", 0),
            "ref_kind": "blackboard",
            "content_hash": _content_hash("this hash deliberately does not match the stored content"),
            "expires_at": None,
            "origin_tenant_id": origin_tenant,
        },
    ]


def build_phase2_fixture_set(
    *,
    seed: int = SEED,
    synapses_per_tenant: int = 10_000,
    conversation_records_per_tenant: int = 500,
    cells_per_tenant: int = 100,
) -> JsonDict:
    """Assemble the full deterministic Phase 2 fixture set.

    A single ``random.Random(seed)`` is threaded through every tenant/record
    generator in a fixed order, so the whole set — not just each tenant in
    isolation — reproduces byte-identical JSON for a given seed and set of
    counts.
    """
    rng = random.Random(seed)

    synapses: list[JsonDict] = []
    conversation_records: list[JsonDict] = []
    cells: list[JsonDict] = []

    for tenant_id in TENANTS:
        synapses.extend(generate_synapses(tenant_id, synapses_per_tenant, rng))
        conversation_records.extend(generate_conversation_records(tenant_id, conversation_records_per_tenant, rng))
        cells.extend(generate_cells(tenant_id, cells_per_tenant, rng))

    return {
        "seed": seed,
        "generated_by": "tests.fixtures.phase2.generate_synapses_seed",
        "tenants": JsonArray(TENANTS),
        "counts": {
            "synapses_per_tenant": synapses_per_tenant,
            "conversation_records_per_tenant": conversation_records_per_tenant,
            "cells_per_tenant": cells_per_tenant,
        },
        "synapses": JsonArray(synapses),
        "conversation_records": JsonArray(conversation_records),
        "cells": JsonArray(cells),
        "reference_fixtures": JsonArray(generate_reference_fixtures(rng)),
    }


def write_fixture_file(path: Path = FIXTURE_PATH) -> Path:
    """Write the committed sample fixture (small scale, see module docstring)."""
    data = build_phase2_fixture_set(
        synapses_per_tenant=COMMITTED_SYNAPSES_PER_TENANT,
        conversation_records_per_tenant=COMMITTED_CONVERSATION_RECORDS_PER_TENANT,
        cells_per_tenant=COMMITTED_CELLS_PER_TENANT,
    )
    path.write_text(json.dumps(data, separators=(",", ":")) + "\n")
    return path


if __name__ == "__main__":
    out = write_fixture_file()
    print(f"Wrote {out}")
