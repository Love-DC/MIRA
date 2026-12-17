"""Process-local exclusive claims for the MIRA reservation experiment."""

from dataclasses import dataclass


@dataclass(frozen=True)
class Claim:
    worker: str
    order: str


class Reservations:
    """An in-memory table used by one synchronous host loop.

    IDs are nonempty, opaque strings. The host supplies a fresh order ID for
    each new acquisition attempt, even when the worker and target are the same.
    A repeated claim for the same active order is an idempotent success.
    """

    def __init__(self) -> None:
        self._active: dict[str, Claim] = {}

    @staticmethod
    def _check(*identifiers: str) -> None:
        if any(type(value) is not str or not value for value in identifiers):
            raise ValueError("Reservation identifiers must be nonempty strings")

    def claim(self, target: str, worker: str, order: str) -> bool:
        self._check(target, worker, order)
        candidate = Claim(worker, order)
        return self._active.setdefault(target, candidate) == candidate

    def owner(self, target: str) -> Claim | None:
        self._check(target)
        return self._active.get(target)

    def release(self, target: str, worker: str, order: str) -> bool:
        self._check(target, worker, order)
        if self._active.get(target) != Claim(worker, order):
            return False
        del self._active[target]
        return True
