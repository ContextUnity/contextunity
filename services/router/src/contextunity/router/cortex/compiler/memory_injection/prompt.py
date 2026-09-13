"""Bounded prompt formatting for injected memory state."""

from __future__ import annotations

from contextunity.core.types import is_object_dict, is_object_list

from contextunity.router.cortex.compiler.state_routing import read_state_input
from contextunity.router.cortex.types import GraphState

# ── Prompt Context Formatting ──────────────────────────────────────

_MAX_FACTS_IN_PROMPT = 10
_MAX_CONVERSATION_RECORDS_IN_PROMPT = 5
_MAX_SYNAPSES_IN_PROMPT = 10
_MAX_ENGRAMS_IN_PROMPT = 5
_MAX_ENGRAM_MARKDOWN_CHARS = 4_096


def _short_ref(value: object, *, max_len: int = 12) -> str | None:
    if not isinstance(value, str) or not value:
        return None
    if len(value) <= max_len:
        return value
    return f"{value[: max_len - 1]}…"


def _format_facts(facts: object) -> str | None:
    if not is_object_dict(facts) or not facts:
        return None
    lines: list[str] = []
    for key, value in list(facts.items())[:_MAX_FACTS_IN_PROMPT]:
        # Keep "key: value" readable form; append short provenance for M04.
        lines.append(f"- {key}: {value} [fact:{_short_ref(str(key)) or 'n/a'}]")
    return "Known facts about the user:\n" + "\n".join(lines)


def _format_conversation_records(conversation_records: object) -> str | None:
    if not is_object_list(conversation_records) or not conversation_records:
        return None
    lines: list[str] = []
    for conversation_record in conversation_records[:_MAX_CONVERSATION_RECORDS_IN_PROMPT]:
        if not is_object_dict(conversation_record):
            continue
        content = conversation_record.get("content")
        if not isinstance(content, str) or not content:
            continue
        ep_id = _short_ref(conversation_record.get("id"))
        if ep_id:
            lines.append(f"- {content} [conversation_record:{ep_id}]")
        else:
            lines.append(f"- {content}")
    if not lines:
        return None
    return "Recent conversation conversation_records:\n" + "\n".join(lines)


def _format_synapses(synapses: object) -> str | None:
    if not is_object_list(synapses) or not synapses:
        return None
    lines: list[str] = []
    for synapse in synapses[:_MAX_SYNAPSES_IN_PROMPT]:
        if not is_object_dict(synapse):
            continue
        summary = synapse.get("context_summary")
        action_type = synapse.get("action_type")
        q_composite = synapse.get("q_composite")
        label = (
            str(summary) if isinstance(summary, str) and summary else str(action_type or "action")
        )
        syn_id = _short_ref(synapse.get("id"))
        provenance = f" [synapse:{syn_id}]" if syn_id else ""
        if isinstance(q_composite, int | float):
            lines.append(f"- {label} (quality {q_composite:.2f}){provenance}")
        else:
            lines.append(f"- {label}{provenance}")
    if not lines:
        return None
    return "Relevant past experience (BrainSynapse):\n" + "\n".join(lines)


def _format_engram_markdown(engram_markdown: object) -> str | None:
    """Project only already-authorized Engram Markdown under fixed prompt bounds."""
    if not is_object_list(engram_markdown) or not engram_markdown:
        return None
    excerpts: list[str] = []
    remaining = _MAX_ENGRAM_MARKDOWN_CHARS
    for markdown in engram_markdown[:_MAX_ENGRAMS_IN_PROMPT]:
        if not isinstance(markdown, str):
            continue
        excerpt = markdown.strip()
        if not excerpt:
            continue
        excerpt = excerpt[:remaining].rstrip()
        if not excerpt:
            break
        excerpts.append(excerpt)
        remaining -= len(excerpt)
        if remaining == 0:
            break
    if not excerpts:
        return None
    return "Relevant verified Engram context:\n" + "\n\n".join(excerpts)


def format_memory_context_for_prompt(state: GraphState) -> str | None:
    """Build a bounded, labeled summary of injected memory for the system prompt.

    Reads every source this module can produce: BrainCell facts/conversation_records
    from ``_memory_load`` (``state["memory"]``), the depth-tier BrainSynapse
    query (``state["memory_synapses"]``), and the per-node
    ``synapse_lookup`` query (``state["dynamic"]["synapses"]``) — kept in
    clearly labeled, separate sections rather than one blended blob, and
    capped at a fixed item count regardless of how many the underlying
    query actually fetched. Each line carries a short provenance tag.
    Returns ``None`` when nothing was injected.
    """
    sections: list[str] = []

    memory = state.get("memory")
    if is_object_dict(memory):
        facts_section = _format_facts(memory.get("facts"))
        if facts_section:
            sections.append(facts_section)
        conversation_records_section = _format_conversation_records(
            memory.get("conversation_records")
        )
        if conversation_records_section:
            sections.append(conversation_records_section)
        engram_section = _format_engram_markdown(memory.get("engram_markdown"))
        if engram_section:
            sections.append(engram_section)

    memory_synapses = state.get("memory_synapses")
    synapses: object = memory_synapses.get("synapses") if is_object_dict(memory_synapses) else None
    if not is_object_list(synapses):
        synapses = read_state_input(state, "synapses")
    synapses_section = _format_synapses(synapses)
    if synapses_section:
        sections.append(synapses_section)

    return "\n\n".join(sections) if sections else None
