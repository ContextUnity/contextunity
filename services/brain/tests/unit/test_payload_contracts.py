from __future__ import annotations

import pytest
from pydantic import ValidationError

from contextunity.brain.payloads import (
    GetEpisodeStatsPayload,
    QueryMemoryPayload,
    ReadBlackboardPayload,
    SearchPayload,
)


class TestBrainPayloadContracts:
    def test_search_payload_rejects_extra_fields(self):
        with pytest.raises(ValidationError, match="Extra inputs are not permitted"):
            SearchPayload(
                tenant_id="tenant-a",
                query_text="hello",
                user_id="user-1",
                injected="nope",
            )

    def test_query_memory_requires_tenant_id(self):
        with pytest.raises(ValidationError, match="tenant_id"):
            QueryMemoryPayload(content="hello")

    def test_episode_stats_requires_tenant_id(self):
        with pytest.raises(ValidationError, match="tenant_id"):
            GetEpisodeStatsPayload()

    def test_read_blackboard_rejects_unexpected_tenant_payload(self):
        with pytest.raises(ValidationError, match="Extra inputs are not permitted"):
            ReadBlackboardPayload(ids=["abc"], tenant_id="spoofed")
