"""Failure-preservation regressions for the Forge jobs store fence."""

import copy
import os
from pathlib import Path

import pytest


def test_store_lock_preserves_protected_body_error(tmp_path: Path) -> None:
    from contextunity.forge.jobs.store_lock import job_store_lock

    with pytest.raises(OSError, match="primary body failure"):
        with job_store_lock(tmp_path, exclusive=True):
            raise OSError("primary body failure")


def test_store_lease_expires_and_rejects_manual_construction(tmp_path: Path) -> None:
    from contextunity.forge.jobs.errors import ForgeJobStorageError
    from contextunity.forge.jobs.store_lock import (
        JobStoreLease,
        job_store_lock,
        validate_job_store_lease,
    )

    descriptor = os.open(tmp_path, os.O_RDONLY | os.O_DIRECTORY)
    try:
        with job_store_lock(tmp_path, exclusive=True) as lease:
            validate_job_store_lease(descriptor, lease, require_exclusive=True)
            with pytest.raises(TypeError, match="cannot be copied"):
                copy.copy(lease)
        with pytest.raises(ForgeJobStorageError, match="inactive"):
            validate_job_store_lease(descriptor, lease, require_exclusive=True)
        with pytest.raises(TypeError, match="owned by job_store_lock"):
            JobStoreLease(
                descriptor=descriptor,
                directory_identity=(0, 0),
                lock_identity=(0, 0),
                exclusive=True,
                token=object(),
            )
    finally:
        os.close(descriptor)
