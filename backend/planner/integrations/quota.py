"""Shared call budgets for third-party APIs with usage limits.

Open-Meteo's free tier allows about 600 calls a minute, 5,000 an hour and
10,000 a day, and counts every location in a multi-location request as one
call. Rate limits on our own endpoints count requests, not provider calls: one
route plan can need hundreds of weather locations. This budget counts the
provider calls themselves, across all clients, and stops before the provider's
limit is reached so users get a clear "try again shortly" message instead of
the provider blocking the server.

Counters live in the ``quota`` cache, which holds only fixed keys, so client
traffic can never push them out. When hosted it is Redis, shared by every backend
copy; ``incr`` is atomic there, so concurrent copies never lose a count.
"""

import contextlib
import math
import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass

from django.core.cache import BaseCache


@dataclass(frozen=True)
class Window:
    name: str
    seconds: int
    limit: int


class BudgetExceededError(Exception):
    def __init__(self, message: str, retry_after_seconds: int):
        super().__init__(message)
        self.retry_after_seconds = retry_after_seconds


class CallBudget:
    """Counts calls in sliding windows (minute, hour, day) and refuses calls over a limit.

    Each window estimates its count as the current fixed bucket plus the share of the
    previous bucket that still falls inside the window, so a burst across a bucket
    boundary cannot double the allowed rate.
    """

    def __init__(
        self,
        name: str,
        windows: Sequence[Window],
        cache: BaseCache,
        clock: Callable[[], float] = time.time,
    ):
        if not windows or any(w.limit <= 0 or w.seconds <= 0 for w in windows):
            raise ValueError("Each budget window needs a positive length and limit.")
        self.name = name
        self.windows = tuple(windows)
        self.cache = cache
        self.clock = clock

    @property
    def largest_request(self) -> int:
        """The most calls one request may ever spend."""
        return min(w.limit for w in self.windows)

    def spend(self, calls: int) -> None:
        """Record ``calls`` calls, or raise ``BudgetExceededError`` and record nothing."""
        if calls <= 0:
            return
        now = self.clock()
        charged: list[tuple[str, int]] = []
        for window in self.windows:
            bucket = int(now // window.seconds)
            key = self._key(window, bucket)
            self.cache.add(key, 0, timeout=window.seconds * 2 + 60)
            try:
                current = self.cache.incr(key, calls)
            except ValueError:  # expired between add() and incr()
                self.cache.set(key, calls, timeout=window.seconds * 2 + 60)
                current = calls
            charged.append((key, calls))

            previous = self.cache.get(self._key(window, bucket - 1), 0)
            elapsed = (now % window.seconds) / window.seconds
            estimate = current + previous * (1 - elapsed)
            if estimate > window.limit:
                self._refund(charged)
                raise BudgetExceededError(
                    f"{self.name} {window.name} budget reached.",
                    retry_after_seconds=self._retry_after(window, now),
                )

    def _refund(self, charged: list[tuple[str, int]]) -> None:
        for key, calls in charged:
            with contextlib.suppress(ValueError):
                self.cache.decr(key, calls)

    @staticmethod
    def _retry_after(window: Window, now: float) -> int:
        # A hint for the client: the end of the current bucket. Usually enough;
        # after a very large burst the next try may be refused again.
        return max(1, math.ceil(window.seconds - now % window.seconds))

    def _key(self, window: Window, bucket: int) -> str:
        return f"budget:{self.name}:{window.name}:{bucket}"
