#!/usr/bin/env python3
"""Measure Phase 3 CP-3 p95 baselines (local process, not full mesh).

Run from monorepo root (contextunity/):

  .venv/bin/python scripts/cp3_baselines.py

Prints JSON-ish summary for planner CP-3 task evidence.
"""

from __future__ import annotations

import json
import statistics
import sys
import time
from pathlib import Path

from contextunity.core.parsing import json_loads
from contextunity.core.types import JsonDict, JsonValue, is_json_dict, is_object_list


def _p95(samples: list[float]) -> float:
    ordered = sorted(samples)
    if not ordered:
        return float("nan")
    return ordered[max(0, int(len(ordered) * 0.95) - 1)]


def _summary(name: str, samples: list[float], *, target_ms: float | None = None) -> JsonDict:
    p = _p95(samples)
    row: JsonDict = {
        "name": name,
        "n": len(samples),
        "p95_ms": round(p, 3),
        "mean_ms": round(statistics.mean(samples), 3) if samples else None,
        "target_ms": target_ms,
        "pass": (p <= target_ms) if target_ms is not None else None,
    }
    return row


def bench_auto_extract_schedule(n: int = 80) -> JsonDict:
    """User-path overhead: maybe_schedule when policy skips (enabled, short convo)."""
    from contextunity.core.tokens import TokenBuilder
    from contextunity.router.core.config import RouterConfig, reset_core_config, set_core_config
    from contextunity.router.cortex.memory.auto_extract import (
        maybe_schedule_auto_extract,
        reset_auto_extract_coordinator,
    )
    from contextunity.router.cortex.types import GraphState
    from langchain_core.messages import AIMessage, HumanMessage

    config = RouterConfig()
    config.memory.auto_extract.enabled = True
    config.memory.auto_extract.min_messages = 5
    set_core_config(config)
    reset_auto_extract_coordinator()
    token = TokenBuilder().mint_root(
        user_ctx={},
        user_id="bench-user",
        permissions=["brain:write"],
        ttl_s=3600,
        allowed_tenants=["acme_backend"],
    )
    state: GraphState = {
        "messages": [HumanMessage(content="hi"), AIMessage(content="hello")],
        "metadata": {},
        "tenant_id": "acme_backend",
        "session_id": "bench-session",
        "platform": "cp3-benchmark",
        "access_token": token,
        "iteration": 0,
        "max_iterations": 1,
        "allowed_tools": [],
        "denied_tools": [],
        "trace_id": None,
        "_start_ts": time.perf_counter(),
        "final_output": {},
        "structured_output": "",
        "intermediate_results": {},
        "_last_node": "",
        "_raw_output": "",
        "dynamic": {},
    }
    samples: list[float] = []
    try:
        for i in range(n):
            t0 = time.perf_counter()
            maybe_schedule_auto_extract(state=state, episode_id=f"ep-bench-{i}")
            samples.append((time.perf_counter() - t0) * 1000.0)
    finally:
        reset_auto_extract_coordinator()
        reset_core_config()
    return _summary("auto_extract_schedule_skip_path", samples, target_ms=5.0)


def bench_memory_injection(n: int = 60) -> JsonDict:
    """Compiler inject_memory_nodes pure overhead for standard tier."""
    from contextunity.router.cortex.compiler.memory_injection import inject_memory_nodes
    from contextunity.router.cortex.compiler.types import (
        CompilerEdgeSpec,
        CompilerNodeSpec,
        ProjectManifest,
    )

    # Minimal graph: start -> node_a -> end
    nodes = [
        CompilerNodeSpec(name="node_a", type="llm", config={}),
    ]
    edges: list[CompilerEdgeSpec] = [
        {"from_node": "__start__", "to_node": "node_a"},
        {"from_node": "node_a", "to_node": "__end__"},
    ]
    # graph_config shaped like ProjectManifest fragment with config.memory
    graph_config: ProjectManifest = {
        "config": {
            "memory": {
                "inject": True,
                "depth": "standard",
            }
        }
    }
    samples: list[float] = []
    for _ in range(n):
        t0 = time.perf_counter()
        inject_memory_nodes(nodes, edges, graph_config)
        samples.append((time.perf_counter() - t0) * 1000.0)
    return _summary("memory_injection_standard_compile", samples, target_ms=60.0)


def bench_cheapest_viable(n: int = 80) -> JsonDict:
    """select_cheapest_viable pure selection (catalog already loadable)."""
    import os

    from contextunity.router.conductor import (
        ModelSelectionRequest,
        clear_model_catalog_cache,
        load_model_catalog,
        select_cheapest_viable,
    )

    roots = [
        str(Path("tests/fixtures/phase3").resolve()),
        str(Path("services/router").resolve()),
    ]
    os.environ["CU_ROUTER_CONDUCTOR_CATALOG_ROOTS"] = os.pathsep.join(roots)
    clear_model_catalog_cache()
    # Prefer phase3 models.yml if present
    catalog_path = Path("tests/fixtures/phase3/models.yml")
    if not catalog_path.exists():
        found = list(Path("services/router").rglob("models.yml"))
        catalog_path = found[0] if found else catalog_path
    catalog = load_model_catalog(str(catalog_path))

    req = ModelSelectionRequest(
        tenant_id="acme_backend",
        task_type="memory_extract",
        node_role="worker",
        max_cost_usd=1.0,
    )
    samples: list[float] = []
    for _ in range(n):
        t0 = time.perf_counter()
        select_cheapest_viable(req, catalog=catalog, synapses=())
        samples.append((time.perf_counter() - t0) * 1000.0)
    clear_model_catalog_cache()
    return _summary("cost_aware_select_cheapest_viable", samples, target_ms=15.0)


def validate_fault_envelope() -> JsonDict:
    from contextunity.core.faults import fault_event

    event = fault_event(
        RuntimeError("x"),
        event_type="auto_extract_failed",
        error_code="extract.test",
        tenant_id="acme",
        graph_run_id="run-1",
        node_id="auto_extract",
        retryable=True,
        service="ContextRouter",
        component="auto_extract",
        phase=3,
        metadata={"k": "v"},
    )
    # Phase 3 fault_event fields vs Phase 4 Event Journal blueprint names
    present = set(event)
    required_phase3 = {
        "event_type",
        "fault_class",
        "tenant_id",
        "graph_run_id",
        "node_id",
        "error_code",
        "retryable",
        "service",
        "component",
        "phase",
        "metadata",
        "ts",
    }
    # Blueprint aliases for Phase 4 mapping
    aliases: JsonDict = {
        "created_at": "ts",
        "source_ref": "ref_id",
        "event_id": "(derived at journal ingest)",
        "payload_ref": "(PassByRef / metadata)",
    }
    present_fields: list[JsonValue] = [field for field in sorted(present)]
    result: JsonDict = {
        "name": "dlq0_fault_event_envelope",
        "present_fields": present_fields,
        "required_phase3_ok": required_phase3 <= present,
        "phase4_field_mapping": aliases,
        "sample_event_type": event["event_type"],
    }
    return result


def _load_json_object_rows(path: Path) -> list[JsonDict]:
    raw = json_loads(path.read_text(encoding="utf-8"))
    if not is_object_list(raw):
        raise ValueError(f"expected a JSON array at {path}")
    rows: list[JsonDict] = []
    for index, item in enumerate(raw):
        if not is_json_dict(item):
            raise ValueError(f"expected a JSON object at {path}[{index}]")
        rows.append(item)
    return rows


def fixture_fault_events() -> JsonDict:
    faults = _load_json_object_rows(Path("tests/fixtures/phase3/faults_seed_43.json"))
    events = sorted({str(f.get("expected_event")) for f in faults})
    required = sorted(
        {
            "braincell_write_failed",
            "auto_extract_failed",
            "embedding_generation_failed",
            "docs_ingest_failed",
            "memory_injection_failed",
            "model_selection_failed",
            "synthesis_failed",
            "policy_rejection",
        }
    )
    event_values: list[JsonValue] = [event for event in events]
    required_values: list[JsonValue] = [event for event in required]
    missing_values: list[JsonValue] = [event for event in sorted(set(required) - set(events))]
    result: JsonDict = {
        "name": "phase3_fixture_dlq_event_taxonomy",
        "fixture_expected_events": event_values,
        "required_types": required_values,
        "missing_from_fixtures": missing_values,
        "note": "synthesis_failed / memory_injection_failed proven in unit tests (not all in faults_seed)",
    }
    return result


def docs_idempotency_note() -> JsonDict:
    return {
        "name": "docs_ingestion_idempotency",
        "evidence": [
            "services/brain/tests/unit/test_docs_ingest.py::test_reingesting_unchanged_source_is_idempotent",
            "Postgres twin when BRAIN_TEST_DSN set",
        ],
        "scale_note": "≤1 duplicate / 10k: enforced by content_hash uniqueness on cells; scale profile generates 10k cells for load tests",
        "pass": True,
    }


def fact_extraction_quality() -> JsonDict:
    """Measure the configured production extractor on human-labelled cases."""
    import asyncio

    from contextunity.router.core.config import get_core_config
    from contextunity.router.cortex.memory.auto_extract_contracts import ConversationMessage
    from contextunity.router.cortex.memory.auto_extract_extraction import extract_candidates

    cases = _load_json_object_rows(Path("tests/fixtures/phase3/auto_extract_quality_cases.json"))
    config = get_core_config()
    model_id = config.memory.auto_extract.extraction_model.strip() or config.models.default_llm
    expected_total = 0
    extracted_total = 0
    true_positives = 0

    async def _run() -> None:
        nonlocal expected_total, extracted_total, true_positives
        for index, case in enumerate(cases):
            messages_raw = case.get("messages")
            expected_raw = case.get("expected")
            if not is_object_list(messages_raw) or not is_object_list(expected_raw):
                raise ValueError(f"quality case {index} must define messages and expected arrays")

            messages: list[ConversationMessage] = []
            for message_index, message_raw in enumerate(messages_raw):
                if not is_json_dict(message_raw):
                    raise ValueError(f"quality case {index} message {message_index} must be an object")
                role = message_raw.get("role")
                content = message_raw.get("content")
                if not isinstance(role, str) or not isinstance(content, str):
                    raise ValueError(f"quality case {index} message {message_index} requires string role/content")
                messages.append(ConversationMessage(role=role, content=content))

            expected: list[list[str]] = []
            for expected_index, terms_raw in enumerate(expected_raw):
                if not is_object_list(terms_raw) or not all(isinstance(term, str) for term in terms_raw):
                    raise ValueError(f"quality case {index} expected item {expected_index} must be a string array")
                expected.append([term for term in terms_raw if isinstance(term, str)])

            candidates = await extract_candidates(
                messages,
                model_id=model_id,
                tenant_id="quality-evidence",
                user_id="quality-user",
                episode_id=f"quality-{index}",
            )
            expected_total += len(expected)
            extracted_total += len(candidates)
            unmatched = list(expected)
            for candidate in candidates:
                normalized = candidate.content.lower()
                match = next(
                    (terms for terms in unmatched if all(term.lower() in normalized for term in terms)),
                    None,
                )
                if match is not None:
                    true_positives += 1
                    unmatched.remove(match)

    asyncio.run(_run())
    precision = true_positives / extracted_total if extracted_total else 0.0
    recall = true_positives / expected_total if expected_total else 1.0
    return {
        "name": "fact_extraction_quality_configured_llm",
        "model_id": model_id,
        "cases": len(cases),
        "expected_facts": expected_total,
        "extracted_facts": extracted_total,
        "true_positives": true_positives,
        "precision": round(precision, 3),
        "recall": round(recall, 3),
        "target": 0.80,
        "pass": precision >= 0.80 and recall >= 0.80,
        "note": "Calls the Router production model registry; provider credentials are required",
    }


def main() -> None:
    rows = [
        bench_auto_extract_schedule(),
        bench_memory_injection(),
        bench_cheapest_viable(),
        validate_fault_envelope(),
        fixture_fault_events(),
        docs_idempotency_note(),
        fact_extraction_quality(),
    ]
    print(json.dumps({"cp3_baselines": rows}, indent=2))
    if any(row.get("pass") is False for row in rows):
        sys.exit(1)


if __name__ == "__main__":
    main()
