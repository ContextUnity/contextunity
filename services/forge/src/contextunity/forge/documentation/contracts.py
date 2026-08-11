"""Transport-independent documentation maintenance contracts."""

from typing import Literal, TypedDict

MAX_PATHS_PER_JOB = 64
MAX_PATH_LENGTH = 512


class DocJobResult(TypedDict):
    job_id: str
    status: Literal["queued", "running", "succeeded", "failed", "superseded", "canceled"]


class DocJobUnavailable(TypedDict):
    job_id: None
    status: Literal["unavailable"]
    error: Literal["forge_runtime_unavailable"]


class DocJobStatus(TypedDict):
    job_id: str
    status: Literal[
        "queued",
        "running",
        "succeeded",
        "failed",
        "superseded",
        "canceled",
        "not_found",
    ]
    files_total: int
    files_completed: int
    files_failed: int
    error: str | None


class DocJobStatusUnavailable(TypedDict):
    job_id: None
    status: Literal["unavailable"]
    files_total: Literal[0]
    files_completed: Literal[0]
    files_failed: Literal[0]
    error: Literal["forge_runtime_unavailable"]


__all__ = [
    "DocJobResult",
    "DocJobStatus",
    "DocJobStatusUnavailable",
    "DocJobUnavailable",
    "MAX_PATH_LENGTH",
    "MAX_PATHS_PER_JOB",
]
