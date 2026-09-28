"""Release mirror gates and third-party Action pinning contracts."""

from __future__ import annotations

import re
from pathlib import Path

import pytest
import yaml
from contextunity.core.types import is_object_dict, is_object_list

pytestmark = pytest.mark.contract

_WORKFLOW = Path(__file__).resolve().parents[2] / ".github" / "workflows" / "ci.yml"
_SERVICES = ("contextcore", "contextbrain", "contextrouter", "contextworker")
_PUSH_ACTION = "cpina/github-action-push-to-another-repository"
_PINNED_REVISION = "55306faa4ed53b815ae49e564af8cfb359d32ae2"


def _mapping(value: object) -> dict[str, object]:
    assert is_object_dict(value)
    return value


def _sequence(value: object) -> list[object]:
    assert is_object_list(value)
    return value


def _jobs() -> dict[str, object]:
    workflow: object = yaml.safe_load(_WORKFLOW.read_text(encoding="utf-8"))
    return _mapping(_mapping(workflow)["jobs"])


@pytest.mark.parametrize("service", _SERVICES)
def test_service_mirror_requires_all_successful_gates(service: str) -> None:
    """A changed service can mirror only after every required quality gate succeeds."""
    job = _mapping(_jobs()[f"mirror-{service}"])
    assert set(_sequence(job["needs"])) == {"changes", "lint", "typecheck", "integration"}
    condition = job["if"]
    assert isinstance(condition, str)
    conjuncts = {term.strip() for term in re.sub(r"\s+", " ", condition).split(" && ")}
    assert conjuncts == {
        "always()",
        "!cancelled()",
        "github.ref == 'refs/heads/main'",
        "github.event_name == 'push'",
        f"needs.changes.outputs.{service} == 'true'",
        "needs.lint.result == 'success'",
        "needs.typecheck.result == 'success'",
        "needs.integration.result == 'success'",
    }


def test_all_mirror_push_actions_use_reviewed_commit() -> None:
    """Every credentialed mirror step loads a fixed, reviewed Action revision."""
    pushes: list[str] = []
    for job_value in _jobs().values():
        job = _mapping(job_value)
        for step_value in _sequence(job.get("steps", [])):
            step = _mapping(step_value)
            action = step.get("uses")
            if isinstance(action, str) and action.startswith(_PUSH_ACTION):
                pushes.append(action)
    assert len(pushes) == 5
    assert all(action == f"{_PUSH_ACTION}@{_PINNED_REVISION}" for action in pushes)
    assert re.fullmatch(r"[0-9a-f]{40}", _PINNED_REVISION)


def test_docs_mirror_retains_independent_build() -> None:
    """A documentation-only change still builds before its own mirror push."""
    job = _mapping(_jobs()["deploy-docs"])
    assert _sequence(job["needs"]) == ["changes"]
    condition = job["if"]
    assert isinstance(condition, str)
    assert "needs.changes.outputs.docs == 'true'" in condition
    steps = [_mapping(step) for step in _sequence(job["steps"])]
    build_index = next(i for i, step in enumerate(steps) if step.get("run") == "pnpm run build")
    push_index = next(i for i, step in enumerate(steps) if step.get("uses") == f"{_PUSH_ACTION}@{_PINNED_REVISION}")
    assert build_index < push_index
