"""Root pytest bootstrap.

1. **Unit isolation from live Redis mesh** — by default set ``REDIS_ENABLED=0``
   so unit/inproc suites never open Redis for discovery or revocation I/O.
   Live Redis suites re-enable with ``REDIS_ENABLED=1`` (or an explicit fixture).
   ``setdefault`` never clobbers operator/CI overrides.

2. **Auto BRAIN_TEST_DSN** when Compose Postgres is protocol-reachable on the
   host (not merely TCP-accepted by docker-proxy). Hooks still start Postgres
   and export DSN explicitly; this helps bare ``uv run pytest …``.

Disable DSN auto-export with ``CU_DISABLE_AUTO_BRAIN_TEST_DSN=1``.
Disable Redis isolation with ``CU_TEST_ALLOW_REDIS=1`` or by setting
``REDIS_ENABLED`` yourself before pytest starts.
"""

from __future__ import annotations

import os
import socket
from urllib.parse import quote

import pytest


def _isolate_unit_from_live_redis() -> None:
    """Keep unit/inproc free of mesh Redis unless the caller opts in.

    A live Compose stack registers ``172.x`` service endpoints in Redis.
    Accidental discovery during unit config load would either hang (half-open
    Docker ports) or silently rewrite ``brain_url``/``shield_url`` to bridge
    IPs. Config load is pure; process entrypoints resolve mesh once. Tests
    that need Redis set ``REDIS_ENABLED=1`` (and must have a reachable Redis).
    """
    if os.environ.get("CU_TEST_ALLOW_REDIS", "").strip() in {"1", "true", "yes"}:
        return
    # Only setdefault — never override an explicit REDIS_ENABLED from the shell.
    _ = os.environ.setdefault("REDIS_ENABLED", "0")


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
    """Protocol probe — TCP accept alone is not enough (docker-proxy half-open)."""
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
        # Half-open published port (common with Tailscale exit-node table 52):
        # do not export a DSN that will hang later.
        return

    os.environ["BRAIN_TEST_DSN"] = dsn
    os.environ.setdefault("POSTGRES_DSN", dsn)


# Import-time so child conftest modules see isolation + DSN before constants freeze.
_isolate_unit_from_live_redis()
_maybe_auto_brain_test_dsn()


def pytest_configure() -> None:
    """Re-apply after env hooks; keeps late overrides consistent."""
    _isolate_unit_from_live_redis()
    _maybe_auto_brain_test_dsn()


def pytest_addoption(parser: pytest.Parser) -> None:
    group = parser.getgroup("contextunity live infrastructure")
    group.addoption(
        "--brain-test-dsn",
        dest="brain_test_dsn",
        default=None,
        help="dedicated Postgres DSN for live Brain tests (defaults to BRAIN_TEST_DSN)",
    )


@pytest.fixture(scope="session")
def brain_test_dsn(pytestconfig: pytest.Config) -> str:
    """Resolve the dedicated live-test endpoint from one pytest configuration seam.

    ``POSTGRES_DSN`` is production runtime configuration.  It must never
    implicitly opt a test run into live Brain/Postgres work: the test gate owns
    ``BRAIN_TEST_DSN`` and callers may override it explicitly with the pytest
    option above.
    """
    value = (pytestconfig.getoption("brain_test_dsn") or os.environ.get("BRAIN_TEST_DSN") or "").strip()
    if not value:
        pytest.skip("BRAIN_TEST_DSN not set — skipping live-Postgres Brain test")
    return value
