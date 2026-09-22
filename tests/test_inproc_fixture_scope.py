"""Regression coverage for in-process fixture registration scope."""

_INPROC_TARGET = (
    "tests/integration_inproc/test_get_traces_user_binding_inproc.py::test_get_traces_owner_works_and_cross_user_denied"
)
_ROUTER_TARGET = (
    "tests/integration/router/test_toon_evaluation_live.py::"
    "test_live_toon_evaluation_rejects_invalid_opt_in_without_calls"
)


def test_combined_router_and_inproc_collection_scopes_auth_isolation() -> None:
    """Only the Brain-fixture consumer receives the named plugin's auth reset."""
    import os

    environment = os.environ.copy()
    environment.pop("TOON_EVAL_LIVE", None)
    from pathlib import Path

    root = Path(__file__).resolve().parents[1]
    import subprocess

    run_process = subprocess.run
    import sys

    result = run_process(
        [
            sys.executable,
            "-m",
            "pytest",
            _ROUTER_TARGET,
            _INPROC_TARGET,
            "--setup-show",
            "-q",
            "--tb=line",
        ],
        cwd=root,
        env=environment,
        text=True,
        capture_output=True,
        check=False,
    )

    output = result.stdout + result.stderr
    assert result.returncode == 0, output
    assert output.count("SETUP    F inproc_auth_env") == 1
