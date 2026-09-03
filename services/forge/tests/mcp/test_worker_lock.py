"""Regression coverage for Forge worker-lock descriptor cleanup."""

from __future__ import annotations

import os
from pathlib import Path

import pytest

from contextunity.forge.jobs import worker_lock
from contextunity.forge.jobs.worker_lock import ForgeWorkerLock


@pytest.mark.parametrize(
    ("failure", "preserve_provenance", "expected_error"),
    [
        ("foreign", False, "not a regular file"),
        ("nonregular", False, "not a regular file"),
        ("unsafe_mode", True, "unsafe mode"),
    ],
)
def test_open_releases_descriptors_for_repeated_invalid_existing_locks(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    failure: str,
    preserve_provenance: bool,
    expected_error: str,
) -> None:
    """Every rejected existing lock closes its lock and parent descriptors."""
    path = tmp_path / "forge-jobs-worker.lock"
    path.touch(mode=0o600)
    path.chmod(0o640 if failure == "unsafe_mode" else 0o600)

    if failure == "foreign":
        owner_uid = os.getuid()
        monkeypatch.setattr(worker_lock.os, "getuid", lambda: owner_uid + 1)
    elif failure == "nonregular":

        def is_not_regular(_: int) -> bool:
            return False

        monkeypatch.setattr(worker_lock.stat, "S_ISREG", is_not_regular)

    closed: list[int] = []
    close = worker_lock.os.close

    def track_close(fd: int) -> None:
        closed.append(fd)
        close(fd)

    monkeypatch.setattr(worker_lock.os, "close", track_close)
    lock = ForgeWorkerLock(path, preserve_provenance=preserve_provenance)

    for _ in range(3):
        with pytest.raises(OSError, match=expected_error):
            lock.try_acquire()

    assert len(closed) == 6


@pytest.mark.parametrize(
    ("failure", "expected_error"),
    [
        ("stat", "injected stat failure"),
        ("fstat", "injected fstat failure"),
        ("identity", "changed during acquisition"),
        ("owner", "injected owner failure"),
        ("fsync", "injected fsync failure"),
    ],
)
def test_try_acquire_releases_post_flock_failure_for_successor(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    failure: str,
    expected_error: str,
) -> None:
    """Post-flock failures leave no descriptors, lock ownership, or contention."""
    path = tmp_path / "forge-jobs-worker.lock"
    replacement_stat: os.stat_result | None = None
    if failure == "identity":
        replacement = tmp_path / "replacement.lock"
        replacement.touch()
        replacement_stat = replacement.stat()
    closed: list[int] = []
    close = worker_lock.os.close

    def track_close(fd: int) -> None:
        closed.append(fd)
        close(fd)

    monkeypatch.setattr(worker_lock.os, "close", track_close)
    lock = ForgeWorkerLock(path, preserve_provenance=failure in {"identity", "stat"})

    with monkeypatch.context() as failure_patch:
        if failure == "stat":

            def fail_stat(
                _: str,
                *,
                dir_fd: int | None = None,
                follow_symlinks: bool = True,
            ) -> os.stat_result:
                del dir_fd, follow_symlinks
                raise OSError("injected stat failure")

            failure_patch.setattr(worker_lock.os, "stat", fail_stat)
        elif failure == "fstat":
            fstat = worker_lock.os.fstat
            calls = 0

            def fail_second_fstat(fd: int) -> os.stat_result:
                nonlocal calls
                calls += 1
                if calls == 2:
                    raise OSError("injected fstat failure")
                return fstat(fd)

            failure_patch.setattr(worker_lock.os, "fstat", fail_second_fstat)
        elif failure == "identity":
            assert replacement_stat is not None

            def changed_identity(
                _: str,
                *,
                dir_fd: int | None = None,
                follow_symlinks: bool = True,
            ) -> os.stat_result:
                del dir_fd, follow_symlinks
                return replacement_stat

            failure_patch.setattr(worker_lock.os, "stat", changed_identity)
        elif failure == "owner":

            def fail_record_owner(_: ForgeWorkerLock, __: int) -> None:
                raise OSError("injected owner failure")

            failure_patch.setattr(ForgeWorkerLock, "_record_owner", fail_record_owner)
        else:

            def fail_fsync(_: int) -> None:
                raise OSError("injected fsync failure")

            failure_patch.setattr(worker_lock.os, "fsync", fail_fsync)

        with pytest.raises(OSError, match=expected_error):
            lock.try_acquire()

    assert len(closed) == 2
    with pytest.raises(RuntimeError, match="not acquired"):
        _ = lock.directory_path

    successor = ForgeWorkerLock(path)
    assert successor.try_acquire()
    successor.release()


@pytest.mark.parametrize(
    ("failure", "expected_error"),
    [
        ("stat", "injected provenance stat failure"),
        ("fstat", "injected provenance fstat failure"),
        ("unlink", "injected provenance unlink failure"),
        ("unlock", "injected unlock failure"),
        ("first_close", "injected first close failure"),
        ("second_close", "injected second close failure"),
    ],
)
def test_release_attempts_all_cleanup_after_each_failure(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    failure: str,
    expected_error: str,
) -> None:
    """Release clears ownership and makes its lock available after every failure."""
    path = tmp_path / "forge-jobs-worker.lock"
    lock = ForgeWorkerLock(path, preserve_provenance=True)
    assert lock.try_acquire()
    lock.discard()

    closed: list[int] = []
    close = worker_lock.os.close

    def track_close(fd: int) -> None:
        closed.append(fd)
        close(fd)

    with monkeypatch.context() as failure_patch:
        if failure == "stat":

            def fail_stat(
                _: str,
                *,
                dir_fd: int | None = None,
                follow_symlinks: bool = True,
            ) -> os.stat_result:
                del dir_fd, follow_symlinks
                raise OSError("injected provenance stat failure")

            failure_patch.setattr(worker_lock.os, "stat", fail_stat)
        elif failure == "fstat":

            def fail_fstat(_: int) -> os.stat_result:
                raise OSError("injected provenance fstat failure")

            failure_patch.setattr(worker_lock.os, "fstat", fail_fstat)
        elif failure == "unlink":

            def fail_unlink(_: str, *, dir_fd: int | None = None) -> None:
                del dir_fd
                raise OSError("injected provenance unlink failure")

            failure_patch.setattr(worker_lock.os, "unlink", fail_unlink)
        elif failure == "unlock":
            flock = worker_lock.fcntl.flock

            def fail_unlock(fd: int, operation: int) -> None:
                flock(fd, operation)
                if operation == worker_lock.fcntl.LOCK_UN:
                    raise OSError("injected unlock failure")

            failure_patch.setattr(worker_lock.fcntl, "flock", fail_unlock)
        else:
            close_calls = 0

            def fail_close(fd: int) -> None:
                nonlocal close_calls
                close_calls += 1
                track_close(fd)
                if close_calls == (1 if failure == "first_close" else 2):
                    raise OSError(f"injected {failure.replace('_', ' ')} failure")

            failure_patch.setattr(worker_lock.os, "close", fail_close)

        if failure not in {"first_close", "second_close"}:
            failure_patch.setattr(worker_lock.os, "close", track_close)

        with pytest.raises(OSError, match=expected_error):
            lock.release()

    assert len(closed) == 2
    with pytest.raises(RuntimeError, match="not acquired"):
        _ = lock.directory_path

    successor = ForgeWorkerLock(path)
    assert successor.try_acquire()
    successor.release()


@pytest.mark.parametrize("replace_created_lock", [False, True])
def test_failed_provenance_acquisition_removes_only_its_created_lock(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    replace_created_lock: bool,
) -> None:
    """A failed new provenance lock is removed without deleting a replacement."""
    path = tmp_path / "forge-jobs-worker.lock"
    replacement = tmp_path / "replacement.lock"
    replacement_contents = "replacement lock\n"
    if replace_created_lock:
        replacement.write_text(replacement_contents)
        replacement.chmod(0o600)

    fstat = worker_lock.os.fstat
    calls = 0

    def fail_post_flock_fstat(fd: int) -> os.stat_result:
        nonlocal calls
        calls += 1
        if calls == 2:
            if replace_created_lock:
                os.replace(replacement, path)
            raise OSError("injected post-flock failure")
        return fstat(fd)

    monkeypatch.setattr(worker_lock.os, "fstat", fail_post_flock_fstat)
    lock = ForgeWorkerLock(path, preserve_provenance=True)

    with pytest.raises(OSError, match="injected post-flock failure"):
        lock.try_acquire()

    with pytest.raises(RuntimeError, match="not acquired"):
        _ = lock.directory_path
    if replace_created_lock:
        assert path.read_text() == replacement_contents
    else:
        assert not path.exists()

    assert lock.try_acquire()
    lock.discard()
    lock.release()
    if replace_created_lock:
        assert path.read_text() == replacement_contents
    else:
        assert not path.exists()
