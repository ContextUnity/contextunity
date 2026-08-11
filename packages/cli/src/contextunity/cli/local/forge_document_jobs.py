"""Typed in-process adapter from package CLI to Forge document jobs."""

from __future__ import annotations

import sqlite3
from typing import TYPE_CHECKING

from contextunity.cli.local.activation import activate_local_service_config
from contextunity.core.exceptions import ConfigurationError

if TYPE_CHECKING:
    from contextunity.forge.documentation.contracts import (
        DocJobResult,
        DocJobStatus,
        DocJobStatusUnavailable,
        DocJobUnavailable,
    )


class ForgeDocumentJobArgumentError(ValueError):
    """The operator supplied a request outside Forge's closed job contract."""


def _activate() -> None:
    activate_local_service_config("forge")


def _unavailable_submit() -> DocJobUnavailable:
    return {
        "job_id": None,
        "status": "unavailable",
        "error": "forge_runtime_unavailable",
    }


def _unavailable_status() -> DocJobStatusUnavailable:
    return {
        "job_id": None,
        "status": "unavailable",
        "files_total": 0,
        "files_completed": 0,
        "files_failed": 0,
        "error": "forge_runtime_unavailable",
    }


def enqueue_refresh(
    *,
    paths: list[str] | None,
    deleted_source_paths: list[str] | None,
    service: str | None,
    force: bool,
) -> DocJobResult | DocJobUnavailable:
    from contextunity.forge.jobs.errors import ForgeJobStorageError
    from contextunity.forge.lab.core.exceptions import ForgeLabInvalidArgumentError
    from contextunity.forge.workspace.exceptions import LocalEvidenceUnavailableError

    try:
        _activate()
        from contextunity.forge.documentation.jobs import enqueue_doc_refresh_job

        return enqueue_doc_refresh_job(
            paths=paths,
            deleted_source_paths=deleted_source_paths,
            service=service,
            force=force,
        )
    except ConfigurationError:
        return _unavailable_submit()
    except (ForgeJobStorageError, LocalEvidenceUnavailableError, OSError, sqlite3.Error):
        return _unavailable_submit()
    except ForgeLabInvalidArgumentError as error:
        raise ForgeDocumentJobArgumentError(str(error)) from error


def enqueue_delete(source_paths: list[str]) -> DocJobResult | DocJobUnavailable:
    from contextunity.forge.jobs.errors import ForgeJobStorageError
    from contextunity.forge.lab.core.exceptions import ForgeLabInvalidArgumentError
    from contextunity.forge.workspace.exceptions import LocalEvidenceUnavailableError

    try:
        _activate()
        from contextunity.forge.documentation.jobs import enqueue_doc_delete_job

        return enqueue_doc_delete_job(source_paths)
    except ConfigurationError:
        return _unavailable_submit()
    except (ForgeJobStorageError, LocalEvidenceUnavailableError, OSError, sqlite3.Error):
        return _unavailable_submit()
    except ForgeLabInvalidArgumentError as error:
        raise ForgeDocumentJobArgumentError(str(error)) from error


def enqueue_rename(*, from_source_path: str, replacement_path: str) -> DocJobResult | DocJobUnavailable:
    from contextunity.forge.jobs.errors import ForgeJobStorageError
    from contextunity.forge.lab.core.exceptions import ForgeLabInvalidArgumentError
    from contextunity.forge.workspace.exceptions import LocalEvidenceUnavailableError

    try:
        _activate()
        from contextunity.forge.documentation.jobs import enqueue_doc_rename_job

        return enqueue_doc_rename_job(from_source_path, replacement_path)
    except ConfigurationError:
        return _unavailable_submit()
    except (ForgeJobStorageError, LocalEvidenceUnavailableError, OSError, sqlite3.Error):
        return _unavailable_submit()
    except ForgeLabInvalidArgumentError as error:
        raise ForgeDocumentJobArgumentError(str(error)) from error


def get_status(job_id: str) -> DocJobStatus | DocJobStatusUnavailable:
    from contextunity.forge.jobs.errors import ForgeJobStorageError
    from contextunity.forge.lab.core.exceptions import ForgeLabInvalidArgumentError
    from contextunity.forge.workspace.exceptions import LocalEvidenceUnavailableError

    try:
        _activate()
        from contextunity.forge.documentation.jobs import get_doc_job_status

        return get_doc_job_status(job_id)
    except ConfigurationError:
        return _unavailable_status()
    except (ForgeJobStorageError, LocalEvidenceUnavailableError, OSError, sqlite3.Error):
        return _unavailable_status()
    except ForgeLabInvalidArgumentError as error:
        raise ForgeDocumentJobArgumentError(str(error)) from error


__all__ = [
    "ForgeDocumentJobArgumentError",
    "enqueue_delete",
    "enqueue_refresh",
    "enqueue_rename",
    "get_status",
]
