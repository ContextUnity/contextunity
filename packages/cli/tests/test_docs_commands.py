from __future__ import annotations

import json

import pytest
from contextunity.cli.commands.docs import docs_app
from contextunity.forge.documentation import jobs as documentation_jobs
from contextunity.forge.documentation.contracts import (
    DocJobResult,
    DocJobStatus,
    DocJobUnavailable,
)
from contextunity.forge.workspace.identity import LocalWorkspace
from typer.testing import CliRunner


def test_docs_cli_exposes_exactly_four_job_commands() -> None:
    command_names = {command.name for command in docs_app.registered_commands}

    assert command_names == {"delete", "refresh", "rename", "status"}


def test_no_argument_refresh_submits_bounded_full_sweep(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    captured: dict[str, list[str] | str | bool | None] = {}

    def enqueue_doc_refresh_job(
        *,
        paths: list[str] | None,
        deleted_source_paths: list[str] | None,
        service: str | None,
        force: bool,
        workspace: LocalWorkspace | None = None,
    ) -> DocJobResult:
        assert workspace is None
        captured.update(
            paths=paths,
            deleted_source_paths=deleted_source_paths,
            service=service,
            force=force,
        )
        return {
            "job_id": "11111111-1111-4111-8111-111111111111",
            "status": "queued",
            "sequence": 1,
            "revision": "bounded-full-sweep",
        }

    monkeypatch.setattr(documentation_jobs, "enqueue_doc_refresh_job", enqueue_doc_refresh_job)

    result = CliRunner().invoke(docs_app, ["refresh"])

    assert result.exit_code == 0
    assert json.loads(result.stdout) == {
        "job_id": "11111111-1111-4111-8111-111111111111",
        "status": "queued",
        "sequence": 1,
        "revision": "bounded-full-sweep",
    }
    assert captured == {
        "paths": None,
        "deleted_source_paths": None,
        "service": None,
        "force": False,
    }


@pytest.mark.parametrize(
    ("arguments", "expected_exit", "expected_stderr"),
    [
        (
            ["delete", "--source-path", "docs/old.md"],
            1,
            '{"job_id":null,"status":"unavailable","error":"forge_runtime_unavailable"}\n',
        ),
        (
            ["status", "11111111-1111-4111-8111-111111111111"],
            3,
            '{"job_id":"11111111-1111-4111-8111-111111111111","status":"not_found","files_total":0,"files_completed":0,"files_failed":0,"error":"job_not_found","successor_job_id":null,"successor_state":null}\n',
        ),
    ],
)
def test_docs_job_error_outcomes_are_one_typed_stderr_object(
    monkeypatch: pytest.MonkeyPatch,
    arguments: list[str],
    expected_exit: int,
    expected_stderr: str,
) -> None:
    def enqueue_doc_delete_job(_paths: list[str]) -> DocJobUnavailable:
        return {
            "job_id": None,
            "status": "unavailable",
            "error": "forge_runtime_unavailable",
        }

    def get_doc_job_status(job_id: str) -> DocJobStatus:
        return {
            "job_id": job_id,
            "status": "not_found",
            "files_total": 0,
            "files_completed": 0,
            "files_failed": 0,
            "error": "job_not_found",
            "successor_job_id": None,
            "successor_state": None,
        }

    monkeypatch.setattr(documentation_jobs, "enqueue_doc_delete_job", enqueue_doc_delete_job)
    monkeypatch.setattr(documentation_jobs, "get_doc_job_status", get_doc_job_status)

    result = CliRunner().invoke(docs_app, arguments)

    assert result.exit_code == expected_exit
    assert result.stdout == ""
    assert result.stderr == expected_stderr
