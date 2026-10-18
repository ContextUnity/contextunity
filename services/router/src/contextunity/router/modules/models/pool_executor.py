"""Execute typed model candidates using a declared pool strategy."""

from __future__ import annotations

import asyncio
import random
from collections.abc import Awaitable, Callable, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Generic, TypeVar

from contextunity.core.manifest.router import RetryPolicy

from .base import BaseModel
from .retry_executor import RetryExecutor
from .types import ModelExhaustedError, ModelPoolStrategy, ModelQuotaExhaustedError

_ResultT = TypeVar("_ResultT")


@dataclass(frozen=True, slots=True)
class _CandidateSucceeded(Generic[_ResultT]):
    """Hold a candidate's successful value, including exception-shaped values."""

    value: _ResultT


@dataclass(frozen=True, slots=True)
class _CandidateFailed:
    """Hold an exception raised by one candidate operation."""

    error: Exception


_CandidateOutcome = _CandidateSucceeded[_ResultT] | _CandidateFailed


@dataclass(frozen=True, slots=True)
class ModelPoolCandidate:
    """Bind one resolved model to its candidate identity and runtime settings."""

    candidate_id: str
    model: BaseModel
    settings: Mapping[str, object] = field(default_factory=dict[str, object])


class ModelPoolExecutor:
    """Execute model pool candidates according to their declared strategy."""

    def __init__(self, retry_executor: RetryExecutor | None = None) -> None:
        """Use the supplied retry executor or create one with async jittered waits."""
        self._retry_executor = retry_executor or RetryExecutor(
            sleep=asyncio.sleep,
            uniform=random.uniform,
        )

    async def execute(
        self,
        candidates: Sequence[ModelPoolCandidate],
        *,
        strategy: ModelPoolStrategy,
        retry_policy: RetryPolicy,
        operation: Callable[[ModelPoolCandidate], Awaitable[_ResultT]],
    ) -> _ResultT | Mapping[str, _ResultT | Exception]:
        """Execute model candidates according to the strategy and retry policy.

        The callback receives the complete candidate, keeping its resolved model
        and candidate-local settings together for every attempt. Direct execution
        requires one candidate. Fallback advances after retryable exhaustion and
        quota exhaustion, first-win races candidates and cancels losing tasks,
        and parallel returns each candidate's result or exception by identity.

        Raises:
            ValueError: If the candidate set, candidate identities, or strategy is invalid.
            Exception: If direct execution or fallback encounters a fatal error.
            ModelExhaustedError: If fallback or first-win has no successful candidate.
            asyncio.CancelledError: If the caller cancels concurrent execution.
        """
        candidate_list = tuple(candidates)
        if strategy not in {"direct", "fallback", "first_win", "parallel"}:
            raise ValueError(f"Unknown model pool strategy: {strategy!r}")
        if not candidate_list:
            raise ValueError("A model pool requires at least one candidate")
        candidate_ids = tuple(candidate.candidate_id for candidate in candidate_list)
        if len(set(candidate_ids)) != len(candidate_ids):
            raise ValueError("Model pool requires unique candidate_id values")
        if strategy == "direct" and len(candidate_list) != 1:
            raise ValueError("The direct model pool strategy requires exactly one candidate")

        if strategy == "direct":
            return await self._execute_candidate(candidate_list[0], retry_policy, operation)
        if strategy == "fallback":
            return await self._execute_fallback(candidate_list, retry_policy, operation)
        if strategy == "first_win":
            return await self._execute_first_win(candidate_list, retry_policy, operation)
        return await self._execute_parallel(candidate_list, retry_policy, operation)

    async def _execute_candidate(
        self,
        candidate: ModelPoolCandidate,
        retry_policy: RetryPolicy,
        operation: Callable[[ModelPoolCandidate], Awaitable[_ResultT]],
    ) -> _ResultT:
        """Run one candidate callback through the shared retry boundary."""
        return await self._retry_executor.execute(
            model=candidate.model,
            operation=lambda: operation(candidate),
            policy=retry_policy,
        )

    async def _execute_fallback(
        self,
        candidates: Sequence[ModelPoolCandidate],
        retry_policy: RetryPolicy,
        operation: Callable[[ModelPoolCandidate], Awaitable[_ResultT]],
    ) -> _ResultT:
        """Try candidates in order after each retryable or quota failure."""
        last_error: Exception | None = None
        for candidate in candidates:
            try:
                return await self._execute_candidate(candidate, retry_policy, operation)
            except Exception as error:
                if not isinstance(
                    error, ModelQuotaExhaustedError
                ) and not candidate.model.is_retryable(error, retry_policy):
                    raise
                last_error = error

        exhausted = ModelExhaustedError(
            f"All model pool candidates failed ({len(candidates)} candidates exhausted)"
        )
        if last_error is not None:
            raise exhausted from last_error
        raise exhausted

    async def _execute_first_win(
        self,
        candidates: Sequence[ModelPoolCandidate],
        retry_policy: RetryPolicy,
        operation: Callable[[ModelPoolCandidate], Awaitable[_ResultT]],
    ) -> _ResultT:
        """Return the first successful concurrent result and drain losing tasks."""
        tasks = [
            asyncio.create_task(self._try_candidate(candidate, retry_policy, operation))
            for candidate in candidates
        ]
        task_order = {task: index for index, task in enumerate(tasks)}
        pending = set(tasks)
        try:
            while pending:
                completed, pending = await asyncio.wait(
                    pending,
                    return_when=asyncio.FIRST_COMPLETED,
                )
                for task in sorted(completed, key=task_order.__getitem__):
                    candidate_outcome = task.result()
                    if isinstance(candidate_outcome, _CandidateSucceeded):
                        await self._cancel_and_drain(
                            [other for other in tasks if other is not task]
                        )
                        return candidate_outcome.value
        except BaseException:
            await self._cancel_and_drain(tasks)
            raise

        raise ModelExhaustedError(
            f"All model pool candidates failed ({len(candidates)} candidates exhausted)"
        )

    async def _execute_parallel(
        self,
        candidates: Sequence[ModelPoolCandidate],
        retry_policy: RetryPolicy,
        operation: Callable[[ModelPoolCandidate], Awaitable[_ResultT]],
    ) -> Mapping[str, _ResultT | Exception]:
        """Return every concurrent candidate outcome keyed by candidate identity."""
        tasks = [
            asyncio.create_task(self._try_candidate(candidate, retry_policy, operation))
            for candidate in candidates
        ]
        try:
            outcomes = await asyncio.gather(*tasks)
        except BaseException:
            await self._cancel_and_drain(tasks)
            raise
        results: dict[str, _ResultT | Exception] = {}
        for candidate, outcome in zip(candidates, outcomes, strict=True):
            results[candidate.candidate_id] = (
                outcome.value if isinstance(outcome, _CandidateSucceeded) else outcome.error
            )
        return results

    async def _try_candidate(
        self,
        candidate: ModelPoolCandidate,
        retry_policy: RetryPolicy,
        operation: Callable[[ModelPoolCandidate], Awaitable[_ResultT]],
    ) -> _CandidateOutcome[_ResultT]:
        """Return a candidate result or exception while propagating cancellation."""
        try:
            return _CandidateSucceeded(
                await self._execute_candidate(candidate, retry_policy, operation)
            )
        except Exception as error:
            return _CandidateFailed(error)

    @staticmethod
    async def _cancel_and_drain(
        tasks: Sequence[asyncio.Task[_CandidateOutcome[_ResultT]]],
    ) -> None:
        """Cancel unfinished candidate tasks and wait for all terminal states."""
        for task in tasks:
            if not task.done():
                task.cancel()
        if tasks:
            await asyncio.gather(*tasks, return_exceptions=True)
