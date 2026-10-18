"""Retry execution for candidate model transport attempts."""

import asyncio
from collections.abc import Awaitable, Callable
from time import monotonic as system_monotonic
from typing import TypeVar

from contextunity.core.manifest.router import RetryPolicy

from .base import BaseModel
from .types import ModelTimeoutError

_ResultT = TypeVar("_ResultT")


class RetryExecutor:
    """Execute model operations with bounded retries and jittered backoff."""

    def __init__(
        self,
        *,
        sleep: Callable[[float], Awaitable[None]],
        uniform: Callable[[float, float], float],
        monotonic: Callable[[], float] = system_monotonic,
    ) -> None:
        """Store the clock, wait, and jitter collaborators used for retries."""
        self._sleep = sleep
        self._uniform = uniform
        self._monotonic = monotonic

    async def execute(
        self,
        *,
        model: BaseModel,
        operation: Callable[[], Awaitable[_ResultT]],
        policy: RetryPolicy,
    ) -> _ResultT:
        """Retry one candidate operation while its model and policy allow it.

        ``max_attempts`` includes the initial call. One absolute deadline
        covers operation attempts and waits. Retry waits use full jitter between
        zero and the policy's capped delay; fatal errors, deadline-blocked
        retries, and exhausted attempts propagate the operation error unchanged.
        """
        deadline = self._monotonic() + policy.timeout_sec
        retry_index = 0
        attempts = 0
        last_error: Exception | None = None
        while attempts < policy.max_attempts:
            remaining_seconds = deadline - self._monotonic()
            if remaining_seconds <= 0.0:
                if last_error is not None:
                    raise last_error
                raise self._timeout_error(model)

            attempts += 1
            operation_timeout = asyncio.timeout(remaining_seconds)
            try:
                async with operation_timeout:
                    result = await operation()
            except Exception as error:
                if operation_timeout.expired():
                    raise self._timeout_error(model) from error
                if not model.is_retryable(error, policy):
                    raise
                if attempts >= policy.max_attempts:
                    raise

                last_error = error
                remaining_seconds = deadline - self._monotonic()
                if remaining_seconds <= 0.0:
                    raise
                cap_seconds = self._delay_cap_seconds(policy, retry_index)
                if cap_seconds > 0:
                    delay_seconds = self._uniform(0.0, cap_seconds)
                    remaining_seconds = deadline - self._monotonic()
                    if remaining_seconds <= 0.0 or delay_seconds >= remaining_seconds:
                        raise
                    await self._sleep(delay_seconds)
                if self._monotonic() >= deadline:
                    raise
                retry_index += 1
            else:
                if self._monotonic() >= deadline:
                    raise self._timeout_error(model)
                return result

        if last_error is not None:
            raise last_error
        raise self._timeout_error(model)

    @staticmethod
    def _timeout_error(model: BaseModel) -> ModelTimeoutError:
        """Create the provider-typed error for a candidate that missed its deadline."""
        return ModelTimeoutError(
            "Model operation exceeded its retry deadline",
            provider_info=model.provider_info,
        )

    @staticmethod
    def _delay_cap_seconds(policy: RetryPolicy, retry_index: int) -> float:
        """Return the policy-capped delay used for one zero-based retry."""
        base_seconds = policy.base_delay_ms / 1000.0
        max_seconds = policy.max_delay_ms / 1000.0
        if policy.backoff == "none":
            return 0.0
        if policy.backoff == "fixed":
            return min(base_seconds, max_seconds)

        if base_seconds <= 0.0 or max_seconds <= 0.0:
            return 0.0

        cap_seconds = min(base_seconds, max_seconds)
        for _ in range(retry_index):
            if cap_seconds >= max_seconds:
                return max_seconds
            cap_seconds = min(max_seconds, cap_seconds * 2.0)
        return cap_seconds
