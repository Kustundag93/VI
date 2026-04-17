"""Rate limiter testleri — gerçek time.sleep'e bağımlı değil (clock injection)."""
from __future__ import annotations

import pytest

from vi.collectors.rate_limit import RateLimiter


class FakeClock:
    def __init__(self, start: float = 0.0) -> None:
        self.now = start
        self.sleeps: list[float] = []

    def tick(self, dt: float) -> None:
        self.now += dt

    def time(self) -> float:
        return self.now

    def sleep(self, dt: float) -> None:
        self.sleeps.append(dt)
        self.now += dt


def _make_limiter(cps: float) -> tuple[RateLimiter, FakeClock]:
    clock = FakeClock()
    rl = RateLimiter(cps, clock=clock.time, sleep=clock.sleep)
    return rl, clock


def test_first_call_does_not_sleep():
    rl, clock = _make_limiter(2.0)
    rl.wait()
    assert clock.sleeps == []


def test_second_call_waits_min_interval():
    rl, clock = _make_limiter(2.0)   # min_interval = 0.5s
    rl.wait()
    clock.tick(0.1)                  # 100ms sonra
    rl.wait()
    assert clock.sleeps == pytest.approx([0.4])


def test_calls_spaced_over_limit_do_not_sleep():
    rl, clock = _make_limiter(2.0)
    rl.wait()
    clock.tick(1.0)                  # bir saniye sonra
    rl.wait()
    assert clock.sleeps == []


def test_invalid_rate_raises():
    with pytest.raises(ValueError):
        RateLimiter(0)
    with pytest.raises(ValueError):
        RateLimiter(-1)
