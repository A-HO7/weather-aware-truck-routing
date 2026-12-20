import pytest
from django.core.cache.backends.locmem import LocMemCache

from planner.integrations.quota import BudgetExceededError, CallBudget, Window


class Clock:
    def __init__(self, now: float = 1_000_040.0):  # 20 s into a minute bucket
        self.now = now

    def __call__(self) -> float:
        return self.now


def budget(clock, *windows):
    return CallBudget("test", windows, LocMemCache(f"quota-{id(clock)}", {}), clock=clock)


def test_calls_within_the_limit_are_allowed():
    b = budget(Clock(), Window("minute", 60, 10))
    b.spend(6)
    b.spend(4)


def test_over_the_limit_is_refused_and_not_counted():
    clock = Clock()
    b = budget(clock, Window("minute", 60, 10))
    b.spend(8)
    with pytest.raises(BudgetExceededError) as exc:
        b.spend(3)
    assert exc.value.retry_after_seconds == 40  # until the end of the current minute
    b.spend(2)  # the refused 3 were not counted


def test_previous_bucket_still_counts_partly():
    """A burst just before and just after a bucket boundary cannot double the rate."""
    clock = Clock(1_000_070.0)  # 50 s into a bucket
    b = budget(clock, Window("minute", 60, 10))
    b.spend(10)
    clock.now += 15  # 5 s into the next bucket: ~92% of the previous 10 still counts
    with pytest.raises(BudgetExceededError):
        b.spend(2)
    clock.now += 50  # 55 s in: only ~8% of the previous bucket counts
    b.spend(9)


def test_every_window_is_checked_and_refunds_are_complete():
    clock = Clock()
    b = budget(clock, Window("minute", 60, 100), Window("day", 86400, 5))
    b.spend(5)
    with pytest.raises(BudgetExceededError) as exc:
        b.spend(1)
    assert "day" in str(exc.value)
    clock.now += 120  # a new minute: the day limit still blocks
    with pytest.raises(BudgetExceededError):
        b.spend(1)


def test_largest_request_is_the_smallest_window_limit():
    assert budget(Clock(), Window("m", 60, 500), Window("d", 86400, 400)).largest_request == 400


def test_invalid_windows_are_rejected():
    with pytest.raises(ValueError):
        budget(Clock(), Window("m", 60, 0))
