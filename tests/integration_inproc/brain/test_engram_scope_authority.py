"""In-process authority regressions for scoped Engram reads."""

from __future__ import annotations

from pathlib import Path

import grpc
import pytest
from contextunity.brain.core.config.main import EngramsConfig
from contextunity.brain.core.exceptions import BrainValidationError
from contextunity.brain.storage.sqlite import SqliteBrainStore
from contextunity.core import ContextUnit, contextunit_pb2
from contextunity.core.engrams import EngramCommand, EngramQuery, EngramRecord
from contextunity.core.permissions import Permissions
from contextunity.core.search_cells import SearchScope

from services.brain.tests.engram_evidence_test_support import TENANT_ID, USER_ID, engram_command, source_cell
from tests.integration.brain.engram_test_support import engram_verified_subject
from tests.integration_inproc.brain.harness import BrainHarness

pytestmark = [pytest.mark.integration, pytest.mark.inproc]


def _exact(path: str) -> SearchScope:
    return SearchScope(mode="exact", path=path)


async def _curate(store: SqliteBrainStore, command: EngramCommand) -> EngramRecord:
    return await store.curate_engram(
        subject=engram_verified_subject(),
        tenant_id=TENANT_ID,
        user_id=USER_ID,
        project_id="platform",
        command=command,
    )


async def _current(store: SqliteBrainStore, record: EngramRecord) -> EngramRecord | None:
    return await store.get_engram(
        subject=engram_verified_subject(),
        tenant_id=TENANT_ID,
        user_id=USER_ID,
        project_id="platform",
        engram_id=str(record.engram_id),
    )


async def test_get_engram_required_scope_payload_hides_sibling_markdown() -> None:
    """The real RPC must reject an Engram outside the caller-provided scope."""
    async with BrainHarness(engrams=EngramsConfig(enabled=True)) as harness:
        source = await source_cell(harness.storage, scope_path="project.parent.child")
        async with harness.client(role="curator") as client:
            curated = await client.curate_engram(engram_command(source.cell_id, markdown="# scoped secret"))
        request = ContextUnit(
            payload={
                "engram_id": str(curated.engram_id),
                "scope": _exact("project.parent.sibling").model_dump(mode="json"),
            },
            provenance=["test:required-engram-scope"],
        )
        reader = harness.token(permissions=(Permissions.BRAIN_READ,))
        async with harness.stub() as stub:
            with pytest.raises(grpc.aio.AioRpcError) as denied:
                await stub.GetEngram(request.to_protobuf(contextunit_pb2), metadata=harness.metadata(reader))

    assert denied.value.code() is grpc.StatusCode.NOT_FOUND
    assert curated.markdown not in (denied.value.details() or "")


async def test_sqlite_query_limit_is_applied_after_scope_eligibility_filtering(tmp_path: Path) -> None:
    """A newer ineligible row cannot consume the caller's single result slot."""
    store = SqliteBrainStore(db_path=str(tmp_path / "scope-limit.sqlite3"), vector_dim=8)
    eligible = await source_cell(store, scope_path="project.parent.child")
    out_of_scope = await source_cell(store, scope_path="project.sibling")
    expected = await _curate(store, engram_command(eligible.cell_id, markdown="# eligible"))
    await _curate(store, engram_command(out_of_scope.cell_id, markdown="# denied"))

    records = await store.query_engrams(
        subject=engram_verified_subject(),
        tenant_id=TENANT_ID,
        user_id=USER_ID,
        project_id="platform",
        query=EngramQuery(limit=1, scope=_exact("project.parent.child")),
    )

    assert records == (expected,)


async def test_supersession_narrowing_persists_successor_and_readback(
    tmp_path: Path,
) -> None:
    """Parent-to-child supersession preserves the narrower successor as current."""
    store = SqliteBrainStore(db_path=str(tmp_path / "scope-supersession-narrow.sqlite3"), vector_dim=8)
    parent = await source_cell(store, scope_path="project.parent")
    child = await source_cell(store, scope_path="project.parent.child")
    original = await _curate(store, engram_command(parent.cell_id, markdown="# parent"))
    successor = await _curate(
        store,
        engram_command(child.cell_id, markdown="# child").model_copy(
            update={"previous_engram_id": original.engram_id, "expected_revision": original.revision}
        ),
    )

    assert successor.markdown == "# child"
    assert await _current(store, successor) == successor
    assert await _current(store, original) is None


async def test_supersession_widening_rejects_without_mutating_current_readback(
    tmp_path: Path,
) -> None:
    """Child-to-parent supersession is rejected and leaves the child current."""
    store = SqliteBrainStore(db_path=str(tmp_path / "scope-supersession-wide.sqlite3"), vector_dim=8)
    child = await source_cell(store, scope_path="project.parent.child")
    parent = await source_cell(store, scope_path="project.parent")
    original = await _curate(store, engram_command(child.cell_id, markdown="# child"))

    with pytest.raises(BrainValidationError, match="supersession cannot expand scope"):
        await _curate(
            store,
            engram_command(parent.cell_id, markdown="# parent").model_copy(
                update={"previous_engram_id": original.engram_id, "expected_revision": original.revision}
            ),
        )

    assert await _current(store, original) == original
