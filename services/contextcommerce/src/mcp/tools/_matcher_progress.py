"""Matcher progress store — Redis primary, file fallback.

Events are appended by the `report_matcher_progress` BiDi tool
and read by the PIM UI via `/pim/matcher/api/progress/`.

Uses Redis when REDIS_URL is set (fast, shared across workers).
Falls back to JSON files in the system temp directory (matcher_progress/) otherwise.
"""

from __future__ import annotations

import json
import os
import tempfile
import threading

from contextcore import get_context_unit_logger

logger = get_context_unit_logger(__name__)

MAX_RUNS = 10
MAX_EVENTS_PER_RUN = 500
REDIS_KEY_PREFIX = "matcher:progress:"
REDIS_TTL = 3600 * 6  # 6 hours

# ── Redis backend ────────────────────────────────────────────────────────────

_redis_client = None
_redis_checked = False


def _get_redis():
    """Lazy-init Redis client. Returns None if unavailable."""
    global _redis_client, _redis_checked
    if _redis_checked:
        return _redis_client
    _redis_checked = True
    try:
        from django.conf import settings

        redis_url = getattr(settings, "HUEY", {}).get("url", "")
    except Exception:
        redis_url = ""
    if not redis_url:
        logger.debug("Redis URL not configured — using file fallback for matcher progress")
        return None
    try:
        import redis

        _redis_client = redis.from_url(redis_url, decode_responses=True)
        _redis_client.ping()
        logger.info("Matcher progress: using Redis at %s", redis_url.split("@")[-1])
        return _redis_client
    except Exception as e:
        logger.warning("Redis unavailable (%s) — using file fallback", e)
        _redis_client = None
        return None


def _redis_append(run_id: str, event: dict) -> None:
    r = _get_redis()
    key = f"{REDIS_KEY_PREFIX}{run_id}"
    r.rpush(key, json.dumps(event))
    r.ltrim(key, -MAX_EVENTS_PER_RUN, -1)
    r.expire(key, REDIS_TTL)
    # Track latest run_id
    r.set(f"{REDIS_KEY_PREFIX}__latest__", run_id, ex=REDIS_TTL)


def _redis_get_events(run_id: str, since: int) -> tuple[str, list[dict]]:
    r = _get_redis()
    if not run_id:
        run_id = r.get(f"{REDIS_KEY_PREFIX}__latest__") or ""
        if not run_id:
            return "", []
    key = f"{REDIS_KEY_PREFIX}{run_id}"
    raw = r.lrange(key, since, -1)
    events = [json.loads(item) for item in raw]
    return run_id, events


def _redis_clear(run_id: str) -> None:
    r = _get_redis()
    r.delete(f"{REDIS_KEY_PREFIX}{run_id}")


# ── File fallback ────────────────────────────────────────────────────────────

_file_lock = threading.Lock()
_PROGRESS_DIR = os.path.join(tempfile.gettempdir(), "matcher_progress")


def _ensure_dir():
    os.makedirs(_PROGRESS_DIR, exist_ok=True)


def _run_path(run_id: str) -> str:
    safe_id = "".join(c for c in run_id if c.isalnum() or c in "-_")
    return os.path.join(_PROGRESS_DIR, f"{safe_id}.json")


def _read_file(path: str) -> list[dict]:
    try:
        with open(path) as f:
            return json.load(f)
    except (FileNotFoundError, json.JSONDecodeError):
        return []


def _write_file(path: str, events: list[dict]):
    with open(path, "w") as f:
        json.dump(events, f)


def _file_append(run_id: str, event: dict) -> None:
    with _file_lock:
        _ensure_dir()
        path = _run_path(run_id)
        events = _read_file(path)
        events.append(event)
        if len(events) > MAX_EVENTS_PER_RUN:
            events = events[-MAX_EVENTS_PER_RUN:]
        _write_file(path, events)
        _cleanup_old_runs(run_id)


def _file_get_events(run_id: str, since: int) -> tuple[str, list[dict]]:
    with _file_lock:
        _ensure_dir()
        if not run_id:
            run_id = _latest_run_id()
            if not run_id:
                return "", []
        path = _run_path(run_id)
        events = _read_file(path)
        return run_id, events[since:]


def _file_clear(run_id: str) -> None:
    with _file_lock:
        path = _run_path(run_id)
        try:
            os.remove(path)
        except FileNotFoundError:
            pass


def _latest_run_id() -> str:
    try:
        files = []
        for f in os.listdir(_PROGRESS_DIR):
            if f.endswith(".json"):
                full = os.path.join(_PROGRESS_DIR, f)
                files.append((os.path.getmtime(full), f[:-5]))
        if not files:
            return ""
        files.sort(reverse=True)
        return files[0][1]
    except FileNotFoundError:
        return ""


def _cleanup_old_runs(current_run_id: str):
    try:
        files = []
        for f in os.listdir(_PROGRESS_DIR):
            if f.endswith(".json"):
                full = os.path.join(_PROGRESS_DIR, f)
                files.append((os.path.getmtime(full), full, f[:-5]))
        files.sort(reverse=True)
        for _, full_path, rid in files[MAX_RUNS:]:
            if rid != current_run_id:
                try:
                    os.remove(full_path)
                except FileNotFoundError:
                    pass
    except FileNotFoundError:
        pass


# ── Public API ───────────────────────────────────────────────────────────────


def append_event(run_id: str, event: dict) -> None:
    """Append a progress event for a run."""
    if _get_redis():
        try:
            _redis_append(run_id, event)
            return
        except Exception:
            pass  # fall through to file
    _file_append(run_id, event)


def get_events(run_id: str = "", since_index: int = 0) -> tuple[str, list[dict]]:
    """Return (run_id, events[since_index:])."""
    if _get_redis():
        try:
            return _redis_get_events(run_id, since_index)
        except Exception:
            pass
    return _file_get_events(run_id, since_index)


def get_latest_run_id() -> str:
    """Return the latest run_id, or empty string."""
    if _get_redis():
        try:
            r = _get_redis()
            return r.get(f"{REDIS_KEY_PREFIX}__latest__") or ""
        except Exception:
            pass
    return _latest_run_id()


def clear_run(run_id: str) -> None:
    """Delete all events for a run."""
    if _get_redis():
        try:
            _redis_clear(run_id)
            return
        except Exception:
            pass
    _file_clear(run_id)


def set_abort(run_id: str) -> None:
    """Mark a run as aborted."""
    if _get_redis():
        try:
            r = _get_redis()
            r.set(f"{REDIS_KEY_PREFIX}abort:{run_id}", "1", ex=REDIS_TTL)
            return
        except Exception:
            pass
    # File fallback
    with _file_lock:
        _ensure_dir()
        path = os.path.join(_PROGRESS_DIR, f"{run_id}_abort.flag")
        with open(path, "w") as f:
            f.write("1")


def is_aborted(run_id: str) -> bool:
    """Check if a run has been aborted."""
    if _get_redis():
        try:
            r = _get_redis()
            return bool(r.get(f"{REDIS_KEY_PREFIX}abort:{run_id}"))
        except Exception:
            pass
    # File fallback
    path = os.path.join(_PROGRESS_DIR, f"{run_id}_abort.flag")
    return os.path.exists(path)
