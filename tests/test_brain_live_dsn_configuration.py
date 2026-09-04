"""Contract tests for the explicit live Brain DSN pytest seam."""

from __future__ import annotations

from pathlib import Path

import pytest

pytest_plugins = ("pytester",)

_EXPLICIT_DSN = "postgresql://live-user:live-password@db.example.test:5432/live_brain"
_TESTS_CONFTEST = Path(__file__).with_name("conftest.py")


def test_brain_fixture_accepts_explicit_pytest_dsn(
    monkeypatch: pytest.MonkeyPatch,
    pytester: pytest.Pytester,
) -> None:
    """The command-line selector remains a valid live-test endpoint source."""
    monkeypatch.delenv("BRAIN_TEST_DSN", raising=False)
    pytester.makeconftest(_TESTS_CONFTEST.read_text())
    (pytester.path / "test_explicit_endpoint.py").write_text(
        f"def test_explicit_endpoint(brain_test_dsn):\n    assert brain_test_dsn == {_EXPLICIT_DSN!r}\n"
    )

    result = pytester.runpytest_subprocess(f"--brain-test-dsn={_EXPLICIT_DSN}", "-q")

    result.assert_outcomes(passed=1)


def test_brain_fixture_fails_closed_when_live_dsn_is_absent(
    monkeypatch: pytest.MonkeyPatch,
    pytester: pytest.Pytester,
) -> None:
    """CU_REQUIRE_LIVE rejects skipped live coverage without an endpoint."""
    monkeypatch.delenv("BRAIN_TEST_DSN", raising=False)
    pytester.makeconftest(_TESTS_CONFTEST.read_text() + '\nos.environ["CU_REQUIRE_LIVE"] = "1"\n')
    (pytester.path / "test_requires_live_dsn.py").write_text("def test_requires_live_dsn(brain_test_dsn): pass")

    result = pytester.runpytest_subprocess("-q")

    result.assert_outcomes(errors=1)
    assert "BRAIN_TEST_DSN is required when CU_REQUIRE_LIVE=1" in result.stdout.str()
