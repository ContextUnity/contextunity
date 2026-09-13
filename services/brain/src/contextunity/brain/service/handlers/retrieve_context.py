"""Graph-first composite context retrieval owned by Brain."""

from __future__ import annotations

import json
from uuid import UUID

import grpc
from contextunity.core import contextunit_pb2
from contextunity.core.authz import get_auth_context
from contextunity.core.cell_edges import CellEdgeRevisionRef, TraverseCellGraphInput
from contextunity.core.context_retrieval import (
    FactProjection,
    MarkdownContextItem,
    RetrieveContextExplanation,
    RetrieveContextRequest,
    RetrieveContextResult,
    ViewContextItem,
    decode_retrieve_context_request,
    encode_retrieve_context_result,
)
from contextunity.core.engram_resolution import (
    BrainCellResolutionRef,
    ResolveEngramsByEvidenceRefsRequest,
)
from contextunity.core.engrams import EngramRecord
from contextunity.core.exceptions import SecurityError
from contextunity.core.grpc_errors import grpc_error_handler
from contextunity.core.permissions import Permissions
from contextunity.core.search_cells import SearchCell, SearchCellsRequest

from contextunity.brain.cell_edges import CellEdgeAuthority
from contextunity.brain.engrams.edge_evidence_receipts import EngramVerifiedSubject
from contextunity.brain.search_cells import SearchCellsAuthority
from contextunity.brain.storage.protocols.engrams import EngramViewStorageProtocol

from ..handler_base import BrainHandlerBase
from ..helpers import (
    extract_token_from_context,
    make_response,
    parse_unit,
    resolve_tenant_id,
    validate_tenant_access,
    validate_token_for_read,
)

_FACT_KINDS = frozenset(("fact", "preference", "config"))


class RetrieveContextHandlersMixin(BrainHandlerBase):
    """Compose canonical retrieval owners into one bounded unary result."""

    @grpc_error_handler
    async def RetrieveContext(
        self, request: contextunit_pb2.ContextUnit, context: grpc.ServicerContext
    ) -> contextunit_pb2.ContextUnit:
        unit = parse_unit(request)
        try:
            params = decode_retrieve_context_request(unit.payload or {})
        except ValueError as exc:
            raise ValueError("RetrieveContext payload violates the canonical contract") from exc
        token = extract_token_from_context(context)
        validate_token_for_read(unit, token, context, required_permission=Permissions.BRAIN_READ)
        tenant_id = resolve_tenant_id(token)
        validate_tenant_access(token, tenant_id, context)
        if token is None:
            raise SecurityError("verified token required")
        subject = EngramVerifiedSubject.from_auth_context(get_auth_context(), tenant_id=tenant_id)
        tenant_id, user_id, project_id = subject.row_keys()
        authority = SearchCellsAuthority(
            tenant_id=tenant_id,
            principal_id=token.token_id,
            user_id=token.user_id,
            effective_permissions=tuple(sorted(token.effective_permissions)),
        )
        keyword = await self.search_cells_use_case.execute(
            authority,
            SearchCellsRequest(
                tenant_id=tenant_id,
                query_text=params.query_text,
                scope=params.scope,
                limit=params.budget.max_keyword_cells,
                retrieval_strategy="keyword",
            ),
        )
        if keyword.summary.decision == "gate_off":
            result = RetrieveContextResult(
                decision="gate_off",
                items=(),
                facts=(),
                explanation=RetrieveContextExplanation(
                    outcome="degraded",
                    source="graph",
                    fallback="none",
                    matched_ref_count=0,
                ),
            )
            return make_response(payload=encode_retrieve_context_result(result), parent_unit=unit)
        items, omitted = await self._project_graph(
            params,
            subject,
            tenant_id,
            user_id,
            project_id,
            authority,
            keyword.cells,
            params.budget.max_keyword_cells,
            params.budget.max_engrams,
            frozenset(),
        )
        facts = self._facts(keyword.cells, {})[: params.budget.max_facts]
        fallback = (
            not items
            and len(facts) < params.budget.max_facts
            and params.budget.max_semantic_cells > 0
        )
        if fallback:
            semantic = await self.search_cells_use_case.execute(
                authority,
                SearchCellsRequest(
                    tenant_id=tenant_id,
                    query_text=params.query_text,
                    scope=params.scope,
                    limit=params.budget.max_semantic_cells,
                    retrieval_strategy="semantic",
                ),
            )
            if semantic.summary.decision == "gate_off":
                result = RetrieveContextResult(
                    decision="gate_off",
                    items=(),
                    facts=(),
                    explanation=RetrieveContextExplanation(
                        outcome="degraded",
                        source="graph_then_vector",
                        fallback="vector_once",
                        matched_ref_count=0,
                    ),
                )
                return make_response(
                    payload=encode_retrieve_context_result(result), parent_unit=unit
                )
            semantic_items, semantic_omitted = await self._project_graph(
                params,
                subject,
                tenant_id,
                user_id,
                project_id,
                authority,
                semantic.cells,
                params.budget.max_semantic_cells,
                params.budget.max_engrams - len(items),
                frozenset(item.engram_id for item in items),
            )
            items.extend(semantic_items)
            omitted = omitted or semantic_omitted
            keyword_facts = {fact.key: fact for fact in facts}
            facts = [
                *facts,
                *(
                    fact
                    for fact in self._facts(semantic.cells, {})
                    if fact.key not in keyword_facts
                ),
            ][: params.budget.max_facts]
        packed_items, packed_facts, packed_omitted = self._pack(params, items, facts)
        result = RetrieveContextResult(
            decision="applied",
            items=tuple(packed_items),
            facts=tuple(packed_facts),
            explanation=RetrieveContextExplanation(
                outcome="degraded"
                if omitted or packed_omitted
                else ("context_applied" if packed_items or packed_facts else "no_evidence"),
                source="graph_then_vector" if fallback else "graph",
                fallback="vector_once" if fallback else "none",
                matched_ref_count=len(packed_items),
            ),
        )
        return make_response(payload=encode_retrieve_context_result(result), parent_unit=unit)

    async def _project_graph(
        self,
        params: RetrieveContextRequest,
        subject: EngramVerifiedSubject,
        tenant_id: str,
        user_id: str,
        project_id: str,
        authority: SearchCellsAuthority,
        cells: tuple[SearchCell, ...],
        phase_cell_limit: int,
        remaining_engrams: int,
        excluded_ids: frozenset[UUID],
    ) -> tuple[list[ViewContextItem | MarkdownContextItem], bool]:
        """Resolve active seeds through topology and one ordered batch projection."""
        seed_ids = tuple(UUID(cell.id) for cell in cells if _is_uuid(cell.id))
        if not seed_ids or remaining_engrams == 0:
            return [], False
        edge_authority = CellEdgeAuthority(
            tenant_id=tenant_id,
            principal_id=authority.principal_id,
            user_id=user_id,
            project_id=project_id,
        )
        authorized_scope = self.search_cells_use_case.authorizer.authorize_scope(
            authority=authority,
            tenant_id=tenant_id,
            scope=params.scope,
            settings=self.search_cells_use_case.settings,
        )
        traversal = await self.cell_edge_use_case.traverse(
            authority=edge_authority,
            authorized_scope=authorized_scope,
            request=TraverseCellGraphInput(
                tenant_id=tenant_id,
                entrypoint_ids=seed_ids,
                scope=params.scope,
                max_hops=params.budget.max_graph_hops,
                limit=phase_cell_limit,
            ),
        )
        refs = tuple(BrainCellResolutionRef(id=cell_id) for cell_id in seed_ids) + tuple(
            CellEdgeRevisionRef(
                edge_id=edge.edge_id, revision_id=edge.revision_id, content_hash=edge.content_hash
            )
            for edge in traversal.edges
        )
        resolved = await self.engram_curator.resolve_engrams_by_evidence_refs(
            subject=subject,
            tenant_id=tenant_id,
            user_id=user_id,
            project_id=project_id,
            request=ResolveEngramsByEvidenceRefsRequest(
                evidence_refs=refs[:64], scope=params.scope, limit=remaining_engrams
            ),
        )
        if not isinstance(self.storage, EngramViewStorageProtocol):
            raise SecurityError("Engram batch projection is unavailable")
        seen = set(excluded_ids)
        matches = tuple(
            match
            for match in resolved.matches
            if not (match.engram_id in seen or seen.add(match.engram_id))
        )
        batch = await self.storage.get_engram_view_batch(
            subject=subject,
            tenant_id=tenant_id,
            user_id=user_id,
            project_id=project_id,
            scope=params.scope,
            matches=matches,
        )
        projected: list[ViewContextItem | MarkdownContextItem] = []
        omitted = False
        for entry in batch:
            if entry.record is not None and entry.view is not None:
                projected.append(
                    ViewContextItem(
                        kind="view",
                        engram_id=entry.record.engram_id,
                        revision=entry.record.revision,
                        source_hash=entry.record.source_hash,
                        parent_content_hash=entry.record.content_hash,
                        view_content_hash=entry.view.content_hash,
                        lines=entry.view.lines,
                    )
                )
            elif entry.record is not None and _markdown_can_fit(
                entry.record, params.budget.max_context_bytes
            ):
                projected.append(
                    MarkdownContextItem(
                        kind="markdown",
                        engram_id=entry.record.engram_id,
                        revision=entry.record.revision,
                        source_hash=entry.record.source_hash,
                        parent_content_hash=entry.record.content_hash,
                        text=entry.record.markdown,
                    )
                )
            elif entry.record is not None:
                omitted = True
        return (
            projected[:remaining_engrams],
            omitted or len(projected) > remaining_engrams,
        )

    @staticmethod
    def _facts(
        cells: tuple[SearchCell, ...], initial: dict[str, FactProjection]
    ) -> list[FactProjection]:
        facts = dict(initial)
        for cell in cells:
            if cell.cell_kind not in _FACT_KINDS:
                continue
            key, value = cell.metadata.get("fact_key"), cell.metadata.get("fact_value")
            if isinstance(key, str) and key and isinstance(value, str):
                facts[key] = FactProjection(key=key, value=value)
        return list(facts.values())

    @staticmethod
    def _pack(
        params: RetrieveContextRequest,
        items: list[ViewContextItem | MarkdownContextItem],
        facts: list[FactProjection],
    ) -> tuple[list[ViewContextItem | MarkdownContextItem], list[FactProjection], bool]:
        selected_items: list[ViewContextItem | MarkdownContextItem] = []
        selected_facts: list[FactProjection] = []
        omitted = False
        for item in items[: params.budget.max_engrams]:
            selected_items.append(item)
            payload = {
                "items": [item.model_dump(mode="json") for item in selected_items],
                "facts": [fact.model_dump(mode="json") for fact in selected_facts],
            }
            if (
                len(
                    json.dumps(
                        payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False
                    ).encode()
                )
                > params.budget.max_context_bytes
            ):
                selected_items.pop()
                omitted = True
        for fact in facts[: params.budget.max_facts]:
            selected_facts.append(fact)
            payload = {
                "items": [item.model_dump(mode="json") for item in selected_items],
                "facts": [fact.model_dump(mode="json") for fact in selected_facts],
            }
            if (
                len(
                    json.dumps(
                        payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False
                    ).encode()
                )
                > params.budget.max_context_bytes
            ):
                selected_facts.pop()
                omitted = True
        return selected_items, selected_facts, omitted


def _is_uuid(value: str) -> bool:
    try:
        UUID(value)
    except ValueError:
        return False
    return True


def _markdown_can_fit(record: EngramRecord, max_context_bytes: int) -> bool:
    """Reject a canonical Markdown candidate that cannot fit even in an empty result."""
    payload = {
        "items": [
            {
                "kind": "markdown",
                "engram_id": str(record.engram_id),
                "revision": record.revision,
                "source_hash": record.source_hash,
                "parent_content_hash": record.content_hash,
                "text": record.markdown,
            }
        ],
        "facts": [],
    }
    return (
        len(
            json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode(
                "utf-8"
            )
        )
        <= max_context_bytes
    )


__all__ = ["RetrieveContextHandlersMixin"]
