"""Memory manager — orchestrates Semantic, Conversation History, and Entity memory layers.

Uses BrainClient SDK for all persistent memory operations.
"""

from __future__ import annotations

from contextunity.core import get_contextunit_logger
from contextunity.core.sdk import BrainClient
from contextunity.core.search_cells import SearchCellsGateOffError, SearchScope
from contextunity.core.types import JsonDict, WireValue

from .config import RouterConfig
from .conversation_history import append_router_conversation_record

logger = get_contextunit_logger(__name__)


class MemoryManager:
    """Orchestrates Semantic, Conversation History, and Entity memory layers.

    Builds context blocks for LLM nodes using real Brain data.
    """

    def __init__(self, config: RouterConfig, *, tenant_id: str):
        """Create a Brain client scoped to an explicitly authorized configured tenant."""
        self.config: RouterConfig = config

        from contextunity.router.core.brain_token import get_brain_service_token

        tenant_scope = tuple(config.router.tenants)
        if tenant_id not in tenant_scope:
            from contextunity.core.exceptions import SecurityError

            raise SecurityError(
                f"Router MemoryManager tenant {tenant_id!r} is outside configured scope"
            )
        self._tenant_id = tenant_id
        self.brain: BrainClient = BrainClient(
            tenant_id=tenant_id,
            token=get_brain_service_token(allowed_tenants=(tenant_id,)),
        )

    async def compile_context(
        self,
        user_id: str,
        query: str,
        session_id: str | None = None,
    ) -> str:
        """Assemble a system context block from multiple memory layers.

        Args:
            user_id: User identifier.
            query: Current user query (for semantic search).
            session_id: Optional session identifier (reserved for future use).

        Returns:
            Formatted context string for LLM system prompt.
        """
        _ = session_id
        context_parts: list[str] = []

        # 1. Semantic Memory (RAG Chunks)
        try:
            semantic_result = await self.brain.search_cells(
                tenant_id=self._tenant_id,
                query_text=query,
                scope=SearchScope(mode="tenant"),
                limit=5,
            )
            semantic_results = semantic_result.require_applied()
            if semantic_results:
                chunks = "\n".join(r.content for r in semantic_results if r.content)
                if chunks:
                    context_parts.append(f"### Relevant Knowledge\n{chunks}")
        except SearchCellsGateOffError:
            raise
        except Exception:
            logger.error("Failed to fetch semantic memory")

        # 2. Conversation History Memory (Recent conversation conversation_records)
        try:
            conversation_records = await self.brain.query_conversation_history(
                tenant_id=self._tenant_id,
                projection="recent",
                user_id=user_id,
                limit=5,
            )
            if conversation_records:
                conversation_record_lines: list[str] = []
                for record in conversation_records:
                    conversation_record_lines.append(
                        f"- [{record.created_at.isoformat()}] {record.content}"
                    )
                if conversation_record_lines:
                    context_parts.append(
                        "### Recent History\n" + "\n".join(conversation_record_lines)
                    )
        except Exception as e:
            logger.error("Failed to fetch conversation history memory: %s", e)

        # Entity facts live in canonical BrainCells (UpsertCell/QueryCells).

        return "\n\n".join(context_parts) if context_parts else ""

    async def record_conversation(
        self,
        user_id: str,
        content: str,
        session_id: str,
        metadata: JsonDict | None = None,
    ) -> str:
        """Persist a new interaction to conversation history memory via Brain.

        Args:
            user_id: User identifier.
            content: Conversation Record content.
            session_id: Session identifier.
            metadata: Additional metadata.

        Returns:
            Conversation Record ID.
        """
        try:
            conversation_record_ref = await append_router_conversation_record(
                self.brain,
                tenant_id=self._tenant_id,
                user_id=user_id,
                content=content,
                session_id=session_id,
                kind="conversation_note",
                metadata=metadata,
            )
            conversation_record_id = str(conversation_record_ref.record_id)
            logger.info(
                "Recorded conversation_record %s for user %s", conversation_record_id, user_id
            )
            return conversation_record_id
        except Exception as e:
            logger.error("Failed to record conversation_record: %s", e)
            return ""

    async def upsert_fact(
        self,
        user_id: str,
        key: str,
        value: WireValue,
        confidence: float = 1.0,
    ) -> None:
        """Store a persistent fact as canonical BrainCell (cell_kind='fact')."""
        try:
            fact_metadata: JsonDict = {
                "fact_key": key,
                "fact_value": str(value),
                "confidence": confidence,
            }
            await self.brain.upsert_cell(
                tenant_id=self._tenant_id,
                user_id=user_id,
                cell_kind="fact",
                content=str(value),
                metadata=fact_metadata,
                source_type="memory",
            )
            logger.info("Upserted one fact cell")
        except Exception:
            logger.error("Failed to upsert fact cell")
