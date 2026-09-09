"""Live resource orchestration for the repository test entrypoint."""

from __future__ import annotations

import os
import re
import signal
import subprocess
import sys
import tempfile
import time
from collections.abc import Callable, Generator, Sequence
from contextlib import AbstractContextManager, contextmanager, nullcontext
from pathlib import Path
from types import FrameType
from xml.etree import ElementTree

ROOT = Path(__file__).resolve().parents[1]
DockerCommand = Callable[..., subprocess.CompletedProcess[str]]
RunCommand = Callable[..., int]
PytestCommand = Callable[..., list[str]]
PostgresFactory = Callable[..., AbstractContextManager[str]]


def run_docker(
    *arguments: str,
    capture: bool = False,
    environment: dict[str, str] | None = None,
) -> subprocess.CompletedProcess[str]:
    """Run Docker from the repository root."""
    return subprocess.run(
        ["docker", *arguments],
        cwd=ROOT,
        env=environment,
        text=True,
        capture_output=capture,
        check=False,
    )


@contextmanager
def postgres_context(
    *,
    docker_command: DockerCommand = run_docker,
    user: str = "isolated_test",
    password: str = "isolated_test",
    database: str = "isolated_test",
) -> Generator[str]:
    """Start one isolated PostgreSQL Compose project and always remove it."""
    project = f"contextunity_test_{os.getpid()}"
    docker_environment = os.environ.copy()
    docker_environment.update(
        {
            "CU_ISOLATED_POSTGRES_USER": user,
            "CU_ISOLATED_POSTGRES_PASSWORD": password,
            "CU_ISOLATED_POSTGRES_DATABASE": database,
        }
    )
    compose = [
        "compose",
        "--project-name",
        project,
        "--file",
        str(ROOT / "infrastructure/docker/compose.isolated-live-postgres.yml"),
    ]
    if (
        docker_command("info").returncode
        or docker_command(*compose, "config", "--quiet", environment=docker_environment).returncode
    ):
        raise RuntimeError("Docker or isolated PostgreSQL Compose is unavailable")
    cleanup_attempted = False
    previous_handlers: dict[int, signal.Handlers | Callable[[int, FrameType | None], object] | int | None] = {}

    def cleanup() -> None:
        nonlocal cleanup_attempted
        if cleanup_attempted:
            return
        cleanup_attempted = True
        if docker_command(
            *compose,
            "down",
            "--volumes",
            "--remove-orphans",
            environment=docker_environment,
        ).returncode:
            raise RuntimeError("isolated PostgreSQL cleanup failed")

    def restore_signal_handlers() -> None:
        for signum, handler in previous_handlers.items():
            if handler is None:
                raise RuntimeError("isolated PostgreSQL signal handler is unavailable")
            signal.signal(signum, handler)

    def handle_signal(signum: int, frame: FrameType | None) -> None:
        try:
            cleanup()
        except Exception as cleanup_error:
            restore_signal_handlers()
            raise SystemExit(128 + signum) from cleanup_error
        restore_signal_handlers()
        previous = previous_handlers[signum]
        if previous is None:
            raise RuntimeError("isolated PostgreSQL signal handler is unavailable")
        if callable(previous):
            previous(signum, frame)
            return
        if previous == signal.SIG_IGN:
            return
        raise SystemExit(128 + signum)

    try:
        for signum in (signal.SIGINT, signal.SIGTERM):
            previous_handlers[signum] = signal.getsignal(signum)
            signal.signal(signum, handle_signal)
    except ValueError as error:
        restore_signal_handlers()
        raise RuntimeError("isolated PostgreSQL requires the main thread") from error
    try:
        if docker_command(
            *compose,
            "up",
            "--detach",
            "isolated-postgres",
            environment=docker_environment,
        ).returncode:
            raise RuntimeError("isolated PostgreSQL did not start")
        container = docker_command(*compose, "ps", "--quiet", "isolated-postgres", capture=True).stdout.strip()
        if not container:
            raise RuntimeError("isolated PostgreSQL container is unavailable")
        for _ in range(30):
            health = docker_command(
                "inspect", "--format", "{{.State.Health.Status}}", container, capture=True
            ).stdout.strip()
            if health == "healthy":
                break
            if health == "unhealthy":
                raise RuntimeError("isolated PostgreSQL health check failed")
            time.sleep(1)
        else:
            raise RuntimeError("isolated PostgreSQL health check timed out")
        address = docker_command(*compose, "port", "isolated-postgres", "5432", capture=True).stdout.strip()
        match = re.fullmatch(r"127\.0\.0\.1:(\d+)", address)
        if match is None:
            raise RuntimeError("isolated PostgreSQL loopback port is unavailable")
        yield f"postgresql://{user}:{password}@127.0.0.1:{match.group(1)}/{database}"
    except BaseException as primary_error:
        try:
            cleanup()
        except Exception as cleanup_error:
            raise primary_error from cleanup_error
        raise
    else:
        cleanup()
    finally:
        restore_signal_handlers()


def run_required_pytest(
    arguments: Sequence[str],
    environment: dict[str, str],
    *,
    run_command: RunCommand,
    pytest_command: PytestCommand,
) -> int:
    """Run a required live test selection and reject skipped tests."""
    report = tempfile.NamedTemporaryFile(prefix="contextunity-live-", suffix=".xml", delete=False)
    report.close()
    try:
        code = run_command(pytest_command(*arguments, f"--junitxml={report.name}"), environment=environment)
        if code:
            return code
        root = ElementTree.parse(report.name).getroot()
        if any(
            element.tag.rsplit("}", 1)[-1] == "skipped" or int(element.attrib.get("skipped", "0"))
            for element in root.iter()
        ):
            print("required live gate rejects skipped tests", file=sys.stderr)
            return 1
        return 0
    finally:
        Path(report.name).unlink(missing_ok=True)


def run_live_postgres(
    owner: str,
    *,
    postgres_factory: PostgresFactory,
    required_test: Callable[[Sequence[str], dict[str, str]], int],
) -> int:
    """Run the PostgreSQL-backed gate for one supported owner."""
    variables = {"brain": "BRAIN_TEST_DSN", "commerce": "COMMERCE_TEST_DSN", "rag": "RAG_TEST_DSN"}
    nodes = {
        "brain": ("tests/integration/brain/postgres",),
        "commerce": (
            "extensions/commerce/tests/test_taxonomy_migration_postgres_live.py::test_empty_postgres_schema_migrates_to_0031_with_explicit_price_history_table",
            "extensions/commerce/tests/test_taxonomy_migration_postgres_live.py::test_populated_postgres_taxonomy_adoption_and_0030_round_trip",
            "extensions/commerce/tests/test_catalogue_brand_migration_postgres_live.py::test_empty_postgres_schema_migrates_through_harvester_0032",
            "extensions/commerce/tests/test_catalogue_brand_migration_postgres_live.py::test_postgres_0032_remaps_wiki_brand_integer_to_catalogue_brand",
            "extensions/commerce/tests/harvester/test_currency.py::DealerSourceCurrencyRateTest::test_dealer_delete_cascades",
            "extensions/commerce/tests/test_harvester_contract_upgrade_postgres_live.py::test_populated_harvester_upgrade_0035_to_0038_preserves_site_link_and_retires_legacy_terms",
            "extensions/commerce/tests/test_harvester_contract_upgrade_postgres_live.py::test_partially_recorded_legacy_tail_converges_on_canonical_0038",
        ),
        "rag": ("extensions/rag/tests/integration_live/test_postgres_fixture_transfer.py",),
    }
    variable = variables[owner]
    configured = os.environ.get(variable, "").strip()
    context = (
        postgres_factory(user="contextunity", password="contextunity_dev", database="contextunity")
        if owner == "brain" and not configured
        else postgres_factory()
        if not configured
        else nullcontext(configured)
    )
    with context as dsn:
        environment = os.environ.copy()
        environment.update(
            {
                variable: dsn,
                "CU_REQUIRE_LIVE": "1",
                "UV_CACHE_DIR": environment.get("UV_CACHE_DIR", "/tmp/contextunity-uv-cache"),
            }
        )
        if owner == "brain":
            environment["POSTGRES_DSN"] = dsn
        code = required_test((*nodes[owner], "-m", "integration_live"), environment)
        if code or owner != "brain":
            return code
        migration_environment = environment.copy()
        migration_environment.pop("BRAIN_TEST_DSN", None)
        migration_environment.pop("POSTGRES_DSN", None)
        return required_test(
            (
                "tests/integration/brain/test_migration_image_contract.py::test_brain_migrate_resolved_image_has_alembic",
                "-m",
                "integration and integration_live",
            ),
            migration_environment,
        )


def run_live_router(
    *, docker_command: DockerCommand, required_test: Callable[[Sequence[str], dict[str, str]], int]
) -> int:
    """Run the Redis-backed Router gate."""
    services = docker_command("compose", "ps", "--all", "--services", capture=True)
    if services.returncode:
        raise RuntimeError("Compose Redis state is unavailable")
    preexisting = "redis" in services.stdout.splitlines()
    if docker_command("compose", "up", "-d", "redis").returncode:
        raise RuntimeError("Compose Redis is unavailable")
    try:
        environment = os.environ.copy()
        redis_url = f"redis://127.0.0.1:{environment.get('REDIS_PORT', '6379')}/0"
        environment.update(REDIS_URL=redis_url, CU_TEST_REDIS_URL=redis_url, REDIS_ENABLED="1", CU_TEST_ALLOW_REDIS="1")
        return required_test(
            (
                "tests/integration/test_router_redis_checkpoint_saver_roundtrip.py",
                "tests/integration/test_router_registration_redis_roundtrip.py",
                "tests/integration/test_router_registration_push_live.py",
                "tests/integration_inproc/test_router_inproc_grpc.py",
                "tests/integration/router",
                "-m",
                "integration_live and not slow",
            ),
            environment,
        )
    finally:
        if not preexisting:
            docker_command("compose", "rm", "--stop", "--force", "redis")


def run_live_worker(*, run_command: RunCommand) -> int:
    """Run the worker live-network gate with explicit credentials."""
    if os.environ.get("CU_COMPOSE_E2E") != "1" or not os.environ.get("CU_PLATFORM_SECRET"):
        raise RuntimeError("Worker live gate requires CU_COMPOSE_E2E=1 and CU_PLATFORM_SECRET")
    environment = os.environ.copy()
    environment.pop("BRAIN_TEST_DSN", None)
    environment.pop("POSTGRES_DSN", None)
    return run_command(
        [
            "bash",
            str(ROOT / "infrastructure/docker/pytest-network.sh"),
            "--worker-live-runtime-env",
            "tests/integration/worker/test_live_runtime_execution.py",
            "-q",
            "--tb=line",
            "--strict-markers",
            f"--timeout={os.environ.get('CU_PYTEST_TIMEOUT_SECONDS', '60')}",
        ],
        environment=environment,
    )
