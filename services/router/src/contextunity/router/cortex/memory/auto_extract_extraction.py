"""Model selection and candidate extraction for auto-extraction."""

from __future__ import annotations

from typing import Literal

from contextunity.core import get_contextunit_logger
from contextunity.core.parsing import json_loads
from contextunity.core.sdk.conversation import ConversationRecordRef
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from contextunity.router.conductor import ModelSelectionResult
from contextunity.router.conductor.evidence import SynapseQueryClient
from contextunity.router.conductor.types import FederatedBindingContext
from contextunity.router.cortex.types import GraphState, RegisteredProjectConfig
from contextunity.router.modules.models.types import ModelRequest, TextPart

from .auto_extract_contracts import (
    EXTRACT_PROMPT,
    CandidateExtractor,
    ConversationMessage,
    ExtractedCellCandidate,
    compute_content_hash,
)
from .auto_extract_policy import ResolvedAutoExtractPolicy

logger = get_contextunit_logger(__name__)
_EXTRACT_TASK_TYPE = "memory_extract"
_EXTRACT_NODE_ROLE = "worker"


class _ExtractedFactWire(BaseModel):
    model_config = ConfigDict(extra="forbid")

    cell_kind: Literal["fact"] = "fact"
    content: str = Field(min_length=1, max_length=12_000)
    confidence: float = Field(ge=0.0, le=1.0)


class _ExtractResponseWire(BaseModel):
    model_config = ConfigDict(extra="forbid")

    facts: list[_ExtractedFactWire] = Field(max_length=50)


async def select_extraction_model(
    *,
    tenant_id: str,
    policy: ResolvedAutoExtractPolicy,
    brain_client: SynapseQueryClient | None = None,
    pinned_model: str | None = None,
    project_config: RegisteredProjectConfig | None = None,
    federated_binding: FederatedBindingContext | None = None,
) -> tuple[str | None, ModelSelectionResult | None]:
    """Select an extraction model using the shared conductor policy."""
    from contextunity.router.conductor.runtime import select_model_runtime

    model_id, result, _ = await select_model_runtime(
        tenant_id=tenant_id,
        task_type=_EXTRACT_TASK_TYPE,
        node_role=_EXTRACT_NODE_ROLE,
        project_config=project_config,
        brain_client=brain_client,
        pinned_model=pinned_model,
        default_safe_model=policy.extraction_model.strip() or None,
        max_cost_usd=policy.max_cost_usd,
        federated_binding=federated_binding,
        scope_path=f"{tenant_id}.auto_extract",
        require_catalog_for_static=True,
    )
    return model_id, result


async def _llm_candidates(
    messages: list[ConversationMessage],
    *,
    model_id: str,
    tenant_id: str,
    user_id: str,
    conversation_record_ref: ConversationRecordRef,
    invocation_state: GraphState | None = None,
) -> list[ExtractedCellCandidate]:
    from contextunity.router.cortex.compiler.node_executors.llm_invocation import (
        generate_with_node_privacy,
    )
    from contextunity.router.modules.models.invocation_gateway import ModelInvocationContext
    from contextunity.router.modules.models.registry import model_registry

    conversation = "\n".join(
        f"{message.role.upper()}: {message.content}" for message in messages[-20:]
    )
    model = model_registry.create_llm(model_id, tenant_id=tenant_id)
    response = await generate_with_node_privacy(
        model,
        ModelRequest(
            parts=[TextPart(text=EXTRACT_PROMPT.format(conversation=conversation))],
            response_format="json_object",
        ),
        None,
        invocation_context=ModelInvocationContext.auto_extract(),
        node_name="auto_extract",
        state=invocation_state,
        fallback_model_name=model_id,
    )
    text = response.text
    try:
        parsed = json_loads(text)
        response = _ExtractResponseWire.model_validate(parsed)
    except (ValueError, ValidationError) as exc:
        raise ValueError(f"auto_extract model {model_id!r} returned an invalid response") from exc
    candidates: list[ExtractedCellCandidate] = []
    for fact in response.facts:
        content = fact.content.strip()
        candidates.append(
            ExtractedCellCandidate(
                cell_kind=fact.cell_kind,
                content=content,
                confidence=fact.confidence,
                content_hash=compute_content_hash(
                    tenant_id=tenant_id,
                    user_id=user_id,
                    cell_kind=fact.cell_kind,
                    content=content,
                ),
                source_conversation_record_refs=[conversation_record_ref],
            )
        )
    return candidates


async def extract_candidates(
    messages: list[ConversationMessage],
    *,
    model_id: str,
    tenant_id: str,
    user_id: str,
    conversation_record_ref: ConversationRecordRef,
    extractor: CandidateExtractor | None = None,
    invocation_state: GraphState | None = None,
) -> list[ExtractedCellCandidate]:
    """Extract candidates with an injected test seam or configured model."""
    if extractor is not None:
        return await extractor(messages, model_id=model_id)
    return await _llm_candidates(
        messages,
        model_id=model_id,
        tenant_id=tenant_id,
        user_id=user_id,
        conversation_record_ref=conversation_record_ref,
        invocation_state=invocation_state,
    )


__all__ = ["extract_candidates", "select_extraction_model"]
