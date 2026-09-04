"""Shared filesystem roots for architecture-conformance scanners."""

from __future__ import annotations

from pathlib import Path

MONOREPO_ROOT = Path(__file__).resolve().parents[2]
SERVICES_DIR = MONOREPO_ROOT / "services"
EXTENSIONS_DIR = MONOREPO_ROOT / "extensions"
PACKAGES_DIR = MONOREPO_ROOT / "packages"

SERVICE_NAMES = [
    "brain",
    "router",
    "shield",
    "view",
    "worker",
    "zero",
    "spatial",
    "workshop",
]

EXTENSION_NAMES = [
    "commerce",
    "rag",
    "django-grid",
]

PACKAGE_NAMES = [
    "core",
    "cli",
]

EXCLUDE_PATTERNS = {
    "__pycache__",
    ".pyc",
    "node_modules",
    ".git",
    "migrations",
    "_pb2.py",
    "_pb2_grpc.py",
}


def collect_python_files(src_dir: Path) -> list[Path]:
    """Recursively collect non-generated Python files under src_dir."""
    if not src_dir.exists():
        return []
    files: list[Path] = []
    for path in src_dir.rglob("*.py"):
        if any(excl in str(path) for excl in EXCLUDE_PATTERNS):
            continue
        files.append(path)
    return files


def python_files_for_service(service_name: str) -> list[Path]:
    """Return src Python files for one service."""
    return collect_python_files(SERVICES_DIR / service_name / "src")


def all_source_python_files() -> list[Path]:
    """Return Python sources across services, extensions, and packages."""
    all_files: list[Path] = []
    for service in SERVICE_NAMES:
        all_files.extend(python_files_for_service(service))
    for ext in EXTENSION_NAMES:
        all_files.extend(collect_python_files(EXTENSIONS_DIR / ext / "src"))
    for pkg in PACKAGE_NAMES:
        all_files.extend(collect_python_files(PACKAGES_DIR / pkg / "src"))
    return all_files


def all_test_python_files() -> list[Path]:
    """Return root, service, extension, and package Python tests."""
    roots = [MONOREPO_ROOT / "tests"]
    roots.extend(SERVICES_DIR / service / "tests" for service in SERVICE_NAMES)
    roots.extend(EXTENSIONS_DIR / extension / "tests" for extension in EXTENSION_NAMES)
    roots.extend(PACKAGES_DIR / package / "tests" for package in PACKAGE_NAMES)
    return sorted({path for root in roots for path in collect_python_files(root)})


def relative_to_repo(filepath: Path) -> str:
    """Return a repo-relative posix path, falling back to the raw path."""
    try:
        return filepath.relative_to(MONOREPO_ROOT).as_posix()
    except ValueError:
        return str(filepath)
