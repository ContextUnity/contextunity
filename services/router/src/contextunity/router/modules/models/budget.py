"""Execution-scoped model budget reservations and reconciliation."""

from __future__ import annotations

import asyncio
import math
from collections.abc import Sequence
from contextvars import ContextVar, Token
from dataclasses import dataclass, field

from contextunity.core.manifest.router import BudgetConfig
from pydantic import ValidationError

from .types import ModelBudgetExceededError


def budget_limit_from_config(value: object, *, field_name: str = "budget") -> int | None:
    """Validate an optional typed USD budget block and return its microdollar ceiling."""
    if value is None:
        return None
    try:
        config = BudgetConfig.model_validate(value)
    except ValidationError as exc:
        raise ValueError(f"{field_name} must be a valid USD budget object") from exc
    return config.max_cost_micros


def validate_max_cost_micros(value: object, *, field_name: str = "max_cost_micros") -> int:
    """Require a nonnegative whole-microdollar value without fractional coercion."""
    if isinstance(value, bool):
        raise ValueError(f"{field_name} must be a nonnegative integer")
    if isinstance(value, int) and value >= 0:
        return value
    if isinstance(value, float) and math.isfinite(value) and value.is_integer() and value >= 0:
        return int(value)
    raise ValueError(f"{field_name} must be a nonnegative integer")


def minimum_budget_limit(*limits: int | None) -> int | None:
    """Return the narrowest supplied ceiling after validating each boundary."""
    checked = [
        validate_max_cost_micros(limit, field_name="budget limit")
        for limit in limits
        if limit is not None
    ]
    return min(checked) if checked else None


@dataclass(slots=True)
class BudgetReservation:
    """Hold reserved cost until a provider attempt is settled or released."""

    _manager: BudgetManager
    reserved_micros: int
    _settled: bool = False
    _provider_started: bool = False
    _parent_reservations: tuple[BudgetReservation, ...] = ()
    _settle_lock: asyncio.Lock = field(default_factory=asyncio.Lock, repr=False)

    @property
    def is_settled(self) -> bool:
        """Return whether this attempt has already reconciled its reservation."""
        return self._settled

    @property
    def provider_started(self) -> bool:
        """Return whether the attempt crossed the provider I/O boundary."""
        return self._provider_started

    def mark_provider_started(self) -> None:
        """Mark that provider work may incur spend even if it later fails or cancels."""
        self._provider_started = True

    async def settle(
        self,
        actual_cost_micros: int | None,
        *,
        provider_started: bool | None = None,
    ) -> None:
        """Reconcile the reservation, charging its full estimate when spend is unknown."""
        async with self._settle_lock:
            if self._settled:
                return
            started = self._provider_started if provider_started is None else provider_started

            async def reconcile() -> None:
                await self._manager.settle_reservation(
                    self.reserved_micros,
                    actual_cost_micros,
                    provider_started=started,
                )
                for parent_reservation in self._parent_reservations:
                    await parent_reservation.settle(
                        actual_cost_micros,
                        provider_started=started,
                    )
                self._settled = True

            reconciliation = asyncio.create_task(reconcile())
            try:
                await asyncio.shield(reconciliation)
            except asyncio.CancelledError:
                await reconciliation
                raise

    async def release(self) -> None:
        """Release a reservation when no provider attempt began."""
        await self.settle(None, provider_started=False)


class BudgetManager:
    """Atomically reserve, track, and reconcile cost within one execution."""

    _spent_micros: int
    _reserved_micros: int
    _lock: asyncio.Lock

    def __init__(
        self,
        max_cost_micros: int | None,
        *,
        parent: BudgetManager | None = None,
    ) -> None:
        """Create a cumulative ledger optionally charged through a parent ledger."""
        if max_cost_micros is not None:
            validate_max_cost_micros(max_cost_micros)
        if parent is self:
            raise ValueError("a budget manager cannot be its own parent")
        self.max_cost_micros = max_cost_micros
        self._parent = parent
        self._spent_micros = 0
        self._reserved_micros = 0
        self._lock = asyncio.Lock()

    def tighten_limit(self, max_cost_micros: int | None) -> None:
        """Narrow this ledger's ceiling without widening an active execution."""
        if max_cost_micros is None:
            return
        validate_max_cost_micros(max_cost_micros)
        if self.max_cost_micros is None or max_cost_micros < self.max_cost_micros:
            self.max_cost_micros = max_cost_micros

    @property
    def spent_micros(self) -> int:
        """Return provider cost already reconciled in this execution."""
        return self._spent_micros

    @property
    def reserved_micros(self) -> int:
        """Return cost reserved by attempts that have not settled yet."""
        return self._reserved_micros

    @property
    def remaining_micros(self) -> int | None:
        """Return uncommitted capacity, or ``None`` when the execution is unbounded."""
        if self.max_cost_micros is None:
            return None
        return max(0, self.max_cost_micros - self._spent_micros - self._reserved_micros)

    async def reserve(self, cost_micros: int) -> BudgetReservation:
        """Atomically reserve one attempt before it can issue provider I/O."""
        return (await self.reserve_many((cost_micros,)))[0]

    async def reserve_many(self, costs_micros: Sequence[int]) -> tuple[BudgetReservation, ...]:
        """Atomically reserve all concurrent attempt costs or reserve none."""
        costs = tuple(
            validate_max_cost_micros(cost, field_name="estimated cost") for cost in costs_micros
        )
        required = sum(costs)
        parent_reservations = (
            await self._parent.reserve_many(costs) if self._parent is not None else ()
        )
        try:
            async with self._lock:
                remaining = self.remaining_micros
                if remaining is not None and required > remaining:
                    raise ModelBudgetExceededError(
                        "Estimated model cost exceeds the remaining execution budget"
                    )
                self._reserved_micros += required
        except BaseException:
            if parent_reservations:
                release_task = asyncio.gather(
                    *(
                        reservation.settle(None, provider_started=False)
                        for reservation in parent_reservations
                    )
                )
                try:
                    await asyncio.shield(release_task)
                except asyncio.CancelledError:
                    await release_task
            raise
        return tuple(
            BudgetReservation(
                self,
                cost,
                _parent_reservations=(parent_reservations[index],) if parent_reservations else (),
            )
            for index, cost in enumerate(costs)
        )

    async def settle_reservation(
        self,
        reserved_micros: int,
        actual_cost_micros: int | None,
        *,
        provider_started: bool,
    ) -> None:
        """Move one reservation into actual spend or safely return unused capacity."""
        if (
            isinstance(actual_cost_micros, int)
            and not isinstance(actual_cost_micros, bool)
            and actual_cost_micros >= 0
        ):
            settled_cost = actual_cost_micros
        else:
            settled_cost = reserved_micros if provider_started else 0
        async with self._lock:
            self._reserved_micros -= reserved_micros
            self._spent_micros += settled_cost


_active_budget_manager: ContextVar[BudgetManager | None] = ContextVar(
    "contextunity_active_model_budget_manager",
    default=None,
)
_active_budget_reservation: ContextVar[BudgetReservation | None] = ContextVar(
    "contextunity_active_model_budget_reservation",
    default=None,
)


def get_active_budget_manager() -> BudgetManager | None:
    """Return the budget ledger bound to the current execution context."""
    return _active_budget_manager.get()


def set_active_budget_manager(manager: BudgetManager) -> Token[BudgetManager | None]:
    """Bind a model budget ledger to the current async execution context."""
    return _active_budget_manager.set(manager)


def reset_active_budget_manager(token: Token[BudgetManager | None]) -> None:
    """Restore the parent execution's model budget ledger."""
    _active_budget_manager.reset(token)


def get_active_budget_reservation() -> BudgetReservation | None:
    """Return the provider-attempt reservation bound to this async context."""
    return _active_budget_reservation.get()


def set_active_budget_reservation(
    reservation: BudgetReservation,
) -> Token[BudgetReservation | None]:
    """Bind one attempt reservation to the current async context."""
    return _active_budget_reservation.set(reservation)


def reset_active_budget_reservation(token: Token[BudgetReservation | None]) -> None:
    """Restore the parent attempt reservation after completion or cancellation."""
    _active_budget_reservation.reset(token)


__all__ = [
    "BudgetManager",
    "BudgetReservation",
    "budget_limit_from_config",
    "get_active_budget_manager",
    "get_active_budget_reservation",
    "minimum_budget_limit",
    "reset_active_budget_manager",
    "reset_active_budget_reservation",
    "set_active_budget_manager",
    "set_active_budget_reservation",
    "validate_max_cost_micros",
]
