"""Focused contracts for modality-agnostic model-pool execution."""

from __future__ import annotations

import asyncio

import httpx
import pytest
from contextunity.core.manifest.router import RetryPolicy

from contextunity.router.modules.models import types as model_types
from contextunity.router.modules.models.base import BaseModel
from contextunity.router.modules.models.pool_executor import (
    ModelPoolCandidate,
    ModelPoolExecutor,
)
from contextunity.router.modules.models.types import (
    ModelError,
    ModelPoolStrategy,
    ModelQuotaExhaustedError,
    ModelRateLimitError,
    ModelResponseFormatError,
)


def test_model_pool_strategy_is_explicitly_exported() -> None:
    """The strategy alias is part of the model types module's public exports."""
    assert "ModelPoolStrategy" in model_types.__all__


def _candidate(candidate_id: str) -> ModelPoolCandidate:
    """Create a resolved model candidate with a stable test identity."""
    provider, model_name = candidate_id.split("/", maxsplit=1)
    return ModelPoolCandidate(
        candidate_id=candidate_id,
        model=BaseModel(provider=provider, model_name=model_name),
    )


@pytest.mark.asyncio
async def test_parallel_preserves_candidate_identity_and_settings() -> None:
    """Parallel results retain each candidate's identity and isolated settings."""
    candidates = [
        ModelPoolCandidate(
            candidate_id="subq/classifier",
            model=BaseModel(provider="subq", model_name="classifier"),
            settings={"max_choice_criteria": 255},
        ),
        ModelPoolCandidate(
            candidate_id="openai/decisions",
            model=BaseModel(provider="openai", model_name="decisions"),
            settings={"max_choice_criteria": 128},
        ),
    ]
    observed: dict[str, tuple[str, object]] = {}

    async def invoke(candidate: ModelPoolCandidate) -> str:
        observed[candidate.candidate_id] = (
            candidate.model.model_key,
            candidate.settings["max_choice_criteria"],
        )
        return candidate.model.model_key

    strategy: ModelPoolStrategy = "parallel"
    result = await ModelPoolExecutor().execute(
        candidates,
        strategy=strategy,
        retry_policy=RetryPolicy(max_attempts=1),
        operation=invoke,
    )

    assert result == {
        "subq/classifier": "subq/classifier",
        "openai/decisions": "openai/decisions",
    }
    assert observed == {
        "subq/classifier": ("subq/classifier", 255),
        "openai/decisions": ("openai/decisions", 128),
    }


@pytest.mark.asyncio
async def test_direct_executes_one_candidate_with_retry_policy() -> None:
    """Direct execution calls the selected candidate through RetryExecutor."""
    candidate = _candidate("openai/direct")
    attempts = 0

    async def invoke(received: ModelPoolCandidate) -> str:
        nonlocal attempts
        assert received is candidate
        attempts += 1
        if attempts == 1:
            raise ModelRateLimitError("temporary rate limit")
        return "ok"

    result = await ModelPoolExecutor().execute(
        [candidate],
        strategy="direct",
        retry_policy=RetryPolicy(max_attempts=2, backoff="none"),
        operation=invoke,
    )

    assert result == "ok"
    assert attempts == 2


@pytest.mark.asyncio
async def test_fallback_retries_candidate_then_advances_on_retryable_error() -> None:
    """Fallback exhausts one candidate's retry budget before trying the next."""
    first = _candidate("provider/first")
    second = _candidate("provider/second")
    attempts: dict[str, int] = {first.candidate_id: 0, second.candidate_id: 0}

    async def invoke(candidate: ModelPoolCandidate) -> str:
        attempts[candidate.candidate_id] += 1
        if candidate is first:
            raise ModelRateLimitError("temporary rate limit")
        return "fallback result"

    result = await ModelPoolExecutor().execute(
        [first, second],
        strategy="fallback",
        retry_policy=RetryPolicy(max_attempts=2, backoff="none"),
        operation=invoke,
    )

    assert result == "fallback result"
    assert attempts == {first.candidate_id: 2, second.candidate_id: 1}


@pytest.mark.asyncio
async def test_fallback_skips_quota_exhausted_candidate_without_retrying_it() -> None:
    """Quota exhaustion advances the pool after one failed candidate attempt."""
    first = _candidate("provider/first")
    second = _candidate("provider/second")
    attempts: dict[str, int] = {first.candidate_id: 0, second.candidate_id: 0}

    async def invoke(candidate: ModelPoolCandidate) -> str:
        attempts[candidate.candidate_id] += 1
        if candidate is first:
            raise ModelQuotaExhaustedError("quota exhausted")
        return "fallback result"

    result = await ModelPoolExecutor().execute(
        [first, second],
        strategy="fallback",
        retry_policy=RetryPolicy(max_attempts=3, backoff="none"),
        operation=invoke,
    )

    assert result == "fallback result"
    assert attempts == {first.candidate_id: 1, second.candidate_id: 1}


@pytest.mark.asyncio
@pytest.mark.parametrize("error_kind", ["bad_request", "auth", "schema"])
async def test_fallback_propagates_non_retryable_candidate_error(error_kind: str) -> None:
    """Fatal errors stop fallback before a later candidate is invoked."""
    first = _candidate("provider/first")
    second = _candidate("provider/second")
    later_candidate_called = False
    if error_kind == "auth":
        request = httpx.Request("POST", "https://provider.test")
        response = httpx.Response(401, request=request)
        fatal_error: Exception = httpx.HTTPStatusError(
            "authentication denied", request=request, response=response
        )
    elif error_kind == "schema":
        fatal_error = ModelResponseFormatError("invalid response schema")
    else:
        fatal_error = ModelError("invalid request")

    async def invoke(candidate: ModelPoolCandidate) -> str:
        nonlocal later_candidate_called
        if candidate is first:
            raise fatal_error
        later_candidate_called = True
        return "unreachable"

    with pytest.raises(Exception) as caught:
        await ModelPoolExecutor().execute(
            [first, second],
            strategy="fallback",
            retry_policy=RetryPolicy(max_attempts=3, backoff="none"),
            operation=invoke,
        )

    assert caught.value is fatal_error
    assert not later_candidate_called


@pytest.mark.asyncio
async def test_fallback_raises_model_exhausted_after_retryable_failures() -> None:
    """All retryable candidate failures become one pool exhaustion error."""
    candidates = [_candidate("provider/first"), _candidate("provider/second")]

    async def invoke(candidate: ModelPoolCandidate) -> str:
        raise ModelRateLimitError(f"{candidate.candidate_id} rate limited")

    with pytest.raises(ModelError, match="All model pool candidates failed") as caught:
        await ModelPoolExecutor().execute(
            candidates,
            strategy="fallback",
            retry_policy=RetryPolicy(max_attempts=1, backoff="none"),
            operation=invoke,
        )

    assert caught.value.code == "ROUTER_MODEL_EXHAUSTED"


@pytest.mark.asyncio
async def test_first_win_ignores_failure_and_cancels_remaining_candidates() -> None:
    """The first successful response wins after failures and drains losers."""
    failed = _candidate("provider/failed")
    winner = _candidate("provider/winner")
    slow = _candidate("provider/slow")
    slow_started = asyncio.Event()
    slow_cancelled = asyncio.Event()

    async def invoke(candidate: ModelPoolCandidate) -> str:
        if candidate is failed:
            raise ModelError("candidate failed")
        if candidate is slow:
            slow_started.set()
            try:
                await asyncio.Event().wait()
            except asyncio.CancelledError:
                slow_cancelled.set()
                raise
        await slow_started.wait()
        return "winner"

    result = await ModelPoolExecutor().execute(
        [failed, slow, winner],
        strategy="first_win",
        retry_policy=RetryPolicy(max_attempts=1),
        operation=invoke,
    )

    assert result == "winner"
    assert slow_cancelled.is_set()


@pytest.mark.asyncio
async def test_first_win_raises_model_exhausted_when_all_candidates_fail() -> None:
    """A race with no successful candidate reports model exhaustion."""

    async def invoke(candidate: ModelPoolCandidate) -> str:
        raise ModelError(f"{candidate.candidate_id} failed")

    with pytest.raises(ModelError, match="All model pool candidates failed") as caught:
        await ModelPoolExecutor().execute(
            [_candidate("provider/first"), _candidate("provider/second")],
            strategy="first_win",
            retry_policy=RetryPolicy(max_attempts=1),
            operation=invoke,
        )

    assert caught.value.code == "ROUTER_MODEL_EXHAUSTED"


@pytest.mark.asyncio
async def test_parallel_returns_each_candidate_result_or_exception() -> None:
    """Parallel execution returns ordered results and failures by candidate ID."""
    success = _candidate("provider/success")
    failure = _candidate("provider/failure")

    async def invoke(candidate: ModelPoolCandidate) -> str:
        if candidate is failure:
            raise ModelError("candidate failed")
        return "complete"

    result = await ModelPoolExecutor().execute(
        [success, failure],
        strategy="parallel",
        retry_policy=RetryPolicy(max_attempts=1),
        operation=invoke,
    )

    assert isinstance(result, dict)
    assert result[success.candidate_id] == "complete"
    assert isinstance(result[failure.candidate_id], ModelError)


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("candidates", "strategy", "message"),
    [
        ([], "fallback", "at least one candidate"),
        (
            [_candidate("provider/one"), _candidate("provider/two")],
            "direct",
            "exactly one candidate",
        ),
        (
            [_candidate("provider/one"), _candidate("provider/one")],
            "parallel",
            "unique candidate_id",
        ),
        ([_candidate("provider/one")], "unknown", "Unknown model pool strategy"),
    ],
)
async def test_invalid_pool_is_rejected_before_invocation(
    candidates: list[ModelPoolCandidate],
    strategy: ModelPoolStrategy,
    message: str,
) -> None:
    """Invalid candidate sets and strategies fail before calling an operation."""
    called = False

    async def invoke(candidate: ModelPoolCandidate) -> str:
        nonlocal called
        called = True
        return candidate.candidate_id

    with pytest.raises(ValueError, match=message):
        await ModelPoolExecutor().execute(
            candidates,
            strategy=strategy,
            retry_policy=RetryPolicy(max_attempts=1),
            operation=invoke,
        )

    assert not called


@pytest.mark.asyncio
async def test_first_win_propagates_caller_cancellation_after_draining_tasks() -> None:
    """Cancelling a race cancels and waits for all active candidate tasks."""
    started = asyncio.Event()
    cancelled = asyncio.Event()

    async def invoke(candidate: ModelPoolCandidate) -> str:
        started.set()
        try:
            await asyncio.Event().wait()
        except asyncio.CancelledError:
            cancelled.set()
            raise
        return "unexpected completion"

    execution = asyncio.create_task(
        ModelPoolExecutor().execute(
            [_candidate("provider/first"), _candidate("provider/second")],
            strategy="first_win",
            retry_policy=RetryPolicy(max_attempts=1),
            operation=invoke,
        )
    )
    await started.wait()
    execution.cancel()

    with pytest.raises(asyncio.CancelledError):
        await execution

    assert cancelled.is_set()


@pytest.mark.asyncio
async def test_parallel_propagates_caller_cancellation_after_draining_tasks() -> None:
    """Cancelling parallel execution cancels and waits for every candidate."""
    candidates = [_candidate("provider/first"), _candidate("provider/second")]
    started_candidates: set[str] = set()
    cancelled_candidates: set[str] = set()
    both_started = asyncio.Event()

    async def invoke(candidate: ModelPoolCandidate) -> str:
        started_candidates.add(candidate.candidate_id)
        if len(started_candidates) == len(candidates):
            both_started.set()
        try:
            await asyncio.Event().wait()
        except asyncio.CancelledError:
            cancelled_candidates.add(candidate.candidate_id)
            raise
        return "unexpected completion"

    execution = asyncio.create_task(
        ModelPoolExecutor().execute(
            candidates,
            strategy="parallel",
            retry_policy=RetryPolicy(max_attempts=1),
            operation=invoke,
        )
    )
    await both_started.wait()
    execution.cancel()

    with pytest.raises(asyncio.CancelledError):
        await execution

    assert cancelled_candidates == {candidate.candidate_id for candidate in candidates}
