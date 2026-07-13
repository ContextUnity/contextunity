"""Root pytest bootstrap: auto-export BRAIN_TEST_DSN when Compose Postgres is reachable.

Hooks (pre-push / quality-gate) start Postgres and export DSN explicitly.
This root conftest makes bare ``uv run pytest …`` also pick up a live DSN when
``127.0.0.1:POSTGRES_PORT`` already accepts connections — no per-invocation
``export BRAIN_TEST_DSN=…`` required.

Disable with ``CU_DISABLE_AUTO_BRAIN_TEST_DSN=1``.
"""

from __future__ import annotations

import os
import socket
from urllib.parse import quote


def _default_host_dsn() -> str:
    user = os.environ.get("POSTGRES_USER", "contextunity")
    password = os.environ.get("POSTGRES_PASSWORD", "contextunity_dev")
    db = os.environ.get("POSTGRES_DB", "contextunity")
    port = os.environ.get("POSTGRES_PORT", "5432")
    # Password may contain reserved URL chars in non-default installs.
    return f"postgresql://{quote(user, safe='')}:{quote(password, safe='')}@127.0.0.1:{port}/{db}"


def _tcp_ok(host: str, port: int, timeout_s: float = 1.5) -> bool:
    try:
        with socket.create_connection((host, port), timeout=timeout_s):
            return True
    except OSError:
        return False


def _sql_ok(dsn: str) -> bool:
    try:
        import psycopg
    except ImportError:
        return True
    try:
        with psycopg.connect(dsn, connect_timeout=2) as conn:
            with conn.cursor() as cur:
                cur.execute("SELECT 1")
                _ = cur.fetchone()
        return True
    except Exception:
        return False


def _maybe_auto_brain_test_dsn() -> None:
    if os.environ.get("CU_DISABLE_AUTO_BRAIN_TEST_DSN") == "1":
        return
    existing = (os.environ.get("BRAIN_TEST_DSN") or "").strip()
    if existing:
        os.environ.setdefault("POSTGRES_DSN", existing)
        return

    port_raw = os.environ.get("POSTGRES_PORT", "5432")
    try:
        port = int(port_raw)
    except ValueError:
        return
    if not _tcp_ok("127.0.0.1", port):
        return

    dsn = _default_host_dsn()
    if not _sql_ok(dsn):
        return

    os.environ["BRAIN_TEST_DSN"] = dsn
    os.environ.setdefault("POSTGRES_DSN", dsn)


# Run at import time so child conftest modules (which capture env at import)
# see BRAIN_TEST_DSN before their module-level constants freeze.
_maybe_auto_brain_test_dsn()


def pytest_configure() -> None:
    """Re-apply after env hooks; keeps late overrides consistent."""
    _maybe_auto_brain_test_dsn()
