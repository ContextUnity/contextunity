"""Mutating and topology Router Brain executor behavior at the public SDK boundary."""

import pytest
from contextunity.core import sdk as brain_sdk
from contextunity.core.exceptions import PlatformServiceError, SecurityError
from contextunity.core.tokens import ContextToken
from langchain_core.messages import AIMessage, HumanMessage

from contextunity.router.cortex.compiler.platform_tools.brain.executors import (
    brain_memory_write_executor,
    brain_traverse_cell_graph_executor,
    brain_upsert_executor,
)
from contextunity.router.cortex.compiler.platform_tools.brain.schemas import (
    BrainMemoryWriteConfig,
    BrainTraverseCellGraphConfig,
    BrainUpsertConfig,
)

from .memory.auto_extract_runtime_test_support import RecordingAutoExtractRuntime
from .test_brain_executors import (
    BrainClientConstruction,
    BrainSdkBoundaryDouble,
    state_with_token,
)


@pytest.fixture()
def fake_brain() -> BrainSdkBoundaryDouble:
    return BrainSdkBoundaryDouble()


@pytest.fixture()
def public_brain_sdk(monkeypatch: pytest.MonkeyPatch, fake_brain: BrainSdkBoundaryDouble) -> None:
    """Compose mutating executors with the public Brain SDK constructor boundary."""

    def build_client(*, tenant_id: str, token: ContextToken) -> BrainSdkBoundaryDouble:
        fake_brain.client_constructions.append(BrainClientConstruction(tenant_id, token))
        return fake_brain

    monkeypatch.setattr(brain_sdk, "BrainClient", build_client)


@pytest.mark.usefixtures("public_brain_sdk")
class TestBrainMemoryWriteExecutor:
    @pytest.mark.asyncio
    async def test_writes_conversation_record_from_final_output(
        self, fake_brain: BrainSdkBoundaryDouble
    ) -> None:
        state = state_with_token(final_output={"content": "important discovery"})
        result = await brain_memory_write_executor(state, BrainMemoryWriteConfig())
        assert result["success"] is True
        assert result["conversation_record_id"] == str(
            fake_brain.append_conversation_record_calls[0].record_id
        )
        assert "important discovery" in fake_brain.append_conversation_record_calls[0].content

    @pytest.mark.asyncio
    async def test_writes_conversation_record_from_messages_fallback(
        self, fake_brain: BrainSdkBoundaryDouble
    ) -> None:
        state = state_with_token(messages=[AIMessage(content="response text")])
        await brain_memory_write_executor(state, BrainMemoryWriteConfig())
        assert "response text" in fake_brain.append_conversation_record_calls[0].content

    @pytest.mark.asyncio
    async def test_rejects_token_without_user_id(self, fake_brain: BrainSdkBoundaryDouble) -> None:
        with pytest.raises(SecurityError, match="user-bound"):
            await brain_memory_write_executor(
                state_with_token(user_id=None), BrainMemoryWriteConfig()
            )

    @pytest.mark.asyncio
    async def test_rejects_cross_user_config_override(
        self, fake_brain: BrainSdkBoundaryDouble
    ) -> None:
        with pytest.raises(SecurityError, match="must match"):
            await brain_memory_write_executor(
                state_with_token(user_id="user-1"), BrainMemoryWriteConfig(user_id="user-2")
            )

    @pytest.mark.asyncio
    async def test_session_id_propagated(self, fake_brain: BrainSdkBoundaryDouble) -> None:
        await brain_memory_write_executor(
            state_with_token(session_id="sess-42"), BrainMemoryWriteConfig()
        )
        assert fake_brain.append_conversation_record_calls[0].session_id == "sess-42"

    @pytest.mark.asyncio
    async def test_composes_auto_extract_runtime_ports_after_memory_write(
        self, fake_brain: BrainSdkBoundaryDouble
    ) -> None:
        from contextunity.router.core.config import RouterConfig, reset_core_config, set_core_config

        config = RouterConfig()
        config.local_mode = True
        config.memory.auto_extract.enabled = True
        config.memory.auto_extract.graph_completion.enabled = True
        config.memory.auto_extract.min_messages = 3
        set_core_config(config)
        try:
            runtime = RecordingAutoExtractRuntime()
            state = state_with_token(
                tenant_id="acme_backend",
                session_id="sess-42",
                messages=[
                    HumanMessage(content="one"),
                    AIMessage(content="two"),
                    HumanMessage(content="three"),
                ],
            )
            result = await brain_memory_write_executor(
                state, BrainMemoryWriteConfig(), auto_extract_ports=runtime.ports()
            )
            expected_id = str(fake_brain.append_conversation_record_calls[0].record_id)
            assert result["conversation_record_id"] == expected_id
            await runtime.drain()
            assert len(runtime.run_jobs) == 1
            assert runtime.run_jobs[0].conversation_record_id == expected_id
            assert [event_type for event_type, _ in runtime.terminal_events] == [
                "router.memory.auto_extract.scheduled"
            ]
        finally:
            reset_core_config()


@pytest.mark.usefixtures("public_brain_sdk")
class TestBrainUpsertExecutor:
    @pytest.mark.asyncio
    async def test_upserts_string_content(self, fake_brain: BrainSdkBoundaryDouble) -> None:
        result = await brain_upsert_executor(
            state_with_token(final_output={"content": "new document text"}), BrainUpsertConfig()
        )
        assert result["success"] is True
        assert "new document text" in fake_brain.upsert_calls[0].content

    @pytest.mark.asyncio
    async def test_upserts_dict_content_as_string(self, fake_brain: BrainSdkBoundaryDouble) -> None:
        await brain_upsert_executor(
            state_with_token(final_output={"key": "value"}), BrainUpsertConfig()
        )
        assert "key" in fake_brain.upsert_calls[0].content

    @pytest.mark.asyncio
    async def test_public_caller_uses_standalone_manual_cell(
        self, fake_brain: BrainSdkBoundaryDouble
    ) -> None:
        await brain_upsert_executor(
            state_with_token(final_output={"content": "doc"}),
            BrainUpsertConfig(collection="my_collection"),
        )
        assert fake_brain.upsert_calls[0].source_type == "manual"
        assert fake_brain.upsert_calls[0].cell_kind == "document"


@pytest.mark.usefixtures("public_brain_sdk")
class TestBrainTraverseCellGraphExecutor:
    @pytest.mark.asyncio
    async def test_rejects_oversized_entrypoint_sequence_before_uuid_work_or_client_io(
        self, fake_brain: BrainSdkBoundaryDouble
    ) -> None:
        state = state_with_token(dynamic={"cell_edge_entrypoint_ids": ["not-a-uuid"] * 1001})
        with pytest.raises(PlatformServiceError, match="canonical bound"):
            await brain_traverse_cell_graph_executor(state, BrainTraverseCellGraphConfig())
        assert fake_brain.traverse_calls == []

    @pytest.mark.asyncio
    async def test_rejects_non_uuid_entrypoint_before_client_io(
        self, fake_brain: BrainSdkBoundaryDouble
    ) -> None:
        state = state_with_token(dynamic={"cell_edge_entrypoint_ids": ["not-a-uuid"]})
        with pytest.raises(PlatformServiceError, match="valid UUIDs"):
            await brain_traverse_cell_graph_executor(state, BrainTraverseCellGraphConfig())
        assert fake_brain.traverse_calls == []

    @pytest.mark.asyncio
    async def test_entrypoint_and_result_limits_are_independent(
        self, fake_brain: BrainSdkBoundaryDouble
    ) -> None:
        state = state_with_token(
            dynamic={
                "cell_edge_entrypoint_ids": [
                    "11111111-1111-4111-8111-111111111111",
                    "22222222-2222-4222-8222-222222222222",
                ]
            }
        )
        await brain_traverse_cell_graph_executor(state, BrainTraverseCellGraphConfig(limit=1))
        request = fake_brain.traverse_calls[0]
        assert len(request.entrypoint_ids) == 2
        assert request.limit == 1

    @pytest.mark.asyncio
    async def test_calls_canonical_sdk_with_topology_only_request(
        self, fake_brain: BrainSdkBoundaryDouble
    ) -> None:
        state = state_with_token(
            dynamic={"cell_edge_entrypoint_ids": ["11111111-1111-4111-8111-111111111111"]}
        )
        result = await brain_traverse_cell_graph_executor(
            state, BrainTraverseCellGraphConfig(scope_path="acme", max_hops=2, limit=12)
        )
        request = fake_brain.traverse_calls[0]
        assert request.tenant_id == "acme"
        assert request.scope.path == "acme"
        assert request.max_hops == 2
        assert request.limit == 12
        assert result == {"nodes": [], "edges": [], "truncated": False}


pytestmark = pytest.mark.ordinary
