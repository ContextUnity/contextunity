"""ContextZero Privacy Graph — LangGraph subgraph for the privacy pipeline.

This graph can be:
1. Used as a standalone subgraph in ContextRouter
2. Invoked as a tool by the dispatcher agent
3. Registered in graph_registry for direct access

Graph flow:
    session_init → anonymize → [leak_check] → persona_inject → forward →
    deanonymize → audit → session_cleanup → END

State:
    ZeroState carries all privacy context through the graph:
    - raw input → anonymized → persona-enriched → LLM response → restored
"""

from __future__ import annotations

import logging
import time
import uuid
from typing import Annotated, Any, Sequence, TypedDict

from langgraph.graph import END, StateGraph

logger = logging.getLogger(__name__)


# ============================================================================
# State Definition
# ============================================================================


class ZeroState(TypedDict):
    """State for the ContextZero privacy pipeline graph."""

    # Identity
    session_id: str
    tenant_id: str

    # Input
    raw_prompt: str
    messages: list[dict[str, Any]]

    # Privacy pipeline
    anonymized_prompt: str
    persona_name: str
    persona_injected: bool
    final_prompt: str  # After persona injection

    # LLM
    llm_response: str
    restored_response: str

    # Audit
    entities_masked: int
    entity_types: list[str]
    pii_leaked: bool
    latency_ms: float
    audit: dict[str, Any]

    # Control
    error: str
    forward_to_llm: bool  # If False, skip LLM call (dry-run / scan-only)


# ============================================================================
# Graph Nodes
# ============================================================================


async def session_init_node(state: ZeroState) -> dict[str, Any]:
    """Initialize privacy session with ephemeral AES-256 encryption."""
    from contextzero import ProxyService
    from contextzero.config import get_config
    from contextzero.masking import MaskingConfig

    session_id = state.get("session_id") or f"zero-{uuid.uuid4().hex[:12]}"
    tenant_id = state.get("tenant_id", "default")

    # Store the service in module-level cache
    _ensure_service()

    logger.debug("Privacy session initialized: %s (tenant: %s)", session_id, tenant_id)
    return {
        "session_id": session_id,
        "tenant_id": tenant_id,
        "error": "",
    }


async def anonymize_node(state: ZeroState) -> dict[str, Any]:
    """Anonymize PII in the raw prompt."""
    from contextzero import ProxyRequest

    service = _ensure_service()
    start = time.perf_counter()

    try:
        resp = service.anonymize(
            ProxyRequest(
                prompt=state["raw_prompt"],
                session_id=state["session_id"],
            )
        )
        elapsed = (time.perf_counter() - start) * 1000

        return {
            "anonymized_prompt": resp.anonymized_prompt,
            "entities_masked": resp.entities_masked,
            "entity_types": resp.entity_types,
            "latency_ms": elapsed,
        }
    except Exception as e:
        logger.error("Anonymization failed: %s", e)
        return {
            "anonymized_prompt": "",
            "error": f"Anonymization failed: {e}",
            "entities_masked": 0,
        }


async def leak_check_node(state: ZeroState) -> dict[str, Any]:
    """Verify no PII leaked through anonymization (PostMaskScanner)."""
    from contextzero.masking.scanner import PostMaskScanner

    if state.get("error"):
        return {}

    scanner = PostMaskScanner()
    leaked = scanner.scan_text(state["anonymized_prompt"])

    if leaked:
        logger.warning("PII LEAK DETECTED after anonymization: %s", leaked)
        return {
            "pii_leaked": True,
            "error": f"PII leak detected: {leaked}. Blocking request.",
        }

    return {"pii_leaked": False}


async def persona_inject_node(state: ZeroState) -> dict[str, Any]:
    """Inject persona system prompt if configured."""
    if state.get("error"):
        return {"final_prompt": state.get("anonymized_prompt", "")}

    persona_name = state.get("persona_name", "")
    prompt = state["anonymized_prompt"]

    if persona_name:
        try:
            from contextzero import PersonaEngine

            engine = PersonaEngine()
            persona = engine.create_persona(
                persona_name, session_id=state["session_id"]
            )
            prompt = persona.inject_into_prompt(prompt)
            return {
                "final_prompt": prompt,
                "persona_injected": True,
            }
        except KeyError:
            logger.warning("Unknown persona '%s', skipping injection", persona_name)

    return {
        "final_prompt": prompt,
        "persona_injected": False,
    }


async def forward_node(state: ZeroState) -> dict[str, Any]:
    """Forward anonymized prompt to LLM (placeholder — actual LLM call is external).

    In production, this node either:
    - Calls the LLM directly (if ContextZero runs as a standalone proxy)
    - Returns the anonymized prompt for the caller to handle (subgraph mode)
    """
    if state.get("error"):
        return {"llm_response": ""}

    if not state.get("forward_to_llm", True):
        # Dry-run mode: return the anonymized prompt as "response"
        return {"llm_response": state["final_prompt"]}

    # In subgraph mode, the LLM call happens outside this graph.
    # The caller should set llm_response in the state before deanonymize.
    # For standalone mode, the actual LLM call would go here.
    return {}


async def deanonymize_node(state: ZeroState) -> dict[str, Any]:
    """Restore PII in the LLM response."""
    if state.get("error") or not state.get("llm_response"):
        return {"restored_response": state.get("llm_response", "")}

    from contextzero import DeanonymizeRequest

    service = _ensure_service()

    try:
        restored = service.deanonymize(
            DeanonymizeRequest(
                text=state["llm_response"],
                session_id=state["session_id"],
            )
        )
        return {"restored_response": restored}
    except KeyError:
        logger.warning("Session '%s' not found for deanonymization", state["session_id"])
        return {"restored_response": state["llm_response"]}


async def audit_node(state: ZeroState) -> dict[str, Any]:
    """Generate audit trail for the privacy pipeline.

    Also logs a trace to Brain (if available) for observability.
    Trace metadata contains only counts and entity types — never raw PII.
    """
    audit = {
        "session_id": state["session_id"],
        "tenant_id": state.get("tenant_id", "default"),
        "entities_masked": state.get("entities_masked", 0),
        "entity_types": state.get("entity_types", []),
        "pii_leaked": state.get("pii_leaked", False),
        "persona_name": state.get("persona_name", ""),
        "persona_injected": state.get("persona_injected", False),
        "latency_ms": state.get("latency_ms", 0.0),
        "error": state.get("error", ""),
        "timestamp": time.time(),
    }

    if state.get("pii_leaked"):
        logger.warning("AUDIT: PII leak detected in session %s", state["session_id"])
    else:
        logger.info(
            "AUDIT: session=%s entities=%d latency=%.0fms",
            state["session_id"],
            audit["entities_masked"],
            audit["latency_ms"],
        )

    # Log trace to Brain (best-effort — never block the pipeline)
    try:
        from contextcore import BrainClient

        brain = BrainClient()
        await brain.log_trace(
            tenant_id=audit["tenant_id"],
            trace_type="privacy_audit",
            metadata={
                "session_id": audit["session_id"],
                "entities_masked": audit["entities_masked"],
                "entity_types": audit["entity_types"],
                "pii_leaked": audit["pii_leaked"],
                "persona_injected": audit["persona_injected"],
                "latency_ms": audit["latency_ms"],
                "has_error": bool(audit["error"]),
            },
        )
    except Exception as e:
        # Brain unavailable — non-fatal, trace is optional
        logger.debug("Could not log privacy trace to Brain: %s", e)

    return {"audit": audit}


async def session_cleanup_node(state: ZeroState) -> dict[str, Any]:
    """Destroy session and wipe keys from RAM."""
    service = _ensure_service()
    try:
        service.destroy_session(state["session_id"])
    except Exception as e:
        logger.debug("Session cleanup: %s", e)
    return {}


# ============================================================================
# Routing
# ============================================================================


def should_block(state: ZeroState) -> str:
    """Check if request should be blocked due to errors or PII leaks."""
    if state.get("error"):
        return "blocked"
    return "continue"


def should_forward(state: ZeroState) -> str:
    """Check if we should forward to LLM or skip."""
    if state.get("error"):
        return "audit"
    if not state.get("forward_to_llm", True):
        return "audit"
    return "forward"


# ============================================================================
# Service Singleton
# ============================================================================

_service = None


def _ensure_service():
    """Get or create the module-level ProxyService."""
    global _service
    if _service is None:
        from contextzero import ProxyService
        from contextzero.config import get_config
        from contextzero.masking import MaskingConfig

        _service = ProxyService.create(
            masking_config=MaskingConfig(),
            config=get_config(),
        )
    return _service


# ============================================================================
# Graph Builder
# ============================================================================


def build_zero_graph() -> StateGraph:
    """Build the ContextZero privacy pipeline graph.

    Graph flow:
        session_init → anonymize → leak_check →
            [blocked] → audit → cleanup → END
            [continue] → persona_inject →
                [forward] → forward → deanonymize → audit → cleanup → END
                [audit] → audit → cleanup → END
    """
    workflow = StateGraph(ZeroState)

    # Add nodes
    workflow.add_node("session_init", session_init_node)
    workflow.add_node("anonymize", anonymize_node)
    workflow.add_node("leak_check", leak_check_node)
    workflow.add_node("persona_inject", persona_inject_node)
    workflow.add_node("forward", forward_node)
    workflow.add_node("deanonymize", deanonymize_node)
    workflow.add_node("audit", audit_node)
    workflow.add_node("session_cleanup", session_cleanup_node)

    # Set entry point
    workflow.set_entry_point("session_init")

    # Edges
    workflow.add_edge("session_init", "anonymize")
    workflow.add_edge("anonymize", "leak_check")

    # After leak check: block or continue
    workflow.add_conditional_edges(
        "leak_check",
        should_block,
        {
            "blocked": "audit",
            "continue": "persona_inject",
        },
    )

    # After persona inject: forward to LLM or skip
    workflow.add_conditional_edges(
        "persona_inject",
        should_forward,
        {
            "forward": "forward",
            "audit": "audit",
        },
    )

    # Forward → deanonymize → audit
    workflow.add_edge("forward", "deanonymize")
    workflow.add_edge("deanonymize", "audit")

    # Audit → cleanup → END
    workflow.add_edge("audit", "session_cleanup")
    workflow.add_edge("session_cleanup", END)

    return workflow


def compile_zero_graph():
    """Compile and return the ContextZero graph."""
    return build_zero_graph().compile()


__all__ = ["ZeroState", "build_zero_graph", "compile_zero_graph"]
