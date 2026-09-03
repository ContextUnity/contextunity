"""Public SecurityResult model contract; remote Scan behavior is integration-owned."""

from __future__ import annotations

import pytest

from contextunity.router.modules.tools.schemas import SecurityResult


class TestSecurityResult:
    def test_clean_result(self) -> None:
        result = SecurityResult(
            success=True,
            allowed=True,
            blocked=False,
            threats=[],
            risk_score=0.0,
            severity="LOW",
            latency_ms=1.5,
        )
        assert result.get("allowed") is True
        assert result.get("blocked") is False
        assert result.get("latency_ms") == 1.5


pytestmark = pytest.mark.ordinary
