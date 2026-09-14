"""In-process authority regressions for scoped Engram reads."""

from __future__ import annotations

from collections.abc import Generator
from pathlib import Path

import grpc
import pytest
from contextunity.brain.core.config import BrainConfig, reset_core_config, set_core_config
from contextunity.brain.core.exceptions import BrainValidationError
from contextunity.brain.storage.sqlite import SqliteBrainStore
from contextunity.core import ContextUnit, brain_pb2_grpc, contextunit_pb2, create_grpc_metadata_with_token
from contextunity.core.engrams import EngramQuery
from contextunity.core.permissions import Permissions
from contextunity.core.search_cells import SearchScope
from contextunity.core.signing import HmacBackend

from tests.integration.brain.engram_test_support import (
    TENANT_ID,
    USER_ID,
    brain_client,
    brain_server,
    brain_service,
    engram_command,
    engram_verified_subject,
    source_cell,
)
from tests.integration.brain.engram_test_support import (
    build_test_token as make_test_token,
)
from tests.integration.brain.engram_test_support import (
    engram_config as make_engram_config,
)

pytestmark = [pytest.mark.integration, pytest.mark.inproc]


@pytest.fixture
def engram_config() -> Generator[BrainConfig, None, None]:
    config = make_engram_config()
    set_core_config(config)
    try:
        yield config
    finally:
        reset_core_config()


def _exact(path: str) -> SearchScope:
    return SearchScope(mode="exact", path=path)


@pytest.mark.asyncio
async def test_get_engram_required_scope_payload_hides_sibling_markdown(
    tmp_path: Path, engram_config: BrainConfig
) -> None:
    """The real RPC must reject an Engram outside the caller-provided scope."""
    store = SqliteBrainStore(db_path=str(tmp_path / "scope-sdk.sqlite3"), vector_dim=8)
    source = await source_cell(store, scope_path="project.parent.child")
    async with brain_server(brain_service(store), engram_config) as host:
        async with brain_client(
            host, Permissions.BRAIN_WRITE, Permissions.ADMIN_WRITE, Permissions.BRAIN_READ
        ) as client:
            curated = await client.curate_engram(engram_command(source.cell_id, markdown="# scoped secret"))
        channel = grpc.aio.insecure_channel(host)
        try:
            with pytest.raises(grpc.aio.AioRpcError) as denied:
                await brain_pb2_grpc.BrainServiceStub(channel).GetEngram(
                    ContextUnit(
                        payload={
                            "engram_id": str(curated.engram_id),
                            "scope": _exact("project.parent.sibling").model_dump(mode="json"),
                        },
                        provenance=["test:required-engram-scope"],
                    ).to_protobuf(contextunit_pb2),
                    metadata=create_grpc_metadata_with_token(
                        make_test_token(Permissions.BRAIN_READ),
                        backend=HmacBackend("platform", "engram-curation-inproc-secret"),
                    ),
                )
        finally:
            await channel.close()

    assert denied.value.code() is grpc.StatusCode.NOT_FOUND
    assert curated.markdown not in (denied.value.details() or "")


@pytest.mark.asyncio
async def test_sqlite_query_limit_is_applied_after_scope_eligibility_filtering(tmp_path: Path) -> None:
    """A newer ineligible row cannot consume the caller's single result slot."""
    store = SqliteBrainStore(db_path=str(tmp_path / "scope-limit.sqlite3"), vector_dim=8)
    eligible = await source_cell(store, scope_path="project.parent.child")
    out_of_scope = await source_cell(store, scope_path="project.sibling")
    expected = await store.curate_engram(
        subject=engram_verified_subject(),
        tenant_id=TENANT_ID,
        user_id=USER_ID,
        project_id="platform",
        command=engram_command(eligible.cell_id, markdown="# eligible"),
    )
    await store.curate_engram(
        subject=engram_verified_subject(),
        tenant_id=TENANT_ID,
        user_id=USER_ID,
        project_id="platform",
        command=engram_command(out_of_scope.cell_id, markdown="# denied"),
    )

    records = await store.query_engrams(
        subject=engram_verified_subject(),
        tenant_id=TENANT_ID,
        user_id=USER_ID,
        project_id="platform",
        query=EngramQuery(limit=1, scope=_exact("project.parent.child")),
    )

    assert records == (expected,)


@pytest.mark.asyncio
async def test_supersession_narrowing_persists_successor_and_readback(
    tmp_path: Path,
) -> None:
    """Parent-to-child supersession preserves the narrower successor as current."""
    store = SqliteBrainStore(db_path=str(tmp_path / "scope-supersession-narrow.sqlite3"), vector_dim=8)
    parent = await source_cell(store, scope_path="project.parent")
    child = await source_cell(store, scope_path="project.parent.child")
    original = await store.curate_engram(
        subject=engram_verified_subject(),
        tenant_id=TENANT_ID,
        user_id=USER_ID,
        project_id="platform",
        command=engram_command(parent.cell_id, markdown="# parent"),
    )
    successor = await store.curate_engram(
        subject=engram_verified_subject(),
        tenant_id=TENANT_ID,
        user_id=USER_ID,
        project_id="platform",
        command=engram_command(child.cell_id, markdown="# child").model_copy(
            update={"previous_engram_id": original.engram_id, "expected_revision": original.revision}
        ),
    )

    assert successor.markdown == "# child"
    assert (
        await store.get_engram(
            subject=engram_verified_subject(),
            tenant_id=TENANT_ID,
            user_id=USER_ID,
            project_id="platform",
            engram_id=str(successor.engram_id),
        )
        == successor
    )
    assert (
        await store.get_engram(
            subject=engram_verified_subject(),
            tenant_id=TENANT_ID,
            user_id=USER_ID,
            project_id="platform",
            engram_id=str(original.engram_id),
        )
        is None
    )


@pytest.mark.asyncio
async def test_supersession_widening_rejects_without_mutating_current_readback(
    tmp_path: Path,
) -> None:
    """Child-to-parent supersession is rejected and leaves the child current."""
    store = SqliteBrainStore(db_path=str(tmp_path / "scope-supersession-wide.sqlite3"), vector_dim=8)
    child = await source_cell(store, scope_path="project.parent.child")
    parent = await source_cell(store, scope_path="project.parent")
    original = await store.curate_engram(
        subject=engram_verified_subject(),
        tenant_id=TENANT_ID,
        user_id=USER_ID,
        project_id="platform",
        command=engram_command(child.cell_id, markdown="# child"),
    )

    with pytest.raises(BrainValidationError, match="supersession cannot expand scope"):
        await store.curate_engram(
            subject=engram_verified_subject(),
            tenant_id=TENANT_ID,
            user_id=USER_ID,
            project_id="platform",
            command=engram_command(parent.cell_id, markdown="# parent").model_copy(
                update={"previous_engram_id": original.engram_id, "expected_revision": original.revision}
            ),
        )

    assert (
        await store.get_engram(
            subject=engram_verified_subject(),
            tenant_id=TENANT_ID,
            user_id=USER_ID,
            project_id="platform",
            engram_id=str(original.engram_id),
        )
        == original
    )
