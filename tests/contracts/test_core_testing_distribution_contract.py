"""Contract proofs for the published ``contextunity.core.testing`` SDK and its lint guard."""

from __future__ import annotations

import importlib.metadata as importlib_metadata
import importlib.util
import os
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path

import pytest
from packaging.requirements import Requirement

from ._architecture_scan import MONOREPO_ROOT

pytestmark = pytest.mark.contract

_SAMPLE_EXTENSION_TEST = """
import importlib
import sys
from pathlib import Path

sys.path[:0] = sys.argv[1:3]

import contextunity.core as core
from contextunity.core.sdk import identity
from contextunity.core.testing import (
    ManifestBundleBuilder,
    mint_project_token,
    project_auth,
    terminal_trace,
    terminal_trace_with_artifact_user,
)

assert core.__file__ is not None
assert Path(core.__file__).resolve().is_relative_to(Path(sys.argv[1]).resolve())

for forbidden in (
    "contextunity.router",
    "contextunity.brain",
    "contextunity.cli",
    "contextunity.django",
    "contextunity.shield",
    "contextunity.worker",
    "contextunity.forge",
    "tests",
    "services",
):
    try:
        importlib.import_module(forbidden)
    except ModuleNotFoundError:
        pass
    else:
        raise AssertionError(f"forbidden workspace import succeeded: {forbidden}")

builder = ManifestBundleBuilder().with_project("ext-proj").with_services({"shield": {"enabled": True}})
bundle = builder.build()
assert bundle["services"] == {"shield": {"enabled": True}}
assert len(builder.content_hash()) == 64

trace = terminal_trace(tenant_id="t1", user_id="u1", status="succeeded")
assert trace["tenant_id"] == "t1"
assert len(trace["digest"]) == 64

artifact_trace = terminal_trace_with_artifact_user(tenant_id="t1", trace_user_id="u1", artifact_user_id="u2")
assert artifact_trace["steps"][0]["artifact_ref"]["identity"]["user_id"] == "u2"

with project_auth(project_id="ext-proj", secret="ext-secret", allowed_tenants=("t1",)) as tokens:
    token = mint_project_token(permissions=("tools:execute",), builder=tokens)
    tokens.verify(token, required_permission="tools:execute")
assert identity.get_project_id() == ""
"""


def _link_core_dependency_closure(metadata_text: str, deps_site: Path) -> None:
    """Symlink only Core's transitive declared third-party distributions into ``deps_site``."""
    deps_site.mkdir(parents=True, exist_ok=True)
    header_block = metadata_text.split("\n\n", 1)[0]
    queue = [
        line.removeprefix("Requires-Dist:").strip()
        for line in header_block.splitlines()
        if line.startswith("Requires-Dist:")
    ]
    seen: set[str] = set()
    while queue:
        req = Requirement(queue.pop(0))
        if req.marker is not None and not req.marker.evaluate({"extra": ""}):
            continue
        dist = importlib_metadata.distribution(req.name)
        name = (dist.metadata["Name"] or req.name).lower().replace("_", "-")
        assert not name.startswith("contextunity"), f"Core wheel must not depend on workspace package {name}"
        if name in seen:
            continue
        seen.add(name)
        for dep in dist.requires or ():
            queue.append(dep)
        for rel in dist.files or ():
            if rel.parts and rel.parts[0] == "..":
                continue
            src = Path(str(dist.locate_file(rel)))
            if not src.exists():
                continue
            dst = deps_site.joinpath(*rel.parts)
            if not dst.exists():
                dst.parent.mkdir(parents=True, exist_ok=True)
                dst.symlink_to(src)


def _find_acdd() -> str | None:
    found = shutil.which("acdd")
    if found is not None:
        return found
    local = Path.home() / ".local" / "bin" / "acdd"
    return str(local) if local.is_file() else None


def test_contextunity_core_wheel_ships_isolated_testing_sdk(tmp_path: Path) -> None:
    """Build the Core wheel offline and run an extension test isolated from workspace packages."""
    assert importlib.util.find_spec("setuptools") is not None, (
        "setuptools must be installed in the workspace environment for offline wheel builds"
    )
    core_src = tmp_path / "core_src"
    shutil.copytree(
        MONOREPO_ROOT / "packages" / "core",
        core_src,
        ignore=shutil.ignore_patterns("*.egg-info", "__pycache__", "tests", "build", "dist", ".pytest_cache"),
    )
    out_dir = tmp_path / "dist"
    out_dir.mkdir()

    build = subprocess.run(
        [
            "uv",
            "build",
            "--wheel",
            "--no-build-isolation",
            "--offline",
            "--python",
            sys.executable,
            "--out-dir",
            str(out_dir),
            str(core_src),
        ],
        cwd=tmp_path,
        capture_output=True,
        check=False,
        text=True,
    )
    assert build.returncode == 0, f"Core wheel build failed:\n{build.stdout}\n{build.stderr}"
    wheels = list(out_dir.glob("contextunity_core-*.whl"))
    assert len(wheels) == 1, f"Expected one contextunity-core wheel, found {wheels}"
    wheel = wheels[0]

    with zipfile.ZipFile(wheel) as archive:
        packaged = set(archive.namelist())
        metadata_paths = [path for path in packaged if path.endswith(".dist-info/METADATA")]
        assert len(metadata_paths) == 1, f"Expected one METADATA file, found {metadata_paths}"
        metadata_text = archive.read(metadata_paths[0]).decode("utf-8")
    assert {
        "contextunity/core/py.typed",
        "contextunity/core/testing/__init__.py",
        "contextunity/core/testing/auth.py",
        "contextunity/core/testing/bundle.py",
        "contextunity/core/testing/traces.py",
    } <= packaged

    installed_site = tmp_path / "installed_site"
    install = subprocess.run(
        ["uv", "pip", "install", "--offline", "--no-deps", "--target", str(installed_site), str(wheel)],
        cwd=tmp_path,
        capture_output=True,
        check=False,
        text=True,
    )
    assert install.returncode == 0, f"Core wheel install failed:\n{install.stdout}\n{install.stderr}"

    deps_site = tmp_path / "deps_site"
    _link_core_dependency_closure(metadata_text, deps_site)

    sample = tmp_path / "extension_sample_test.py"
    sample.write_text(_SAMPLE_EXTENSION_TEST, encoding="utf-8")
    child_env = {"PATH": os.environ.get("PATH", ""), "HOME": str(tmp_path)}
    child = subprocess.run(
        [sys.executable, "-I", "-S", str(sample), str(installed_site), str(deps_site)],
        cwd=tmp_path,
        env=child_env,
        capture_output=True,
        check=False,
        text=True,
    )
    assert child.returncode == 0, f"Isolated extension test failed:\n{child.stdout}\n{child.stderr}"


def test_extension_sdk_boundary_lint_rejects_production_import(tmp_path: Path) -> None:
    """INV-TEST-EXTENSION-SDK-BOUNDARY rejects production imports of contextunity.core.testing."""
    acdd_bin = _find_acdd()
    if acdd_bin is None:
        if os.environ.get("CU_REQUIRE_ACDD") == "1":
            pytest.fail("acdd binary not found while CU_REQUIRE_ACDD=1")
        pytest.skip("acdd binary not installed")

    shutil.copytree(MONOREPO_ROOT / ".acdd" / "lint", tmp_path / ".acdd" / "lint")
    (tmp_path / "acdd.yaml").write_text(
        "preset: full\nlint_dirs:\n  - .acdd/lint\nroots:\n  - packages\n  - services\n",
        encoding="utf-8",
    )
    testing_init = tmp_path / "packages/core/src/contextunity/core/testing/__init__.py"
    testing_init.parent.mkdir(parents=True)
    testing_init.write_text("X = 1\n", encoding="utf-8")
    prod_mod = tmp_path / "services/router/src/contextunity/router/sample.py"
    prod_mod.parent.mkdir(parents=True)

    clean_env = {k: v for k, v in os.environ.items() if k not in {"ACDD_WORKSPACE_ROOT", "ACDD_WORKTREE", "ACDD_RUN"}}

    def run_lint() -> subprocess.CompletedProcess[str]:
        built = subprocess.run([acdd_bin, "build"], cwd=tmp_path, env=clean_env, capture_output=True, text=True)
        assert built.returncode == 0, f"acdd build failed:\n{built.stdout}\n{built.stderr}"
        return subprocess.run(
            [acdd_bin, "lint", "--categories", "arch", "--severity", "error"],
            cwd=tmp_path,
            env=clean_env,
            capture_output=True,
            check=False,
            text=True,
        )

    prod_mod.write_text("from contextunity.core.testing import X\n", encoding="utf-8")
    bad = run_lint()
    assert bad.returncode != 0
    assert "INV-TEST-EXTENSION-SDK-BOUNDARY" in f"{bad.stdout}\n{bad.stderr}"

    prod_mod.write_text("X = 1\n", encoding="utf-8")
    good = run_lint()
    assert good.returncode == 0, f"Clean module failed arch lint:\n{good.stdout}\n{good.stderr}"
