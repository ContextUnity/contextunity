"""Tests for QA BulkRunner — concurrent prompt testing."""

import pytest
from contextunity.zero.config import ZeroConfig
from contextunity.zero.masking import EntityRule, MaskingConfig
from contextunity.zero.middleware import PrivacyMiddleware
from contextunity.zero.qa import BulkReport, BulkRunner, PromptCase, PromptResult


def _make_middleware() -> PrivacyMiddleware:
    """Create middleware with PII rules for testing."""
    config = MaskingConfig(
        text_entity_rules=[
            EntityRule(entity_type="phone", prefix="PHN", pattern=r"\+380\d{9}"),
            EntityRule(entity_type="name", prefix="NM", pattern=r"Іваненко"),
        ]
    )
    zero_config = ZeroConfig(
        zero_enabled=True,
        anonymize_outbound=True,
        restore_inbound=True,
    )
    return PrivacyMiddleware.from_config(masking_config=config, config=zero_config)


class TestBulkRunner:
    """Test concurrent prompt runner."""

    @pytest.mark.asyncio
    async def test_basic_run(self):
        """Run a batch of prompts and get report."""
        mw = _make_middleware()
        runner = BulkRunner(middleware=mw)

        cases = [
            PromptCase(name="clean", prompt="Привіт, як справи?"),
            PromptCase(name="phone", prompt="Телефон: +380501234567"),
            PromptCase(name="name", prompt="Доктор Іваненко"),
        ]

        async def mock_llm(prompt: str) -> str:
            return f"Відповідь: {prompt}"

        report = await runner.run(cases, mock_llm, concurrency=3)

        assert isinstance(report, BulkReport)
        assert report.total_cases == 3
        assert len(report.results) == 3
        assert report.passed == 3  # all should pass (no PII leak expected)

    @pytest.mark.asyncio
    async def test_pii_leak_detection(self):
        """Detect PII in anonymized output."""
        mw = _make_middleware()
        runner = BulkRunner(middleware=mw)

        cases = [
            PromptCase(
                name="phone-check",
                prompt="Телефон: +380501234567",
                pii_values=["+380501234567"],  # Should NOT appear in anonymized
            ),
        ]

        async def mock_llm(prompt: str) -> str:
            return "OK"

        report = await runner.run(cases, mock_llm)

        # Phone should be masked, so no leak
        assert report.pii_leak_count == 0
        assert report.passed == 1

    @pytest.mark.asyncio
    async def test_concurrent_execution(self):
        """Multiple prompts run concurrently."""
        import asyncio

        mw = _make_middleware()
        runner = BulkRunner(middleware=mw)

        call_count = 0

        async def counting_llm(prompt: str) -> str:
            nonlocal call_count
            call_count += 1
            await asyncio.sleep(0.01)
            return "response"

        cases = [PromptCase(name=f"case-{i}", prompt=f"prompt {i}") for i in range(10)]

        report = await runner.run(cases, counting_llm, concurrency=5)

        assert report.total_cases == 10
        assert call_count == 10
        assert report.passed == 10

    @pytest.mark.asyncio
    async def test_error_handling(self):
        """LLM errors are captured without crashing the batch."""
        mw = _make_middleware()
        runner = BulkRunner(middleware=mw)

        async def failing_llm(prompt: str) -> str:
            raise ValueError("LLM is down")

        cases = [PromptCase(name="fail-case", prompt="test")]
        report = await runner.run(cases, failing_llm)

        assert report.total_cases == 1
        assert report.failed == 1
        result = report.results[0]
        assert result.success is False
        assert "LLM is down" in result.error

    @pytest.mark.asyncio
    async def test_latency_tracking(self):
        """Latency is measured for each case."""
        mw = _make_middleware()
        runner = BulkRunner(middleware=mw)

        async def slow_llm(prompt: str) -> str:
            import asyncio

            await asyncio.sleep(0.05)
            return "slow"

        cases = [PromptCase(name="slow", prompt="test")]
        report = await runner.run(cases, slow_llm)

        assert report.results[0].latency_ms >= 40  # At least 40ms
        assert report.avg_latency_ms >= 40

    @pytest.mark.asyncio
    async def test_report_summary(self):
        """Report summary string is well-formed."""
        mw = _make_middleware()
        runner = BulkRunner(middleware=mw)

        async def mock_llm(prompt: str) -> str:
            return "ok"

        cases = [PromptCase(name="t", prompt="test")]
        report = await runner.run(cases, mock_llm)

        summary = report.summary()
        assert "1/1 passed" in summary
        assert "0 PII leaks" in summary


class TestPromptResult:
    """Test PromptResult dataclass."""

    def test_defaults(self):
        r = PromptResult(name="test")
        assert r.success is True
        assert r.pii_leaked is False
        assert r.error == ""
