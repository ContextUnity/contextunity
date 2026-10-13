"""Changed-path ownership and gate selection for the repository test entrypoint."""

from __future__ import annotations

import fnmatch
import subprocess
from collections.abc import Callable, Sequence
from dataclasses import dataclass

ALL_OWNERS = (
    "core",
    "cli",
    "django",
    "brain",
    "forge",
    "router",
    "shield",
    "worker",
    "commerce",
    "rag",
    "spatial",
    "root",
)
OWNER_PREFIXES = {
    "packages/core/": "core",
    "packages/cli/": "cli",
    "packages/django/": "django",
    "services/brain/": "brain",
    "services/forge/": "forge",
    "services/router/": "router",
    "services/shield/": "shield",
    "services/worker/": "worker",
    "extensions/commerce/": "commerce",
    "extensions/rag/": "rag",
    "extensions/spatial/": "spatial",
    "tests/": "root",
    "scripts/": "root",
}
SHARED_PATTERNS = (
    "pyproject.toml",
    "uv.lock",
    ".pre-commit-config.yaml",
    "conftest.py",
    "packages/core/protos/**",
    "packages/core/src/contextunity/core/config/**",
    "packages/core/src/contextunity/core/types/**",
    "packages/core/src/contextunity/core/sdk/types/**",
)
RESOURCE_PATTERNS = {
    "brain": (
        "services/brain/alembic/**",
        "services/brain/migrations/**",
        "services/brain/src/contextunity/brain/storage/**",
        "services/brain/tests/*postgres*",
        "tests/integration/brain/postgres/**",
    ),
    "router": (
        "services/router/src/contextunity/router/cortex/checkpoint*",
        "services/router/src/contextunity/router/service/registration_*",
        "tests/integration/test_router_redis_checkpoint_saver_roundtrip.py",
        "tests/integration/test_router_registration_*.py",
        "tests/integration_inproc/test_router_inproc_grpc.py",
        "tests/integration/router/**",
    ),
    "commerce": (
        "extensions/commerce/commerce_postgres_test_settings.py",
        "extensions/commerce/src/**/migrations/**",
        "extensions/commerce/src/**/models.py",
        "extensions/commerce/src/**/models/**",
        "extensions/commerce/tests/test_taxonomy_migration_postgres_live.py",
    ),
    "rag": (
        "extensions/rag/src/contextunity/rag/db/postgres/**",
        "extensions/rag/tests/integration_live/**",
    ),
}
DOC_PREFIXES = ("docs/", ".agents/", ".kilo/", "website/")


class PushRangeUnavailable(RuntimeError):
    """The pushed revision range cannot safely identify changed resources."""


@dataclass(frozen=True)
class Selection:
    """Selected lightweight owners and live resources."""

    owners: tuple[str, ...]
    resources: tuple[str, ...]


def _matches(path: str, patterns: Sequence[str]) -> bool:
    return any(fnmatch.fnmatch(path, pattern) for pattern in patterns)


def _is_docs(path: str) -> bool:
    return path.endswith((".md", ".rst")) or path == "AGENTS.md" or path.startswith(DOC_PREFIXES)


def classify_paths(paths: Sequence[str], *, all_lightweight: bool) -> Selection:
    """Map changed paths to lightweight owners and opt-in heavy gates."""
    owners: set[str] = set()
    resources = {
        name for name, patterns in RESOURCE_PATTERNS.items() if any(_matches(path, patterns) for path in paths)
    }
    unknown = False
    for path in paths:
        if _is_docs(path):
            continue
        if _matches(path, SHARED_PATTERNS):
            unknown = True
            continue
        owner = next((name for prefix, name in OWNER_PREFIXES.items() if path.startswith(prefix)), None)
        if owner is None:
            unknown = True
        else:
            owners.add(owner)
    if all_lightweight or unknown:
        owners = set(ALL_OWNERS)
    return Selection(
        tuple(owner for owner in ALL_OWNERS if owner in owners),
        tuple(name for name in RESOURCE_PATTERNS if name in resources),
    )


def select_staged_paths(git_lines: Callable[..., list[str]]) -> list[str]:
    """Return staged changed paths through the supplied Git boundary."""
    return git_lines("diff", "--cached", "--name-only", "--diff-filter=ACMRT")


def select_push_paths(payload: str, git_lines: Callable[..., list[str]]) -> list[str]:
    """Return paths covered by a Git pre-push update payload or local fallback."""
    if payload.strip():
        paths: set[str] = set()
        zero = "0" * 40
        try:
            for line in payload.splitlines():
                local_ref, local_sha, remote_ref, remote_sha = line.split()
                del local_ref, remote_ref
                if local_sha == zero:
                    continue
                if remote_sha == zero:
                    raise ValueError("new remote ref has no safe baseline")
                paths.update(git_lines("diff", "--name-only", remote_sha, local_sha))
        except (subprocess.CalledProcessError, ValueError) as error:
            raise PushRangeUnavailable("pushed revision range is unavailable") from error
        return sorted(paths)
    try:
        return sorted(
            set(
                git_lines("diff", "--name-only", "HEAD")
                + git_lines("diff", "--cached", "--name-only")
                + git_lines("ls-files", "--others", "--exclude-standard")
            )
        )
    except subprocess.CalledProcessError as error:
        raise PushRangeUnavailable("local changed paths are unavailable") from error
