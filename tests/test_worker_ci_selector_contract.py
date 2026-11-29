"""CI selection contract for the explicit Worker live-runtime lane."""

from __future__ import annotations

from pathlib import Path

import yaml
from contextunity.core.types import is_object_dict, is_object_list

_REPO_ROOT = Path(__file__).resolve().parents[1]
_CI_WORKFLOW = _REPO_ROOT / ".github" / "workflows" / "ci.yml"
_WORKER_LIVE_RUNTIME_TEST = "tests/integration/worker/test_live_runtime_execution.py"


def _as_mapping(value: object, *, label: str) -> dict[str, object]:
    if not is_object_dict(value):
        raise TypeError(f"{label} must be a mapping")
    return value


def _as_sequence(value: object, *, label: str) -> list[object]:
    if not is_object_list(value):
        raise TypeError(f"{label} must be a sequence")
    return value


def test_root_integration_ci_excludes_worker_live_runtime_lane() -> None:
    """Keep the Docker-network Worker test out of ordinary root CI selection."""
    loaded: object = yaml.safe_load(_CI_WORKFLOW.read_text(encoding="utf-8"))
    workflow = _as_mapping(loaded, label="CI workflow")
    jobs = _as_mapping(workflow["jobs"], label="workflow jobs")
    integration_job = _as_mapping(jobs["build-integration-tests"], label="root integration job")
    steps = _as_sequence(integration_job["steps"], label="root integration steps")
    pytest_runs = [
        run
        for step in steps
        if is_object_dict(step) and isinstance((run := step.get("run")), str) and "pytest tests/integration " in run
    ]

    assert pytest_runs == [
        "uv run --all-packages pytest tests/integration tests/contracts tests/integration_inproc "
        "tests/tooling tests/test_*.py "
        "--ignore=tests/integration/worker/test_live_runtime_execution.py "
        "-m 'not integration_live' -v --tb=short --strict-markers"
    ]
    assert f"--ignore={_WORKER_LIVE_RUNTIME_TEST}" in pytest_runs[0]
    assert "tests/connectors" not in pytest_runs[0]
