"""contextunity.zero QA Bulk Runner — concurrent prompt testing.

Send a set of prompts through the privacy proxy pipeline concurrently,
collect responses, and validate that no PII leaks through.

Use cases:
- QA testing: verify anonymization quality across a prompt suite
- Load testing: measure proxy latency under concurrent load
- Regression testing: detect PII leaks before deploy

Usage:
    from contextunity.zero.qa import BulkRunner, PromptCase

    cases = [
        PromptCase(name="phone-test", prompt="Зателефонуйте +380501234567"),
        PromptCase(name="email-test", prompt="Пишіть на test@example.com"),
        PromptCase(name="name-test", prompt="Доктор Іваненко призначив лікування"),
    ]

    runner = BulkRunner(middleware=middleware)
    report = await runner.run(cases, concurrency=5)

    for result in report.results:
        print(f"{result.name}: leaked={result.pii_leaked}, latency={result.latency_ms:.0f}ms")
"""

from __future__ import annotations

import asyncio
import time
from dataclasses import dataclass, field
from typing import Any, Awaitable, Callable

from contextunity.core import get_context_unit_logger
from contextunity.zero.middleware import PrivacyMiddleware

logger = get_context_unit_logger(__name__)

__all__ = ["BulkRunner", "BulkReport", "PromptCase", "PromptResult"]

# Type for an async LLM call function: (prompt: str, **kwargs) -> str
LLMCallable = Callable[..., Awaitable[str]]


@dataclass
class PromptCase:
    """A single test case for bulk sending.

    Attributes:
        name: Human-readable name for this case.
        prompt: The raw prompt text (may contain PII).
        pii_values: Optional list of PII strings that MUST NOT appear in the
                    anonymized prompt sent to the LLM.
        expected_in_response: Optional strings that SHOULD appear in restored response.
        metadata: Any extra data to tag this case with.
    """

    name: str
    prompt: str
    pii_values: list[str] = field(default_factory=list)
    expected_in_response: list[str] = field(default_factory=list)
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass
class PromptResult:
    """Result of a single prompt case execution.

    Attributes:
        name: Name of the prompt case.
        success: True if no errors occurred.
        pii_leaked: True if any PII appeared in the anonymized prompt.
        leaked_values: Which PII values were found in the anonymized output.
        latency_ms: End-to-end latency in milliseconds.
        entities_masked: Number of PII entities masked.
        anonymized_prompt: The prompt as sent to LLM (should be PII-free).
        response: The final restored response.
        error: Error message if something failed.
    """

    name: str
    success: bool = True
    pii_leaked: bool = False
    leaked_values: list[str] = field(default_factory=list)
    latency_ms: float = 0.0
    entities_masked: int = 0
    anonymized_prompt: str = ""
    response: str = ""
    error: str = ""


@dataclass
class BulkReport:
    """Report from a bulk prompt run.

    Attributes:
        results: Individual results for each prompt case.
        total_cases: Total number of cases.
        passed: Number of cases with no PII leaks and no errors.
        failed: Number of cases with PII leaks or errors.
        total_latency_ms: Sum of all latencies.
        avg_latency_ms: Average latency per case.
        pii_leak_count: Number of cases where PII leaked through.
    """

    results: list[PromptResult] = field(default_factory=list)
    total_cases: int = 0
    passed: int = 0
    failed: int = 0
    total_latency_ms: float = 0.0
    avg_latency_ms: float = 0.0
    pii_leak_count: int = 0

    def summary(self) -> str:
        """One-line summary."""
        return (
            f"BulkReport: {self.passed}/{self.total_cases} passed, "
            f"{self.pii_leak_count} PII leaks, "
            f"avg latency {self.avg_latency_ms:.0f}ms"
        )


class BulkRunner:
    """Run a set of prompts concurrently through the privacy pipeline.

    Args:
        middleware: PrivacyMiddleware instance (with masking config).
    """

    def __init__(self, middleware: PrivacyMiddleware) -> None:
        self._middleware = middleware

    async def run(
        self,
        cases: list[PromptCase],
        llm_call: LLMCallable,
        *,
        concurrency: int = 5,
        persona_name: str | None = None,
    ) -> BulkReport:
        """Run all cases concurrently with bounded parallelism.

        Args:
            cases: List of prompt cases to execute.
            llm_call: Async LLM function.
            concurrency: Max concurrent calls.
            persona_name: Persona to use for all calls.

        Returns:
            BulkReport with aggregated results.
        """
        semaphore = asyncio.Semaphore(concurrency)

        async def _run_one(case: PromptCase) -> PromptResult:
            async with semaphore:
                return await self._execute_case(case, llm_call, persona_name)

        tasks = [asyncio.create_task(_run_one(c)) for c in cases]
        results = await asyncio.gather(*tasks, return_exceptions=True)

        report = BulkReport(total_cases=len(cases))

        for i, result in enumerate(results):
            if isinstance(result, BaseException):
                pr = PromptResult(
                    name=cases[i].name,
                    success=False,
                    error=str(result),
                )
            else:
                pr = result

            report.results.append(pr)
            report.total_latency_ms += pr.latency_ms

            if pr.success and not pr.pii_leaked:
                report.passed += 1
            else:
                report.failed += 1

            if pr.pii_leaked:
                report.pii_leak_count += 1

        if report.total_cases > 0:
            report.avg_latency_ms = report.total_latency_ms / report.total_cases

        logger.info(report.summary())
        return report

    async def _execute_case(
        self,
        case: PromptCase,
        llm_call: LLMCallable,
        persona_name: str | None,
    ) -> PromptResult:
        """Execute a single prompt case through the pipeline."""
        start = time.perf_counter()

        try:
            response, ctx = await self._middleware.process(
                prompt=case.prompt,
                llm_call=llm_call,
                persona_name=persona_name,
            )
        except Exception as e:
            elapsed = (time.perf_counter() - start) * 1000
            return PromptResult(
                name=case.name,
                success=False,
                latency_ms=elapsed,
                error=str(e),
            )

        elapsed = (time.perf_counter() - start) * 1000

        # Check for PII leaks in the anonymized prompt
        leaked: list[str] = []
        if case.pii_values:
            anonymized = ctx.anonymized_prompt or ctx.final_prompt
            for pii in case.pii_values:
                if pii in anonymized:
                    leaked.append(pii)

        entities = ctx.anonymization.entities_masked if ctx.anonymization else 0

        return PromptResult(
            name=case.name,
            success=True,
            pii_leaked=bool(leaked),
            leaked_values=leaked,
            latency_ms=elapsed,
            entities_masked=entities,
            anonymized_prompt=ctx.anonymized_prompt,
            response=response,
        )
