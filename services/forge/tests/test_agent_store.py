"""Tests for the Agent SQLite store."""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path

from contextunity.forge.store import AgentRecord, AgentStore


def test_upsert_and_get_all_fields(tmp_path: Path) -> None:
    """Test upsert and get round-trip with all fields."""
    db_path = tmp_path / "test.db"
    store = AgentStore(db_path)

    # Create a record with all fields set
    activity_time = datetime(2026, 6, 11, 12, 30, 45, tzinfo=timezone.utc)
    record = AgentRecord(
        agent_id="test-agent-1",
        agent_name="Test Agent",
        agent_type="webhook",
        status="active",
        permissions=["read", "write"],
        allowed_tools=["tool1", "tool2"],
        denied_tools=["tool3"],
        tenant_id="tenant-123",
        config={"key": "value", "nested": {"data": 42}},
        last_activity=activity_time,
        error_count=2,
        request_count=100,
    )

    # Upsert the record
    stored = store.upsert(record)

    # Verify all fields match
    assert stored.agent_id == "test-agent-1"
    assert stored.agent_name == "Test Agent"
    assert stored.agent_type == "webhook"
    assert stored.status == "active"
    assert stored.permissions == ["read", "write"]
    assert stored.allowed_tools == ["tool1", "tool2"]
    assert stored.denied_tools == ["tool3"]
    assert stored.tenant_id == "tenant-123"
    assert stored.config == {"key": "value", "nested": {"data": 42}}
    assert stored.last_activity == activity_time
    assert stored.error_count == 2
    assert stored.request_count == 100
    assert stored.created_at is not None
    assert stored.updated_at is not None

    # Fetch via get() and verify again
    fetched = store.get("test-agent-1")
    assert fetched is not None
    assert fetched.agent_id == "test-agent-1"
    assert fetched.permissions == ["read", "write"]
    assert fetched.allowed_tools == ["tool1", "tool2"]
    assert fetched.denied_tools == ["tool3"]
    assert fetched.tenant_id == "tenant-123"
    assert fetched.config == {"key": "value", "nested": {"data": 42}}
    assert fetched.last_activity == activity_time
    assert fetched.error_count == 2
    assert fetched.request_count == 100
    assert store.get("test-agent-1", tenant_id="other-tenant") is None

    store.close()


def test_upsert_preserves_created_at_but_updates_updated_at(
    tmp_path: Path,
) -> None:
    """Test that upsert preserves created_at but advances updated_at."""
    db_path = tmp_path / "test.db"
    store = AgentStore(db_path)

    record = AgentRecord(
        agent_id="agent-update-test",
        agent_name="Original Name",
        agent_type="webhook",
    )

    # First upsert
    stored1 = store.upsert(record)
    created_at_1 = stored1.created_at
    updated_at_1 = stored1.updated_at

    assert created_at_1 is not None
    assert updated_at_1 is not None

    # Second upsert with modified name
    record.agent_name = "Updated Name"
    stored2 = store.upsert(record)
    created_at_2 = stored2.created_at
    updated_at_2 = stored2.updated_at

    # created_at should be unchanged
    assert created_at_2 == created_at_1
    # updated_at should be different (later)
    assert updated_at_2 is not None
    assert updated_at_2 > updated_at_1
    assert stored2.agent_name == "Updated Name"

    store.close()


def test_list_filters_by_tenant_id(tmp_path: Path) -> None:
    """Test list filtering by tenant_id."""
    db_path = tmp_path / "test.db"
    store = AgentStore(db_path)

    # Create agents for different tenants
    store.upsert(
        AgentRecord(
            agent_id="agent-t1-1",
            agent_name="Agent T1-1",
            agent_type="webhook",
            tenant_id="tenant-1",
        )
    )
    store.upsert(
        AgentRecord(
            agent_id="agent-t1-2",
            agent_name="Agent T1-2",
            agent_type="webhook",
            tenant_id="tenant-1",
        )
    )
    store.upsert(
        AgentRecord(
            agent_id="agent-t2-1",
            agent_name="Agent T2-1",
            agent_type="webhook",
            tenant_id="tenant-2",
        )
    )

    # Filter by tenant-1
    results = store.list(tenant_id="tenant-1")
    assert [(record.agent_id, record.agent_name) for record in results] == [
        ("agent-t1-1", "Agent T1-1"),
        ("agent-t1-2", "Agent T1-2"),
    ]

    # Filter by tenant-2
    results = store.list(tenant_id="tenant-2")
    assert [(record.agent_id, record.agent_name) for record in results] == [
        ("agent-t2-1", "Agent T2-1"),
    ]

    store.close()


def test_list_filters_by_status(tmp_path: Path) -> None:
    """Test list filtering by status."""
    db_path = tmp_path / "test.db"
    store = AgentStore(db_path)

    # Create agents with different statuses
    store.upsert(
        AgentRecord(
            agent_id="agent-active",
            agent_name="Active Agent",
            agent_type="webhook",
            status="active",
        )
    )
    store.upsert(
        AgentRecord(
            agent_id="agent-paused",
            agent_name="Paused Agent",
            agent_type="webhook",
            status="paused",
        )
    )
    store.upsert(
        AgentRecord(
            agent_id="agent-error",
            agent_name="Error Agent",
            agent_type="webhook",
            status="error",
        )
    )

    # Filter by status
    active = store.list(status="active")
    assert len(active) == 1
    assert active[0].status == "active"

    paused = store.list(status="paused")
    assert len(paused) == 1
    assert paused[0].status == "paused"

    store.close()


def test_list_limit_and_offset(tmp_path: Path) -> None:
    """Test list with limit and offset."""
    db_path = tmp_path / "test.db"
    store = AgentStore(db_path)

    # Create 5 agents
    for i in range(5):
        store.upsert(
            AgentRecord(
                agent_id=f"agent-{i}",
                agent_name=f"Agent {i}",
                agent_type="webhook",
            )
        )

    # Test limit
    results = store.list(limit=2)
    assert [(record.agent_id, record.agent_name) for record in results] == [
        ("agent-0", "Agent 0"),
        ("agent-1", "Agent 1"),
    ]

    # Test offset
    results = store.list(limit=2, offset=2)
    assert [(record.agent_id, record.agent_name) for record in results] == [
        ("agent-2", "Agent 2"),
        ("agent-3", "Agent 3"),
    ]

    # Test limit + offset
    all_results = store.list()
    assert len(all_results) == 5

    store.close()


def test_list_orders_duplicate_tenant_and_name_by_agent_id_across_pages(
    tmp_path: Path,
) -> None:
    """List duplicate tenant/name records in stable agent-ID order across pages."""
    store = AgentStore(tmp_path / "test.db")

    for agent_id in ("agent-z", "agent-a", "agent-m"):
        store.upsert(
            AgentRecord(
                agent_id=agent_id,
                agent_name="Duplicate Agent",
                agent_type="webhook",
                tenant_id="tenant-duplicate",
            )
        )

    first_page = store.list(tenant_id="tenant-duplicate", limit=2)
    second_page = store.list(tenant_id="tenant-duplicate", limit=2, offset=2)

    assert [(record.agent_id, record.agent_name) for record in first_page] == [
        ("agent-a", "Duplicate Agent"),
        ("agent-m", "Duplicate Agent"),
    ]
    assert [(record.agent_id, record.agent_name) for record in second_page] == [
        ("agent-z", "Duplicate Agent"),
    ]

    store.close()


def test_count_matches_list_length(tmp_path: Path) -> None:
    """Test that count matches list length under same filters."""
    db_path = tmp_path / "test.db"
    store = AgentStore(db_path)

    # Create agents
    store.upsert(
        AgentRecord(
            agent_id="a1",
            agent_name="Agent 1",
            agent_type="webhook",
            tenant_id="t1",
            status="active",
        )
    )
    store.upsert(
        AgentRecord(
            agent_id="a2",
            agent_name="Agent 2",
            agent_type="webhook",
            tenant_id="t1",
            status="paused",
        )
    )
    store.upsert(
        AgentRecord(
            agent_id="a3",
            agent_name="Agent 3",
            agent_type="webhook",
            tenant_id="t2",
            status="active",
        )
    )

    # Test count with no filters
    assert store.count() == 3
    assert len(store.list()) == 3

    # Test count with tenant filter
    assert store.count(tenant_id="t1") == 2
    assert len(store.list(tenant_id="t1")) == 2

    # Test count with status filter
    assert store.count(status="active") == 2
    assert len(store.list(status="active")) == 2

    # Test count with both filters
    assert store.count(tenant_id="t1", status="active") == 1
    assert len(store.list(tenant_id="t1", status="active")) == 1

    store.close()


def test_delete_removes_row(tmp_path: Path) -> None:
    """Test delete removes the row."""
    db_path = tmp_path / "test.db"
    store = AgentStore(db_path)

    store.upsert(
        AgentRecord(
            agent_id="delete-me",
            agent_name="Will be deleted",
            agent_type="webhook",
        )
    )

    # Verify it exists
    assert store.get("delete-me") is not None

    # Delete it
    result = store.delete("delete-me")
    assert result is True

    # Verify it's gone
    assert store.get("delete-me") is None

    store.close()


def test_delete_returns_false_on_second_delete(tmp_path: Path) -> None:
    """Test delete returns False on non-existent row."""
    db_path = tmp_path / "test.db"
    store = AgentStore(db_path)

    store.upsert(
        AgentRecord(
            agent_id="delete-once",
            agent_name="Delete me once",
            agent_type="webhook",
        )
    )

    # First delete succeeds
    assert store.delete("delete-once") is True

    # Second delete fails
    assert store.delete("delete-once") is False

    store.close()


def test_tenants_returns_sorted_distinct_non_null(tmp_path: Path) -> None:
    """Test tenants() returns sorted distinct non-null tenant IDs."""
    db_path = tmp_path / "test.db"
    store = AgentStore(db_path)

    # Create agents with various tenants (including None)
    store.upsert(
        AgentRecord(
            agent_id="a1",
            agent_name="Agent 1",
            agent_type="webhook",
            tenant_id="zebra",
        )
    )
    store.upsert(
        AgentRecord(
            agent_id="a2",
            agent_name="Agent 2",
            agent_type="webhook",
            tenant_id="apple",
        )
    )
    store.upsert(
        AgentRecord(
            agent_id="a3",
            agent_name="Agent 3",
            agent_type="webhook",
            tenant_id="apple",  # duplicate
        )
    )
    store.upsert(
        AgentRecord(
            agent_id="a4",
            agent_name="Agent 4",
            agent_type="webhook",
            tenant_id=None,  # should not appear
        )
    )

    tenants = store.tenants()
    assert tenants == ["apple", "zebra"]
    assert store.tenants(tenant_id="apple") == ["apple"]

    store.close()


def test_default_record_values(tmp_path: Path) -> None:
    """Test new AgentRecord with minimal fields uses correct defaults."""
    db_path = tmp_path / "test.db"
    store = AgentStore(db_path)

    record = AgentRecord(
        agent_id="minimal",
        agent_name="Minimal Agent",
        agent_type="webhook",
    )

    # Verify defaults before store
    assert record.status == "active"
    assert record.permissions == []
    assert record.allowed_tools == []
    assert record.denied_tools == []
    assert record.tenant_id is None
    assert record.config == {}
    assert record.error_count == 0
    assert record.request_count == 0

    # Store and verify defaults persist
    stored = store.upsert(record)
    assert stored.status == "active"
    assert stored.permissions == []
    assert stored.allowed_tools == []
    assert stored.denied_tools == []
    assert stored.tenant_id is None
    assert stored.config == {}
    assert stored.error_count == 0
    assert stored.request_count == 0

    store.close()


def test_context_manager_support(tmp_path: Path) -> None:
    """Test that AgentStore works as a context manager."""
    db_path = tmp_path / "test.db"

    with AgentStore(db_path) as store:
        store.upsert(
            AgentRecord(
                agent_id="ctx-test",
                agent_name="Context Test",
                agent_type="webhook",
            )
        )
        fetched = store.get("ctx-test")
        assert fetched is not None
        assert fetched.agent_name == "Context Test"
