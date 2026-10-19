"""Execute typed model candidates using a declared pool strategy."""

from __future__ import annotations

import asyncio
import random
from collections.abc import Awaitable, Callable, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Generic, TypeVar

from contextunity.core.manifest.router import RetryPolicy

from .base import BaseModel
from .budget import (
    BudgetManager,
    BudgetReservation,
    reset_active_budget_reservation,
    set_active_budget_reservation,
)
from .retry_executor import RetryExecutor
from .types import (
    ModelBudgetExceededError,
    ModelExhaustedError,
    ModelPoolStrategy,
    ModelQuotaExhaustedError,
)

_ResultT = TypeVar("_ResultT")
_AwaitableT = TypeVar("_AwaitableT")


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
        budget_manager: BudgetManager | None = None,
        estimate_cost: Callable[[ModelPoolCandidate], int] | None = None,
    ) -> _ResultT | Mapping[str, _ResultT | Exception]:
        """Execute model candidates according to the strategy and retry policy.

        The callback receives the complete candidate, keeping its resolved model
        and candidate-local settings together for every attempt. Fallback advances
        after retryable exhaustion and quota exhaustion, first-win races candidates
        and cancels losing tasks, and parallel returns each candidate's result or
        exception by identity.

        Raises:
            ValueError: If the candidate set, candidate identities, or strategy is invalid.
            Exception: If fallback encounters a fatal error.
            ModelExhaustedError: If fallback or first-win has no successful candidate.
            asyncio.CancelledError: If the caller cancels concurrent execution.
        """
        candidate_list = tuple(candidates)
        if strategy not in {"fallback", "first_win", "parallel"}:
            raise ValueError(f"Unknown model pool strategy: {strategy!r}")
        if not candidate_list:
            raise ValueError("A model pool requires at least one candidate")
        candidate_ids = tuple(candidate.candidate_id for candidate in candidate_list)
        if len(set(candidate_ids)) != len(candidate_ids):
            raise ValueError("Model pool requires unique candidate_id values")
        if budget_manager is not None and estimate_cost is None:
            raise ModelBudgetExceededError("Model pool budget estimate is unavailable")

        if strategy == "fallback":
            return await self._execute_fallback(
                candidate_list,
                retry_policy,
                operation,
                budget_manager=budget_manager,
                estimate_cost=estimate_cost,
            )
        reservation_cancel: asyncio.CancelledError | None = None
        if budget_manager is not None and estimate_cost is not None:
            reservations, reservation_cancel = await _complete_shielded(
                self._reserve_concurrent_attempts(
                    candidate_list,
                    retry_policy,
                    budget_manager,
                    estimate_cost,
                )
            )
        else:
            reservations = None
        try:
            if reservation_cancel is not None:
                raise reservation_cancel
            if strategy == "first_win":
                return await self._execute_first_win(
                    candidate_list,
                    retry_policy,
                    operation,
                    reservations=reservations,
                )
            return await self._execute_parallel(
                candidate_list,
                retry_policy,
                operation,
                reservations=reservations,
            )
        finally:
            if reservations is not None:
                await self._reconcile_concurrent_reservations(reservations)

    async def _execute_candidate(
        self,
        candidate: ModelPoolCandidate,
        retry_policy: RetryPolicy,
        operation: Callable[[ModelPoolCandidate], Awaitable[_ResultT]],
        *,
        budget_manager: BudgetManager | None = None,
        estimate_cost: Callable[[ModelPoolCandidate], int] | None = None,
        reservations: Sequence[BudgetReservation] | None = None,
    ) -> _ResultT:
        """Run one candidate callback through the shared retry boundary."""
        if reservations is not None:
            reservation_index = 0

            async def invoke_reserved(_candidate: ModelPoolCandidate) -> _ResultT:
                nonlocal reservation_index
                if reservation_index >= len(reservations):
                    raise ModelBudgetExceededError("Model retry exceeded its reserved attempts")
                reservation = reservations[reservation_index]
                reservation_index += 1
                return await self._invoke_reserved(candidate, reservation, operation)

            try:
                return await self._retry_executor.execute(
                    model=candidate.model,
                    operation=lambda: invoke_reserved(candidate),
                    policy=retry_policy,
                )
            finally:
                for unused in reservations[reservation_index:]:
                    await unused.release()
        if budget_manager is not None and estimate_cost is not None:

            async def reserve_each_attempt(_candidate: ModelPoolCandidate) -> _ResultT:
                reservation = await budget_manager.reserve(estimate_cost(candidate))
                return await self._invoke_reserved(candidate, reservation, operation)

            return await self._retry_executor.execute(
                model=candidate.model,
                operation=lambda: reserve_each_attempt(candidate),
                policy=retry_policy,
            )
        return await self._retry_executor.execute(
            model=candidate.model,
            operation=lambda: operation(candidate),
            policy=retry_policy,
        )

    async def _reserve_concurrent_attempts(
        self,
        candidates: Sequence[ModelPoolCandidate],
        retry_policy: RetryPolicy,
        budget_manager: BudgetManager | None,
        estimate_cost: Callable[[ModelPoolCandidate], int] | None,
    ) -> Mapping[str, tuple[BudgetReservation, ...]]:
        """Reserve every candidate retry before a concurrent strategy starts."""
        if budget_manager is None or estimate_cost is None:
            return {}
        costs_by_candidate = {
            candidate.candidate_id: estimate_cost(candidate) for candidate in candidates
        }
        costs = tuple(
            costs_by_candidate[candidate.candidate_id]
            for candidate in candidates
            for _ in range(retry_policy.max_attempts)
        )
        reservations = await budget_manager.reserve_many(costs)
        attempts_per_candidate = retry_policy.max_attempts
        return {
            candidate.candidate_id: tuple(
                reservations[index * attempts_per_candidate : (index + 1) * attempts_per_candidate]
            )
            for index, candidate in enumerate(candidates)
        }

    async def _reconcile_concurrent_reservations(
        self,
        reservations: Mapping[str, Sequence[BudgetReservation]],
    ) -> None:
        """Reconcile every hold after concurrent candidate tasks reach terminal state."""
        acquired = tuple(
            reservation
            for candidate_reservations in reservations.values()
            for reservation in candidate_reservations
        )
        if not acquired:
            return

        async def settle_all() -> None:
            results = await asyncio.gather(
                *(reservation.settle(None) for reservation in acquired),
                return_exceptions=True,
            )
            error = next(
                (result for result in results if isinstance(result, BaseException)),
                None,
            )
            if error is not None:
                raise error

        _, cancellation = await _complete_shielded(settle_all())
        if cancellation is not None:
            raise cancellation

    async def _invoke_reserved(
        self,
        candidate: ModelPoolCandidate,
        reservation: BudgetReservation,
        operation: Callable[[ModelPoolCandidate], Awaitable[_ResultT]],
    ) -> _ResultT:
        """Run one operation with its reservation visible to the provider gateway."""
        token = set_active_budget_reservation(reservation)
        try:
            return await operation(candidate)
        finally:
            try:
                if not reservation.is_settled:
                    await asyncio.shield(reservation.settle(None))
            finally:
                reset_active_budget_reservation(token)

    async def _execute_fallback(
        self,
        candidates: Sequence[ModelPoolCandidate],
        retry_policy: RetryPolicy,
        operation: Callable[[ModelPoolCandidate], Awaitable[_ResultT]],
        *,
        budget_manager: BudgetManager | None,
        estimate_cost: Callable[[ModelPoolCandidate], int] | None,
    ) -> _ResultT:
        """Try candidates in order after each retryable or quota failure."""
        last_error: Exception | None = None
        for candidate in candidates:
            try:
                return await self._execute_candidate(
                    candidate,
                    retry_policy,
                    operation,
                    budget_manager=budget_manager,
                    estimate_cost=estimate_cost,
                )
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
        *,
        reservations: Mapping[str, Sequence[BudgetReservation]] | None,
    ) -> _ResultT:
        """Return the first successful concurrent result and drain losing tasks."""
        tasks: list[asyncio.Task[_CandidateOutcome[_ResultT]]] = []
        for candidate in candidates:
            candidate_reservations = (
                reservations.get(candidate.candidate_id) if reservations is not None else None
            )
            tasks.append(
                asyncio.create_task(
                    self._try_candidate(
                        candidate,
                        retry_policy,
                        operation,
                        reservations=candidate_reservations,
                    )
                )
            )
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
        *,
        reservations: Mapping[str, Sequence[BudgetReservation]] | None,
    ) -> Mapping[str, _ResultT | Exception]:
        """Return every concurrent candidate outcome keyed by candidate identity."""
        tasks: list[asyncio.Task[_CandidateOutcome[_ResultT]]] = []
        for candidate in candidates:
            candidate_reservations = (
                reservations.get(candidate.candidate_id) if reservations is not None else None
            )
            tasks.append(
                asyncio.create_task(
                    self._try_candidate(
                        candidate,
                        retry_policy,
                        operation,
                        reservations=candidate_reservations,
                    )
                )
            )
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
        *,
        reservations: Sequence[BudgetReservation] | None = None,
    ) -> _CandidateOutcome[_ResultT]:
        """Return a candidate result or exception while propagating cancellation."""
        try:
            return _CandidateSucceeded(
                await self._execute_candidate(
                    candidate,
                    retry_policy,
                    operation,
                    reservations=reservations,
                )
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

            async def drain_tasks() -> None:
                await asyncio.gather(*tasks, return_exceptions=True)

            _, cancellation = await _complete_shielded(drain_tasks())
            if cancellation is not None:
                raise cancellation


async def _complete_shielded(
    awaitable: Awaitable[_AwaitableT],
) -> tuple[_AwaitableT, asyncio.CancelledError | None]:
    """Finish cleanup or reservation acquisition before propagating cancellation."""
    task = asyncio.ensure_future(awaitable)
    cancellation: asyncio.CancelledError | None = None
    while not task.done():
        try:
            await asyncio.shield(task)
        except asyncio.CancelledError as error:
            cancellation = error
    return task.result(), cancellation
