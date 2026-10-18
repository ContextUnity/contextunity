"""Provider and request preparation for compiled LLM nodes."""

from __future__ import annotations

from typing import Literal

from contextunity.core.parsing import json_dumps
from contextunity.core.types import is_object_dict, is_object_list

from contextunity.router.core.exceptions import RouterLLMError
from contextunity.router.modules.models.base import BaseLLM

from ...compiler.state_routing import read_state_input
from ...types import GraphState
from .llm import logger, system_for_model_request
from .llm_support import LLMNodeRuntime, PreparedRequest


def prepare_model_request(
    runtime: LLMNodeRuntime,
    state: GraphState,
    selected_model: str,
    tenant_id: str,
) -> PreparedRequest:
    """Create the selected provider and preserve the manifest prompt/input cascade."""
    node_spec = runtime.node_spec
    manifest_config = runtime.manifest_config
    node_name = runtime.node_name
    nc = runtime.node_config
    state_input_key = runtime.state_input_key
    _system_for_model_request = system_for_model_request

    llm: BaseLLM | None = None
    registry_creation_failed = False
    try:
        create_kwargs: dict[str, object] = {}
        if tenant_id:
            create_kwargs["tenant_id"] = tenant_id
        from contextunity.router.cortex.config_resolution import metadata_project_id

        project_id = metadata_project_id(state)
        if project_id:
            create_kwargs["project_id"] = project_id

        # shield_key_name is auto-inferred from attenuated token permissions
        # in create_llm (lines 80-98 of registry/main.py)
        llm = runtime.ports.registry.create_llm(selected_model, config=None, **create_kwargs)
    except Exception as exc:
        # Boundary conversion: registry/provider errors → RouterLLMError (never swallow).
        runtime.ports.events.emit_brain_event(
            "llm_error",
            node_name,
            {
                "model": selected_model,
                "error": "registry_error",
            },
        )
        logger.error(
            "Node '%s' failed to create LLM '%s' (exception_type=%s)",
            node_name,
            selected_model,
            type(exc).__name__,
        )
        registry_creation_failed = True

    if registry_creation_failed or llm is None:
        raise RouterLLMError(
            message=f"Node '{node_name}' failed to create LLM '{selected_model}'",
            node_name=node_name,
            model=selected_model,
        )

    # ── Persona resolution: node > global > default ─────────────

    # Persona provides the base system prompt for every LLM call.
    # prompt_ref extends it (appended), not replaces.
    from contextunity.router.cortex.shadower.persona import (
        DEFAULT_PERSONA,
        PersonaEngine,
    )

    _persona_engine = PersonaEngine()
    persona_name = (
        node_spec.get("persona") or nc.persona or manifest_config.get("persona") or DEFAULT_PERSONA
    )
    persona_template = _persona_engine.get_template(persona_name)
    persona_system_prompt = persona_template.system_prompt if persona_template else ""

    # Node-level system_prompt (from config) overrides persona completely
    explicit_system_prompt = nc.system_prompt
    system_prompt: str | None
    if explicit_system_prompt:
        system_prompt = str(explicit_system_prompt)
    elif persona_system_prompt:
        system_prompt = persona_system_prompt
    else:
        system_prompt = None

    # prompt_ref extends the base (persona or explicit), not replaces.
    # Prompt text must come from the **active graph** config (same source
    # secure_node integrity checks), not denormalized multi-graph merge.
    if node_spec.get("prompt_ref"):
        from contextunity.router.cortex.config_resolution import (
            active_graph_entry,
            active_graph_runtime_config,
        )
        from contextunity.router.cortex.prompt_source import resolve_node_prompt

        graph_runtime = active_graph_runtime_config(state)
        node_prompts = graph_runtime.get("node_prompts")
        ref_prompt: object = None
        if isinstance(node_prompts, dict):
            ref_prompt = node_prompts.get(node_name)
        if not isinstance(ref_prompt, str) or not ref_prompt:
            entry = active_graph_entry(state)
            entry_cfg = entry.get("config") if entry is not None else None
            if is_object_dict(entry_cfg):
                ref_prompt = entry_cfg.get(f"{node_name}_prompt")
        if not isinstance(ref_prompt, str) or not ref_prompt:
            # Fixture/single-graph fallback: denormalized config when active
            # graph has no prompt blob.
            inner_config = manifest_config.get("config", manifest_config)
            ref_prompt = (
                inner_config.get(f"{node_name}_prompt") if is_object_dict(inner_config) else None
            )
        ref_text = resolve_node_prompt(state, node_name, ref_prompt)
        if ref_text:
            system_prompt = f"{system_prompt}\n\n{ref_text}" if system_prompt else ref_text

    # Injected memory context (config.memory.inject / synapse_lookup) —
    # bounded summaries only, appended last so persona/prompt_ref intent
    # is never diluted by however much memory happened to be injected.
    from contextunity.router.cortex.compiler.memory_injection import (
        format_memory_context_for_prompt,
    )

    memory_context = format_memory_context_for_prompt(state)
    if memory_context:
        system_prompt = f"{system_prompt}\n\n{memory_context}" if system_prompt else memory_context
        from contextunity.router.core.context import append_provenance

        append_provenance(f"memory_injection:{node_name}")

    # Read input from state (resolves dynamic → top-level → default)
    input_data_obj: object = read_state_input(state, state_input_key, default=[])

    # Build ModelRequest from state messages
    from contextunity.router.modules.models.types import ModelPart, ModelRequest, TextPart

    parts: list[ModelPart] = []

    if is_object_list(input_data_obj):
        if all(
            is_object_dict(item) and "role" in item and "content" in item for item in input_data_obj
        ):
            # Entry node: input_data is a conversation messages list.
            for msg in input_data_obj:
                if not is_object_dict(msg):
                    continue
                role = str(msg.get("role", "user"))
                content = str(msg.get("content", ""))
                if role == "system":
                    text = content.strip()
                    if text:
                        system_prompt = f"{system_prompt}\n\n{text}" if system_prompt else text
                elif content:
                    parts.append(TextPart(text=content))
        elif input_data_obj:
            # Downstream structured rows are data, not chat messages.
            parts.append(TextPart(text=json_dumps(input_data_obj, ensure_ascii=False, default=str)))
    elif is_object_dict(input_data_obj):
        # Downstream node: input_data is the direct predecessor's output
        # (final_output by default) or intermediate_results if explicitly
        # configured. User question is always prepended for LLM context.
        input_data = {str(key): value for key, value in input_data_obj.items()}

        # Prepend user's original question for context
        user_messages = state.get("messages", [])
        for msg in user_messages:
            if is_object_dict(msg) and msg.get("role") == "user":
                user_content = str(msg.get("content", ""))
                if user_content:
                    parts.append(TextPart(text=f"User question: {user_content}"))
                    break

        if state_input_key == "intermediate_results":
            # Format accumulated pipeline results with labels
            sections: list[str] = []
            for key, value in input_data.items():
                try:
                    val_str = json_dumps(value, ensure_ascii=False, default=str)
                except (TypeError, ValueError):
                    val_str = str(value)
                sections.append(f"--- {key} ---\n{val_str}")
            if sections:
                parts.append(TextPart(text="\n\n".join(sections)))
        else:
            try:
                parts.append(
                    TextPart(
                        text=json_dumps(input_data, ensure_ascii=False, default=str),
                    )
                )
            except (TypeError, ValueError):
                parts.append(TextPart(text=str(input_data)))
    elif isinstance(input_data_obj, str):
        parts.append(TextPart(text=input_data_obj))
    else:
        parts.append(TextPart(text=str(input_data_obj)))

    if not parts:
        parts.append(TextPart(text=""))

    # PII anonymization is handled by secure_node wrapper — state
    # arrives with messages already anonymized.

    prov: dict[str, object] = dict(nc.provider_config)
    if nc.tool_choice is not None:
        prov["tool_choice"] = nc.tool_choice
    if nc.max_tool_calls is not None:
        prov["max_tool_calls"] = nc.max_tool_calls

    out_fmt = nc.output_format or "text"
    resp_fmt: Literal["text", "json_object"] | None = "json_object" if out_fmt == "json" else None
    if resp_fmt is not None:
        prov["response_format"] = resp_fmt

    model_request = ModelRequest(
        parts=parts,
        system=_system_for_model_request(system_prompt),
        provider_config=prov,
        temperature=nc.temperature,
        max_output_tokens=nc.max_tokens,
        response_format=resp_fmt,
    )

    return PreparedRequest(
        llm=llm,
        model_request=model_request,
        input_data_obj=input_data_obj,
    )


__all__ = ["prepare_model_request"]
