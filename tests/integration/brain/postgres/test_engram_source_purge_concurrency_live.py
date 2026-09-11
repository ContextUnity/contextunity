"""Live PostgreSQL source-purge serialization proof."""

from __future__ import annotations

import asyncio
from uuid import uuid4

import pytest
from contextunity.brain.core.config import reset_core_config, set_core_config
from contextunity.brain.core.config.main import BrainConfig, SourceLifecycleConfig
from contextunity.brain.core.exceptions import BrainValidationError
from contextunity.brain.engrams.edge_evidence_receipts import EngramVerifiedSubject
from contextunity.brain.source_lifecycle import SourceLifecycleUseCase
from contextunity.brain.storage.postgres import PostgresBrainStore
from contextunity.brain.storage.postgres.store.helpers import PgConnection, fetch_all
from contextunity.core import ContextToken
from contextunity.core.authz.context import VerifiedAuthContext
from contextunity.core.cell_source import CellSourceSubject, DeleteCellSourceCommand
from contextunity.core.engrams import ArchiveEngramInput, EngramQuery, EngramRecord
from contextunity.core.permissions import Permissions
from contextunity.core.tokens import ProjectBound, TokenBuilder

from services.brain.tests.engram_source_purge_support import AllowPurge
from services.brain.tests.engram_source_purge_support import advance_source as advance_source_for_concurrency
from services.brain.tests.engram_source_purge_support import apply_source as apply_source_for_concurrency
from services.brain.tests.engram_source_purge_support import command as command_for_concurrency
from services.brain.tests.engram_source_purge_support import (
    postgres_engram_counts as engram_counts_for_concurrency,
)
from services.brain.tests.engram_source_purge_support import purge as purge_for_concurrency

pytestmark = [pytest.mark.integration, pytest.mark.integration_live]


def _subject(tenant_id: str, user_id: str, project_id: str) -> EngramVerifiedSubject:
    project = ProjectBound(project_id)
    token: ContextToken = TokenBuilder().mint_root(
        user_ctx={},
        permissions=(Permissions.BRAIN_WRITE,),
        ttl_s=60,
        project_binding=project,
        allowed_tenants=(tenant_id,),
        user_id=user_id,
        agent_id="engram-purge-concurrency-postgres-live",
    )
    auth_context = VerifiedAuthContext.from_token(
        token, "engram-purge-concurrency-postgres-live", project_binding=project, active_tenant=tenant_id
    )
    return EngramVerifiedSubject.from_auth_context(auth_context, tenant_id=tenant_id)


async def _transition_race_dependency_total(store: PostgresBrainStore, *, tenant_id: str, source_key: str) -> int:
    async with await store.tenant_connection(tenant_id) as connection:
        rows = await fetch_all(
            connection,
            """
            SELECT
              (SELECT COUNT(*)::integer FROM cells WHERE tenant_id = %(tenant_id)s AND source_id = (
                  SELECT source_id FROM cell_sources WHERE tenant_id = %(tenant_id)s AND source_key = %(source_key)s
              )) +
              (SELECT COUNT(*)::integer FROM cell_source_revision_cells WHERE tenant_id = %(tenant_id)s AND source_id = (
                  SELECT source_id FROM cell_sources WHERE tenant_id = %(tenant_id)s AND source_key = %(source_key)s
              )) +
              (SELECT COUNT(*)::integer FROM cell_source_revisions WHERE tenant_id = %(tenant_id)s AND source_id = (
                  SELECT source_id FROM cell_sources WHERE tenant_id = %(tenant_id)s AND source_key = %(source_key)s
              )) +
              2 * (
                (SELECT COUNT(*)::integer FROM engrams WHERE tenant_id = %(tenant_id)s) +
                (SELECT COUNT(*)::integer FROM engram_revisions WHERE tenant_id = %(tenant_id)s) +
                (SELECT COUNT(*)::integer FROM engram_links WHERE tenant_id = %(tenant_id)s) +
                (SELECT COUNT(*)::integer FROM engram_evidence WHERE tenant_id = %(tenant_id)s) +
                (SELECT COUNT(*)::integer FROM engram_dependencies WHERE tenant_id = %(tenant_id)s) +
                (SELECT COUNT(*)::integer FROM engram_replays WHERE tenant_id = %(tenant_id)s) +
                (SELECT COUNT(*)::integer FROM engram_transitions WHERE tenant_id = %(tenant_id)s)
              ) AS total
            """,
            {"tenant_id": tenant_id, "source_key": source_key},
        )
    assert rows == [{"total": 15}]
    return 15


async def _observe_advisory_waiters(holder: PgConnection, *, lock_keys: frozenset[str], expected: int) -> None:
    """Observe real blocked contenders from the transaction holding the production lock."""
    observed_counts: set[int] = set()
    for _ in range(20):
        rows = await fetch_all(
            holder,
            """
            WITH expected_locks AS (
                SELECT hashtextextended(lock_key, 0) AS lock_key
                FROM unnest(%(lock_keys)s::text[]) AS lock_key
            )
            SELECT COUNT(*)::integer AS count
            FROM pg_locks AS locks
            JOIN expected_locks
              ON (((locks.classid::bigint << 32) | locks.objid::bigint)::bit(64)
                  = expected_locks.lock_key::bit(64))
            WHERE locks.locktype = 'advisory' AND NOT locks.granted AND locks.objsubid = 1
            """,
            {"lock_keys": sorted(lock_keys)},
        )
        count = rows[0].get("count") if len(rows) == 1 else None
        if isinstance(count, int):
            observed_counts.add(count)
        if rows == [{"count": expected}]:
            return
        await asyncio.sleep(0.05)
    raise AssertionError(f"expected {expected} real advisory-lock waiters; observed {sorted(observed_counts)}")


async def _hold_advisory_locks(holder: PgConnection, lock_keys: frozenset[str]) -> None:
    """Hold the exact production advisory-lock keys without calling a private helper."""
    await holder.execute(
        """
        SELECT pg_advisory_xact_lock(hashtextextended(lock_key, 0))
        FROM unnest(%(lock_keys)s::text[]) AS lock_key
        """,
        {"lock_keys": sorted(lock_keys)},
    )


async def _cancel_and_drain(*tasks: asyncio.Task[object] | None) -> None:
    """Cancel every contender and await it so no blocked connection survives the test."""
    for task in tasks:
        if task is not None and not task.done():
            task.cancel()
    await asyncio.gather(*(task for task in tasks if task is not None), return_exceptions=True)
    assert all(task is None or task.done() for task in tasks)


@pytest.mark.asyncio
async def test_purge_and_supersession_serialize_the_same_doomed_aggregate(
    concurrent_postgres_store: PostgresBrainStore,
) -> None:
    postgres_store = concurrent_postgres_store
    tenant_id = f"engram-source-purge-supersession-race-{uuid4().hex}"
    source, revision_id, cell_id = await apply_source_for_concurrency(
        postgres_store, tenant_id=tenant_id, source_key="supersession-race"
    )
    original = await postgres_store.curate_engram(
        subject=_subject(tenant_id, "operator", "project"),
        tenant_id=tenant_id,
        user_id="operator",
        project_id="project",
        command=command_for_concurrency(cell_id=cell_id),
    )
    aggregate_lock = f"engram-aggregate:{tenant_id}:{original.engram_id}"
    supersession_started = asyncio.Event()

    async def supersede() -> EngramRecord | BrainValidationError:
        supersession_started.set()
        try:
            return await postgres_store.curate_engram(
                subject=_subject(tenant_id, "operator", "project"),
                tenant_id=tenant_id,
                user_id="operator",
                project_id="project",
                command=command_for_concurrency(
                    cell_id=cell_id,
                    previous=original.engram_id,
                    revision=original.revision,
                    markdown="# Superseding purge-bound Engram\n",
                ),
            )
        except BrainValidationError as error:
            return error

    purge_task: asyncio.Task[None] | None = None
    supersession_task: asyncio.Task[EngramRecord | BrainValidationError] | None = None
    try:
        async with await postgres_store.tenant_connection(tenant_id, "operator") as holder:
            await _hold_advisory_locks(holder, frozenset({aggregate_lock}))
            purge_task = asyncio.create_task(
                purge_for_concurrency(
                    postgres_store,
                    tenant_id=tenant_id,
                    source=source,
                    revision_id=revision_id,
                    max_dependency_rows=50_000,
                )
            )
            await _observe_advisory_waiters(holder, lock_keys=frozenset({aggregate_lock}), expected=1)
            supersession_task = asyncio.create_task(supersede())
            await asyncio.wait_for(supersession_started.wait(), timeout=1)
            with pytest.raises(TimeoutError):
                await asyncio.wait_for(asyncio.shield(supersession_task), timeout=0.2)
        await asyncio.wait_for(purge_task, timeout=5)
        result = await asyncio.wait_for(supersession_task, timeout=5)
    finally:
        await _cancel_and_drain(purge_task, supersession_task)
    assert isinstance(result, BrainValidationError)
    assert await engram_counts_for_concurrency(postgres_store, tenant_id) == (0, 0, 0, 0, 0, 0, 0)
    async with await postgres_store.tenant_connection(tenant_id) as connection:
        rows = await fetch_all(
            connection,
            "SELECT COUNT(*)::integer AS count FROM engram_transitions WHERE tenant_id = %(tenant_id)s",
            {"tenant_id": tenant_id},
        )
    assert rows == [{"count": 0}]


@pytest.mark.asyncio
async def test_purge_and_terminal_transition_serialize_the_doomed_aggregate(
    concurrent_postgres_store: PostgresBrainStore,
) -> None:
    postgres_store = concurrent_postgres_store
    tenant_id = f"engram-purge-transition-race-{uuid4().hex}"
    source, revision_id, cell_id = await apply_source_for_concurrency(
        postgres_store, tenant_id=tenant_id, source_key="transition-race"
    )
    created = await postgres_store.curate_engram(
        subject=_subject(tenant_id, "operator", "project"),
        tenant_id=tenant_id,
        user_id="operator",
        project_id="project",
        command=command_for_concurrency(cell_id=cell_id),
    )
    baseline_dependency_total = await _transition_race_dependency_total(
        postgres_store, tenant_id=tenant_id, source_key=source.source_key
    )
    aggregate_lock = f"engram-aggregate:{tenant_id}:{created.engram_id}"
    purge_started = asyncio.Event()

    async def purge_attempt() -> str:
        purge_started.set()
        set_core_config(
            BrainConfig(
                source_lifecycle=SourceLifecycleConfig(
                    purge_enabled=True, max_dependency_rows=baseline_dependency_total
                )
            )
        )
        try:
            result = await SourceLifecycleUseCase(postgres_store, purge_policy=AllowPurge()).delete(
                command=DeleteCellSourceCommand(
                    operation_id=uuid4(),
                    subject=CellSourceSubject(tenant_id=tenant_id),
                    source=source,
                    scope_path=f"purge.engrams.{source.source_key.replace('-', '_')}",
                    expected_revision_id=revision_id,
                    purge=True,
                ),
                producer_source_type="manual",
            )
            return result.outcome
        except BrainValidationError as exc:
            return str(exc)
        finally:
            reset_core_config()

    purge_task: asyncio.Task[str] | None = None
    transition_task: asyncio.Task[EngramRecord] | None = None
    try:
        async with await postgres_store.tenant_connection(tenant_id, "operator") as holder:
            await _hold_advisory_locks(holder, frozenset({aggregate_lock}))
            transition_task = asyncio.create_task(
                postgres_store.archive_engram(
                    tenant_id=tenant_id,
                    user_id="operator",
                    project_id="project",
                    command=ArchiveEngramInput(
                        operation_id=uuid4(), engram_id=created.engram_id, expected_revision=created.revision
                    ),
                )
            )
            await _observe_advisory_waiters(holder, lock_keys=frozenset({aggregate_lock}), expected=1)
            purge_task = asyncio.create_task(purge_attempt())
            await asyncio.wait_for(purge_started.wait(), timeout=1)
            await _observe_advisory_waiters(holder, lock_keys=frozenset({aggregate_lock}), expected=2)
        transition_outcome = await asyncio.wait_for(transition_task, timeout=5)
        purge_outcome = await asyncio.wait_for(purge_task, timeout=5)
    finally:
        await _cancel_and_drain(purge_task, transition_task)

    assert purge_outcome == "Source purge exceeds the configured dependency bound"
    assert transition_outcome.materialization_state.value == "archived"
    assert await engram_counts_for_concurrency(postgres_store, tenant_id) == (1, 1, 1, 1, 1, 1, 1)


@pytest.mark.asyncio
@pytest.mark.parametrize("mutation", ("revision", "delete"))
async def test_curation_serializes_with_source_mutation_and_never_leaves_stale_markdown(
    concurrent_postgres_store: PostgresBrainStore, mutation: str
) -> None:
    """The public curation and source mutation seams share the canonical source lock."""
    postgres_store = concurrent_postgres_store
    tenant_id = f"engram-source-curation-race-{mutation}-{uuid4().hex}"
    source, revision_id, cell_id = await apply_source_for_concurrency(
        postgres_store, tenant_id=tenant_id, source_key=f"curation-{mutation}"
    )

    async def curate() -> EngramRecord | BrainValidationError:
        try:
            return await postgres_store.curate_engram(
                subject=_subject(tenant_id, "operator", "project"),
                tenant_id=tenant_id,
                user_id="operator",
                project_id="project",
                command=command_for_concurrency(cell_id=cell_id, markdown="# Source lock race\n"),
            )
        except BrainValidationError as error:
            return error

    async def mutate() -> object:
        if mutation == "revision":
            return await advance_source_for_concurrency(
                postgres_store,
                tenant_id=tenant_id,
                source=source,
                revision_id=revision_id,
            )
        return await SourceLifecycleUseCase(postgres_store, purge_policy=AllowPurge()).delete(
            command=DeleteCellSourceCommand(
                operation_id=uuid4(),
                subject=CellSourceSubject(tenant_id=tenant_id),
                source=source,
                scope_path=f"purge.engrams.{source.source_key.replace('-', '_')}",
                expected_revision_id=revision_id,
                purge=False,
            ),
            producer_source_type="manual",
        )

    curation_task: asyncio.Task[EngramRecord | BrainValidationError] | None = None
    mutation_task: asyncio.Task[object] | None = None
    try:
        async with await postgres_store.tenant_connection(tenant_id, "operator") as holder:
            held_rows = await fetch_all(
                holder,
                "SELECT source_id FROM cell_sources WHERE tenant_id = %(tenant_id)s "
                "AND source_key = %(source_key)s FOR UPDATE",
                {"tenant_id": tenant_id, "source_key": source.source_key},
            )
            assert len(held_rows) == 1
            curation_task = asyncio.create_task(curate())
            with pytest.raises(TimeoutError):
                await asyncio.wait_for(asyncio.shield(curation_task), timeout=0.2)
            mutation_task = asyncio.create_task(mutate())
            with pytest.raises(TimeoutError):
                await asyncio.wait_for(asyncio.shield(mutation_task), timeout=0.2)
        curation = await asyncio.wait_for(curation_task, timeout=5)
        await asyncio.wait_for(mutation_task, timeout=5)
    finally:
        await _cancel_and_drain(curation_task, mutation_task)

    assert isinstance(curation, (EngramRecord, BrainValidationError))
    assert (
        await postgres_store.query_engrams(
            subject=_subject(tenant_id, "operator", "project"),
            tenant_id=tenant_id,
            user_id="operator",
            project_id="project",
            query=EngramQuery(),
        )
        == ()
    )
