"""Transport-independent documentation maintenance contracts."""

from typing import TypedDict

MAX_PATHS_PER_JOB = 64
MAX_PATH_LENGTH = 512


class DocJobResult(TypedDict):
    job_id: str
    status: str


class DocJobStatus(TypedDict):
    job_id: str
    status: str
    files_total: int
    files_completed: int
    files_failed: int
    error: str | None


__all__ = ["DocJobResult", "DocJobStatus", "MAX_PATH_LENGTH", "MAX_PATHS_PER_JOB"]
