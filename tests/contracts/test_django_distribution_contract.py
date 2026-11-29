from __future__ import annotations

import hashlib
import json
import shutil
import subprocess
import sys
import tomllib
import zipfile
from pathlib import Path

import pytest

pytestmark = pytest.mark.contract


def test_contextunity_django_wheel_ships_typed_public_api(tmp_path: Path) -> None:
    """Build the Django distribution and verify its installed typing surface."""
    repo_root = Path(__file__).resolve().parents[2]
    package_root = repo_root / "packages/django/src/contextunity/django"
    output_dir = tmp_path / "dist"
    output_dir.mkdir()

    build = subprocess.run(
        [
            "uv",
            "build",
            "--package",
            "contextunity-django",
            "--wheel",
            "--out-dir",
            str(output_dir),
        ],
        cwd=repo_root,
        capture_output=True,
        check=False,
        text=True,
    )
    assert build.returncode == 0, f"Django wheel build failed:\n{build.stdout}\n{build.stderr}"

    core_build = subprocess.run(
        [
            "uv",
            "build",
            "--package",
            "contextunity-core",
            "--wheel",
            "--out-dir",
            str(output_dir),
        ],
        cwd=repo_root,
        capture_output=True,
        check=False,
        text=True,
    )
    assert core_build.returncode == 0, f"Core wheel build failed:\n{core_build.stdout}\n{core_build.stderr}"

    wheels = list(output_dir.glob("contextunity_django-*.whl"))
    assert len(wheels) == 1, f"Expected one contextunity-django wheel, found {wheels}"
    wheel = wheels[0]
    core_wheels = list(output_dir.glob("contextunity_core-*.whl"))
    assert len(core_wheels) == 1, f"Expected one contextunity-core wheel, found {core_wheels}"
    core_wheel = core_wheels[0]
    wheel_digest = hashlib.sha256(wheel.read_bytes()).hexdigest()
    assert len(wheel_digest) == 64

    required_files = {
        "contextunity/django/__init__.py",
        "contextunity/django/client.py",
        "contextunity/django/py.typed",
    }
    required_files.update(
        f"contextunity/django/{path.relative_to(package_root).as_posix()}" for path in package_root.rglob("*.pyi")
    )
    with zipfile.ZipFile(wheel) as archive:
        packaged_files = set(archive.namelist())
        metadata_paths = [path for path in packaged_files if path.endswith(".dist-info/METADATA")]
        assert len(metadata_paths) == 1, f"Expected one wheel METADATA file, found {metadata_paths}"
        metadata = archive.read(metadata_paths[0]).decode("utf-8")

    assert required_files <= packaged_files, (
        f"Django wheel is missing typed public API files: {sorted(required_files - packaged_files)}"
    )
    expected_version = tomllib.loads((repo_root / "packages/django/pyproject.toml").read_text(encoding="utf-8"))[
        "project"
    ]["version"]
    assert "Name: contextunity-django\n" in metadata
    assert f"Version: {expected_version}\n" in metadata
    assert not any(path.startswith("types/django/") for path in packaged_files), (
        "The Django wheel must not ship the monorepo typing bundle"
    )

    installed_site = tmp_path / "installed-site"
    install = subprocess.run(
        [
            "uv",
            "pip",
            "install",
            "--no-deps",
            "--target",
            str(installed_site),
            str(core_wheel),
            str(wheel),
        ],
        cwd=repo_root,
        capture_output=True,
        check=False,
        text=True,
    )
    assert install.returncode == 0, f"Django wheel install failed:\n{install.stdout}\n{install.stderr}"

    consumer = tmp_path / "consumer.py"
    consumer.write_text(
        """from contextunity.django import ContextUnityClient, contextunity_client
from django.http import HttpRequest


def typed_consumer(request: HttpRequest) -> ContextUnityClient:
    return contextunity_client(request=request)
""",
        encoding="utf-8",
    )
    config = tmp_path / "pyrightconfig.json"
    config.write_text(
        json.dumps(
            {
                "include": [str(consumer)],
                "pythonVersion": "3.13",
                "typeCheckingMode": "strict",
                "extraPaths": [str(installed_site)],
            }
        ),
        encoding="utf-8",
    )
    venv_basedpyright = Path(sys.executable).parent / "basedpyright"
    basedpyright = str(venv_basedpyright) if venv_basedpyright.is_file() else shutil.which("basedpyright")
    assert basedpyright is not None, "basedpyright executable is required for installed-wheel typing verification"
    type_check = subprocess.run(
        [
            basedpyright,
            "--project",
            str(config),
            "--pythonpath",
            sys.executable,
        ],
        cwd=repo_root,
        capture_output=True,
        check=False,
        text=True,
    )
    assert type_check.returncode == 0, (
        f"Installed Django wheel type check failed:\n{type_check.stdout}\n{type_check.stderr}"
    )
    print(f"WHEEL_PROOF filename={wheel.name} sha256={wheel_digest} py.typed=present version={expected_version}")
