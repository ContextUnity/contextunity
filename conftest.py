"""Root pytest bootstrap.

**Unit isolation from live Redis mesh** — by default set ``REDIS_ENABLED=0``
   so unit/inproc suites never open Redis for discovery or revocation I/O.
   Live Redis suites re-enable with ``REDIS_ENABLED=1`` (or an explicit fixture).
   ``setdefault`` never clobbers operator/CI overrides.
Disable Redis isolation with ``CU_TEST_ALLOW_REDIS=1`` or by setting
``REDIS_ENABLED`` yourself before pytest starts.
"""

from __future__ import annotations

import os


def _isolate_tests_from_operator_dotenv() -> None:
    """Keep pytest hermetic unless a live lane explicitly opts into operator config."""
    if os.environ.get("CU_TEST_ALLOW_DOTENV", "").strip().lower() in {"1", "true", "yes"}:
        return
    os.environ["PYTHON_DOTENV_DISABLED"] = "1"
    os.environ.pop("CU_PLATFORM_SECRET", None)
    os.environ.pop("CU_PROJECT_SECRET", None)
    try:
        from contextunity.core.config.factory import reset_core_config

        reset_core_config()
    except ImportError:
        pass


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


# Import-time so child conftest modules see isolation before constants freeze.
_isolate_tests_from_operator_dotenv()
_isolate_unit_from_live_redis()


def pytest_configure() -> None:
    """Re-apply after env hooks; keeps late overrides consistent."""
    _isolate_tests_from_operator_dotenv()
    _isolate_unit_from_live_redis()
