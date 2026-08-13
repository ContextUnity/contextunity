"""Repository-owned fencing for external publication effects."""

from __future__ import annotations

import time
from collections.abc import Callable

from .contracts import ClaimedJob
from .errors import ForgeJobConflictError
from .repository_contract import validate_text
from .repository_receipts import RepositoryReceiptsMixin


class RepositoryFencingMixin(RepositoryReceiptsMixin):
    def complete_with_fenced_effect(
        self,
        claim: ClaimedJob,
        *,
        result_code: str,
        effect: Callable[[], None],
        rollback: Callable[[], None],
    ) -> None:
        """Commit one external publication and its success receipt under one claim fence."""
        result_code = validate_text(result_code, label="result code", maximum=128)
        effect_completed = False
        try:
            with self._connect() as connection:
                connection.execute("BEGIN IMMEDIATE")
                now = time.time()
                row = connection.execute(
                    "SELECT * FROM forge_jobs WHERE job_id=?",
                    (claim["job_id"],),
                ).fetchone()
                if (
                    row is None
                    or row["state"] != "running"
                    or str(row["workspace_id"]) != claim["workspace_id"]
                    or str(row["kind"]) != claim["kind"]
                    or str(row["resource_key"]) != claim["resource_key"]
                    or str(row["revision"]) != claim["revision"]
                    or row["lease_owner"] != claim["lease_owner"]
                    or int(row["lease_epoch"]) != claim["lease_epoch"]
                    or float(row["lease_expires_at"] or 0) <= now
                ):
                    raise ForgeJobConflictError()
                try:
                    # The physical replacement and success receipt share the
                    # live claim's SQLite writer fence.
                    effect()
                except BaseException as primary_error:
                    try:
                        rollback()
                    except BaseException as rollback_error:
                        raise BaseExceptionGroup(
                            "fenced effect and rollback both failed",
                            [primary_error, rollback_error],
                        ) from primary_error
                    raise
                effect_completed = True
                connection.execute(
                    "UPDATE forge_jobs SET state='succeeded',lease_owner=NULL,"
                    "lease_expires_at=NULL,"
                    "result_code=?,error_code=NULL,updated_at=? WHERE job_id=?",
                    (result_code, now, claim["job_id"]),
                )
                self._event(connection, row, "succeeded", now, result_code=result_code)
                self._prune(connection, now)
        except BaseException as primary_error:
            if effect_completed:
                try:
                    rollback()
                except BaseException as rollback_error:
                    raise BaseExceptionGroup(
                        "fenced receipt and rollback both failed",
                        [primary_error, rollback_error],
                    ) from primary_error
            raise


__all__ = ["RepositoryFencingMixin"]
