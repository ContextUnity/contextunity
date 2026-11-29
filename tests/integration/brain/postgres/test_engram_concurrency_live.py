"""Concurrent Engram commands through the real PostgreSQL persistence boundary."""

from __future__ import annotations

import asyncio
from collections.abc import AsyncGenerator
from uuid import uuid4

import pytest
import pytest_asyncio
from contextunity.brain.core.exceptions import BrainValidationError
from contextunity.brain.engrams.edge_evidence_receipts import EngramVerifiedSubject
from contextunity.brain.storage.postgres import PostgresBrainStore
from contextunity.brain.storage.postgres.store import engram_transitions
from contextunity.brain.storage.postgres.store._cell_edges_common import (
    acquire_engram_identity_lock,
)
from contextunity.brain.storage.postgres.store.helpers import PgConnection, fetch_all
from contextunity.core import ContextToken
from contextunity.core.authz.context import VerifiedAuthContext
from contextunity.core.cell_source import (
    CellSourceCommand,
    CellSourceRecord,
    CellSourceRef,
    CellSourceSubject,
    NormalizationProfile,
)
from contextunity.core.engrams import (
    ArchiveEngramInput,
    EngramCommand,
    EngramEvidenceUuidRef,
    EngramHistoryQuery,
    EngramKind,
    EngramQuery,
    EngramRecord,
)
from contextunity.core.permissions import Permissions
from contextunity.core.tokens import ProjectBound, TokenBuilder

from .support import migrated_postgres_store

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
        agent_id="engram-concurrency-postgres-live",
    )
    auth_context = VerifiedAuthContext.from_token(
        token, "engram-concurrency-postgres-live", project_binding=project, active_tenant=tenant_id
    )
    return EngramVerifiedSubject.from_auth_context(auth_context, tenant_id=tenant_id)


@pytest_asyncio.fixture
async def postgres_store(brain_test_dsn: str) -> AsyncGenerator[PostgresBrainStore]:
    """Use separate live connections; the default one-connection fixture serializes calls."""
    async with migrated_postgres_store(
        brain_test_dsn, f"engram_concurrency_{uuid4().hex}", pool_min_size=8, pool_max_size=8
    ) as store:
        yield store


async def _candidate(
    store: PostgresBrainStore, tenant: str, *, source_key: str = "engram-concurrency"
) -> EngramCommand:
    source = await store.apply_cell_source_command(
        command=CellSourceCommand(
            operation_id=uuid4(),
            subject=CellSourceSubject(tenant_id=tenant),
            expected_revision_id=None,
            source=CellSourceRef(
                source_key=source_key,
                source_uri=f"source://{source_key}",
                kind="knowledge",
            ),
            scope_path="project.engram",
            visibility="tenant",
            normalization_profile=NormalizationProfile(profile_id="knowledge", profile_version="1.0.0"),
            records=(
                CellSourceRecord(
                    record_key="source",
                    search_text="Canonical source for concurrent curation",
                    title="source.txt",
                    payload={"filename": "source.txt"},
                ),
            ),
        ),
        producer_source_type="manual",
    )
    snapshot = await store.read_immutable_source_revision(
        tenant_id=tenant, source_id=source.source_id, source_revision_id=source.revision_id
    )
    cell_id = snapshot.members[0].manifest_cell_id
    return EngramCommand(
        operation_id=uuid4(),
        markdown="# Concurrent curation",
        kind=EngramKind.TOPOLOGY,
        linked_cell_ids=(cell_id,),
        evidence_refs=(EngramEvidenceUuidRef(kind="brain_cell", id=cell_id),),
        submitted_confidence=0.8,
    )


async def _curate(store: PostgresBrainStore, tenant: str, command: EngramCommand) -> EngramRecord:
    return await store.curate_engram(
        subject=_subject(tenant, "operator", "project"),
        tenant_id=tenant,
        user_id="operator",
        project_id="project",
        command=command,
    )


async def _attempt(
    store: PostgresBrainStore, tenant: str, command: EngramCommand
) -> EngramRecord | BrainValidationError:
    try:
        return await _curate(store, tenant, command)
    except BrainValidationError as error:
        return error


async def _archive_attempt(
    store: PostgresBrainStore, tenant: str, command: ArchiveEngramInput
) -> EngramRecord | BrainValidationError:
    try:
        return await store.archive_engram(tenant_id=tenant, user_id="operator", project_id="project", command=command)
    except BrainValidationError as error:
        return error


async def _engram_counts(store: PostgresBrainStore, *, tenant_id: str) -> tuple[int, int, int, int, int, int]:
    async with await store.tenant_connection(tenant_id) as connection:
        rows = await fetch_all(
            connection,
            """
            SELECT
                (SELECT COUNT(*)::integer FROM engrams WHERE tenant_id = %(tenant_id)s) AS engrams,
                (SELECT COUNT(*)::integer FROM engram_revisions WHERE tenant_id = %(tenant_id)s) AS revisions,
                (SELECT COUNT(*)::integer FROM engram_links WHERE tenant_id = %(tenant_id)s) AS links,
                (SELECT COUNT(*)::integer FROM engram_evidence WHERE tenant_id = %(tenant_id)s) AS evidence,
                (SELECT COUNT(*)::integer FROM engram_dependencies WHERE tenant_id = %(tenant_id)s) AS dependencies,
                (SELECT COUNT(*)::integer FROM engram_replays WHERE tenant_id = %(tenant_id)s) AS replays
            """,
            {"tenant_id": tenant_id},
        )
    assert len(rows) == 1
    row = rows[0]
    engrams = row.get("engrams")
    revisions = row.get("revisions")
    links = row.get("links")
    evidence = row.get("evidence")
    dependencies = row.get("dependencies")
    replays = row.get("replays")
    assert isinstance(engrams, int)
    assert isinstance(revisions, int)
    assert isinstance(links, int)
    assert isinstance(evidence, int)
    assert isinstance(dependencies, int)
    assert isinstance(replays, int)
    return engrams, revisions, links, evidence, dependencies, replays


@pytest.mark.asyncio
async def test_concurrent_identical_engram_operation_replays_one_record(
    postgres_store: PostgresBrainStore,
) -> None:
    tenant = f"engram-replay-{uuid4().hex}"
    command = await _candidate(postgres_store, tenant)
    records = await asyncio.gather(*(_curate(postgres_store, tenant, command) for _ in range(8)))
    assert all(record == records[0] for record in records)
    assert await postgres_store.query_engrams(
        subject=_subject(tenant, "operator", "project"),
        tenant_id=tenant,
        user_id="operator",
        project_id="project",
        query=EngramQuery(),
    ) == (records[0],)


@pytest.mark.asyncio
async def test_concurrent_different_operations_commit_one_active_engram(
    postgres_store: PostgresBrainStore,
) -> None:
    tenant = f"engram-dedup-{uuid4().hex}"
    command = await _candidate(postgres_store, tenant)
    results = await asyncio.gather(
        *(_attempt(postgres_store, tenant, command.model_copy(update={"operation_id": uuid4()})) for _ in range(8))
    )
    accepted = [result for result in results if isinstance(result, EngramRecord)]
    rejected = [result for result in results if isinstance(result, BrainValidationError)]
    assert len(accepted) == 1
    assert len(rejected) == 7
    assert await postgres_store.query_engrams(
        subject=_subject(tenant, "operator", "project"),
        tenant_id=tenant,
        user_id="operator",
        project_id="project",
        query=EngramQuery(),
    ) == (accepted[0],)


@pytest.mark.asyncio
async def test_concurrent_different_evidence_for_one_content_hash_commits_one_active_engram(
    postgres_store: PostgresBrainStore,
) -> None:
    tenant = f"engram-content-race-{uuid4().hex}"
    first = await _candidate(postgres_store, tenant, source_key="engram-content-race-a")
    second = await _candidate(postgres_store, tenant, source_key="engram-content-race-b")
    results = await asyncio.gather(
        _attempt(postgres_store, tenant, first),
        _attempt(postgres_store, tenant, second),
    )
    accepted = [result for result in results if isinstance(result, EngramRecord)]
    rejected = [result for result in results if isinstance(result, BrainValidationError)]
    assert len(accepted) == len(rejected) == 1
    assert await postgres_store.query_engrams(
        subject=_subject(tenant, "operator", "project"),
        tenant_id=tenant,
        user_id="operator",
        project_id="project",
        query=EngramQuery(),
    ) == (accepted[0],)


@pytest.mark.asyncio
async def test_concurrent_conflicting_operation_is_typed_and_nonmutating(
    postgres_store: PostgresBrainStore,
) -> None:
    tenant = f"engram-conflict-{uuid4().hex}"
    command = await _candidate(postgres_store, tenant)
    results = await asyncio.gather(
        _attempt(postgres_store, tenant, command),
        _attempt(postgres_store, tenant, command.model_copy(update={"markdown": "# Conflicting body"})),
    )
    accepted = [result for result in results if isinstance(result, EngramRecord)]
    rejected = [result for result in results if isinstance(result, BrainValidationError)]
    assert len(accepted) == len(rejected) == 1
    assert await postgres_store.query_engrams(
        subject=_subject(tenant, "operator", "project"),
        tenant_id=tenant,
        user_id="operator",
        project_id="project",
        query=EngramQuery(),
    ) == (accepted[0],)


@pytest.mark.asyncio
async def test_replay_oracle_is_bound_to_exact_actor_and_project(
    postgres_store: PostgresBrainStore,
) -> None:
    tenant = f"engram-replay-owner-{uuid4().hex}"
    command = await _candidate(postgres_store, tenant)
    created = await _curate(postgres_store, tenant, command)
    counts = await _engram_counts(postgres_store, tenant_id=tenant)

    for peer_user, peer_project in (("peer", "project"), ("operator", "peer-project")):
        for replay in (command, command.model_copy(update={"markdown": "# Changed"})):
            with pytest.raises(BrainValidationError, match="accepted Engram replay is unavailable"):
                await postgres_store.curate_engram(
                    subject=_subject(tenant, peer_user, peer_project),
                    tenant_id=tenant,
                    user_id=peer_user,
                    project_id=peer_project,
                    command=replay,
                )
            assert await _engram_counts(postgres_store, tenant_id=tenant) == counts

    assert await _curate(postgres_store, tenant, command) == created
    with pytest.raises(BrainValidationError, match="different request"):
        await _curate(postgres_store, tenant, command.model_copy(update={"markdown": "# Changed"}))
    assert await _engram_counts(postgres_store, tenant_id=tenant) == counts


@pytest.mark.asyncio
async def test_engram_correction_requires_cas_but_distinct_subject_is_independent(
    postgres_store: PostgresBrainStore,
) -> None:
    tenant = f"engram-correction-{uuid4().hex}"
    command = await _candidate(postgres_store, tenant)
    original = await _curate(postgres_store, tenant, command)
    correction = command.model_copy(update={"operation_id": uuid4(), "markdown": "# Corrected"})
    with pytest.raises(BrainValidationError):
        await _curate(postgres_store, tenant, correction)
    other = await postgres_store.curate_engram(
        subject=_subject(tenant, "another-operator", "another-project"),
        tenant_id=tenant,
        user_id="another-operator",
        project_id="another-project",
        command=command.model_copy(update={"operation_id": uuid4()}),
    )
    assert other.engram_id != original.engram_id
    replacement = await _curate(
        postgres_store,
        tenant,
        correction.model_copy(
            update={"previous_engram_id": original.engram_id, "expected_revision": original.revision}
        ),
    )
    assert replacement.engram_id != original.engram_id
    assert (
        await postgres_store.get_engram(
            subject=_subject(tenant, "operator", "project"),
            tenant_id=tenant,
            user_id="operator",
            project_id="project",
            engram_id=str(original.engram_id),
        )
        is None
    )


@pytest.mark.asyncio
async def test_concurrent_supersession_commits_one_old_transition_and_successor_link(
    postgres_store: PostgresBrainStore,
) -> None:
    tenant = f"engram-supersession-{uuid4().hex}"
    command = await _candidate(postgres_store, tenant)
    original = await _curate(postgres_store, tenant, command)
    corrections = tuple(
        command.model_copy(
            update={
                "operation_id": uuid4(),
                "markdown": f"# Corrected {index}",
                "previous_engram_id": original.engram_id,
                "expected_revision": original.revision,
            }
        )
        for index in range(8)
    )
    results = await asyncio.gather(*(_attempt(postgres_store, tenant, correction) for correction in corrections))
    accepted = [result for result in results if isinstance(result, EngramRecord)]
    rejected = [result for result in results if isinstance(result, BrainValidationError)]

    assert len(accepted) == 1
    assert len(rejected) == 7
    history = await postgres_store.get_engram_history(
        subject=_subject(tenant, "operator", "project"),
        tenant_id=tenant,
        user_id="operator",
        project_id="project",
        engram_id=str(original.engram_id),
        query=EngramHistoryQuery(),
    )
    assert [(entry.transition, entry.aggregate_revision) for entry in history] == [
        ("create", 1),
        ("supersede", 2),
    ]
    assert history[1].successor_engram_id == accepted[0].engram_id
    async with await postgres_store.tenant_connection(tenant, "operator") as connection:
        rows = await fetch_all(
            connection,
            """SELECT aggregate_revision, lifecycle, eligibility FROM engrams
               WHERE tenant_id = %(tenant_id)s AND engram_id::text = %(engram_id)s""",
            {"tenant_id": tenant, "engram_id": str(original.engram_id)},
        )
    assert rows == [{"aggregate_revision": 2, "lifecycle": "superseded", "eligibility": "provisional"}]


@pytest.mark.asyncio
async def test_archive_commit_blocks_synchronized_recuration_of_unchanged_evidence(
    postgres_store: PostgresBrainStore, monkeypatch: pytest.MonkeyPatch
) -> None:
    tenant = f"engram-archive-curation-{uuid4().hex}"
    command = await _candidate(postgres_store, tenant)
    original = await _curate(postgres_store, tenant, command)
    archive_holds_identity = asyncio.Event()
    curation_attempts_identity = asyncio.Event()
    release_archive = asyncio.Event()

    async def archive_identity_lock(
        conn: PgConnection, *, tenant_id: str, user_id: str, project_id: str, source_hash: str
    ) -> None:
        await acquire_engram_identity_lock(
            conn, tenant_id=tenant_id, user_id=user_id, project_id=project_id, source_hash=source_hash
        )
        archive_holds_identity.set()
        await release_archive.wait()

    async def curation_identity_lock(
        conn: PgConnection,
        *,
        tenant_id: str,
        user_id: str | None,
        project_id: str,
        source_hash: str,
        owner_kind: str | None = None,
        owner_id: str | None = None,
    ) -> None:
        curation_attempts_identity.set()
        await acquire_engram_identity_lock(
            conn,
            tenant_id=tenant_id,
            user_id=user_id,
            project_id=project_id,
            source_hash=source_hash,
            owner_kind=owner_kind,
            owner_id=owner_id,
        )

    monkeypatch.setattr(engram_transitions, "acquire_engram_identity_lock", archive_identity_lock)
    from contextunity.brain.storage.postgres.store import engrams

    monkeypatch.setattr(engrams, "acquire_engram_identity_lock", curation_identity_lock)
    archive_task = asyncio.create_task(
        _archive_attempt(
            postgres_store,
            tenant,
            ArchiveEngramInput(operation_id=uuid4(), engram_id=original.engram_id, expected_revision=original.revision),
        )
    )
    await asyncio.wait_for(archive_holds_identity.wait(), timeout=10)
    curation_task = asyncio.create_task(
        _attempt(postgres_store, tenant, command.model_copy(update={"operation_id": uuid4()}))
    )
    await asyncio.wait_for(curation_attempts_identity.wait(), timeout=10)
    release_archive.set()
    archived, recuration = await asyncio.wait_for(asyncio.gather(archive_task, curation_task), timeout=10)

    assert isinstance(archived, EngramRecord)
    assert archived.materialization_state.value == "archived"
    assert isinstance(recuration, BrainValidationError)
    assert "archived canonical evidence" in str(recuration)
    assert (
        await postgres_store.query_engrams(
            subject=_subject(tenant, "operator", "project"),
            tenant_id=tenant,
            user_id="operator",
            project_id="project",
            query=EngramQuery(),
        )
        == ()
    )
    assert (await _engram_counts(postgres_store, tenant_id=tenant))[0] == 1


@pytest.mark.asyncio
async def test_archive_and_supersession_have_one_coherent_serial_outcome(
    postgres_store: PostgresBrainStore,
) -> None:
    tenant = f"engram-archive-supersession-{uuid4().hex}"
    command = await _candidate(postgres_store, tenant)
    original = await _curate(postgres_store, tenant, command)
    archive = ArchiveEngramInput(
        operation_id=uuid4(), engram_id=original.engram_id, expected_revision=original.revision
    )
    correction = command.model_copy(
        update={
            "operation_id": uuid4(),
            "markdown": "# Concurrent correction",
            "previous_engram_id": original.engram_id,
            "expected_revision": original.revision,
        }
    )
    archive_result, supersession_result = await asyncio.wait_for(
        asyncio.gather(
            _archive_attempt(postgres_store, tenant, archive),
            _attempt(postgres_store, tenant, correction),
        ),
        timeout=10,
    )

    accepted = [result for result in (archive_result, supersession_result) if isinstance(result, EngramRecord)]
    rejected = [result for result in (archive_result, supersession_result) if isinstance(result, BrainValidationError)]
    assert len(accepted) == len(rejected) == 1
    history = await postgres_store.get_engram_history(
        subject=_subject(tenant, "operator", "project"),
        tenant_id=tenant,
        user_id="operator",
        project_id="project",
        engram_id=str(original.engram_id),
        query=EngramHistoryQuery(),
    )
    transitions = [(entry.transition, entry.aggregate_revision) for entry in history]
    assert transitions in ([("create", 1), ("archive", 2)], [("create", 1), ("supersede", 2)])
    if transitions[-1][0] == "archive":
        assert (
            await postgres_store.query_engrams(
                subject=_subject(tenant, "operator", "project"),
                tenant_id=tenant,
                user_id="operator",
                project_id="project",
                query=EngramQuery(),
            )
            == ()
        )
    else:
        assert history[-1].successor_engram_id == accepted[0].engram_id


@pytest.mark.asyncio
async def test_postgres_curation_rejects_mismatched_verified_subject_for_new_and_replay(
    postgres_store: PostgresBrainStore,
) -> None:
    tenant = f"engram-subject-{uuid4().hex}"
    command = await _candidate(postgres_store, tenant)
    subject = _subject(tenant, "operator", "project")
    await postgres_store.curate_engram(
        subject=subject, tenant_id=tenant, user_id="operator", project_id="project", command=command
    )
    before = await _engram_counts(postgres_store, tenant_id=tenant)
    mismatch = _subject(tenant, "other", "project")

    for candidate in (command, command.model_copy(update={"operation_id": uuid4()})):
        with pytest.raises(BrainValidationError, match="verified subject"):
            await postgres_store.curate_engram(
                subject=mismatch,
                tenant_id=tenant,
                user_id="operator",
                project_id="project",
                command=candidate,
            )
        assert await _engram_counts(postgres_store, tenant_id=tenant) == before
