"""Retry + backoff testleri."""
from __future__ import annotations

import pytest

from vi.scheduler.retry import retry_with_backoff


def test_success_on_first_attempt():
    sleeps: list[float] = []
    calls = 0

    def fn():
        nonlocal calls
        calls += 1
        return "ok"

    result = retry_with_backoff(fn, sleep=sleeps.append)
    assert result == "ok"
    assert calls == 1
    assert sleeps == []


def test_retries_then_succeeds():
    sleeps: list[float] = []
    calls = [0]

    def fn():
        calls[0] += 1
        if calls[0] < 3:
            raise RuntimeError("flaky")
        return "ok"

    result = retry_with_backoff(fn, attempts=3, delays=(1.0, 2.0), sleep=sleeps.append)
    assert result == "ok"
    assert calls[0] == 3
    # 2 başarısız deneme arasında 2 sleep (son denemeden sonra yok)
    assert sleeps == [1.0, 2.0]


def test_all_attempts_fail_reraises_last_exception():
    def fn():
        raise RuntimeError("always broken")

    with pytest.raises(RuntimeError, match="always broken"):
        retry_with_backoff(fn, attempts=3, delays=(0, 0), sleep=lambda _: None)


def test_non_targeted_exception_does_not_retry():
    calls = [0]

    def fn():
        calls[0] += 1
        raise ValueError("not retryable")

    with pytest.raises(ValueError):
        retry_with_backoff(
            fn, attempts=3, delays=(0,),
            exceptions=(RuntimeError,), sleep=lambda _: None,
        )
    assert calls[0] == 1


def test_delays_wrap_at_last_value():
    sleeps: list[float] = []

    def fn():
        raise RuntimeError("flaky")

    with pytest.raises(RuntimeError):
        retry_with_backoff(
            fn, attempts=5, delays=(1.0, 2.0),
            sleep=sleeps.append,
        )
    # 4 arada sleep: delays[0], delays[1], sonra delays[-1] x2
    assert sleeps == [1.0, 2.0, 2.0, 2.0]


def test_passes_args_and_kwargs():
    def fn(a, b, *, c):
        return a + b + c

    assert retry_with_backoff(fn, 1, 2, c=3, sleep=lambda _: None) == 6
