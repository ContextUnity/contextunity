from __future__ import annotations

import json

import pytest
from contextunity.cli.commands.docs import docs_app
from typer.testing import CliRunner


def test_docs_cli_exposes_exactly_four_job_commands() -> None:
    assert {command.name for command in docs_app.registered_commands} == {
        "refresh",
        "delete",
        "rename",
        "status",
    }


def test_no_argument_refresh_submits_bounded_full_sweep(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.cli.local import forge_document_jobs

    captured: dict[str, object] = {}

    def enqueue_refresh(**kwargs: object) -> dict[str, object]:
        captured.update(kwargs)
        return {"job_id": "11111111-1111-4111-8111-111111111111", "status": "queued"}

    monkeypatch.setattr(forge_document_jobs, "enqueue_refresh", enqueue_refresh)

    result = CliRunner().invoke(docs_app, ["refresh"])

    assert result.exit_code == 0
    assert json.loads(result.stdout) == {
        "job_id": "11111111-1111-4111-8111-111111111111",
        "status": "queued",
    }
    assert captured == {
        "paths": None,
        "deleted_source_paths": None,
        "service": None,
        "force": False,
    }


def test_submit_unavailable_is_one_stderr_object_and_exit_one(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.cli.local import forge_document_jobs

    monkeypatch.setattr(
        forge_document_jobs,
        "enqueue_delete",
        lambda _paths: {
            "job_id": None,
            "status": "unavailable",
            "error": "forge_runtime_unavailable",
        },
    )

    result = CliRunner().invoke(docs_app, ["delete", "--source-path", "docs/old.md"])

    assert result.exit_code == 1
    assert result.stdout == ""
    assert json.loads(result.stderr) == {
        "job_id": None,
        "status": "unavailable",
        "error": "forge_runtime_unavailable",
    }


def test_unknown_status_is_one_stderr_object_and_exit_three(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.cli.local import forge_document_jobs

    job_id = "11111111-1111-4111-8111-111111111111"
    monkeypatch.setattr(
        forge_document_jobs,
        "get_status",
        lambda _job_id: {
            "job_id": job_id,
            "status": "not_found",
            "files_total": 0,
            "files_completed": 0,
            "files_failed": 0,
            "error": "job_not_found",
        },
    )

    result = CliRunner().invoke(docs_app, ["status", job_id])

    assert result.exit_code == 3
    assert result.stdout == ""
    assert json.loads(result.stderr)["error"] == "job_not_found"


@pytest.mark.parametrize("failure_name", ["storage", "workspace"])
def test_typed_forge_runtime_failures_map_to_closed_unavailable_result(
    monkeypatch: pytest.MonkeyPatch,
    failure_name: str,
) -> None:
    from contextunity.cli.local import forge_document_jobs
    from contextunity.forge.jobs.errors import ForgeJobStorageError
    from contextunity.forge.workspace.exceptions import LocalEvidenceUnavailableError

    failure = ForgeJobStorageError() if failure_name == "storage" else LocalEvidenceUnavailableError()

    def fail_activation() -> None:
        raise failure

    monkeypatch.setattr(forge_document_jobs, "_activate", fail_activation)

    assert forge_document_jobs.enqueue_delete(["docs/old.md"]) == {
        "job_id": None,
        "status": "unavailable",
        "error": "forge_runtime_unavailable",
    }


@pytest.mark.parametrize(
    "arguments",
    [
        ["generate"],
        ["parse"],
        ["search", "query"],
        ["stats"],
        ["embed"],
        ["verify-embeddings"],
        ["refresh", "--tenant", "_doc"],
        ["refresh", "--profile", "default"],
        ["refresh", "--url", "http://brain"],
        ["refresh", "--token", "secret"],
        ["refresh", "--files", "docs/a.md"],
        ["refresh", "--source-dir", "docs"],
        ["refresh", "--json"],
    ],
)
def test_removed_docs_commands_and_flags_reject_as_parser_errors(arguments: list[str]) -> None:
    result = CliRunner().invoke(docs_app, arguments)

    assert result.exit_code == 2
    assert not result.stdout.startswith("{")
