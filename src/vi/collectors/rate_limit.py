"""Basit thread-safe rate limiter (token-bucket yerine minimum interval).

Kullanım:
    rl = RateLimiter(calls_per_second=2.0)
    for url in urls:
        rl.wait()
        session.get(url)

Spec Bölüm 2.6: SEC EDGAR için 2 req/sn uyguluyoruz (nezaket; sert limit 10).
Clock injection ile test edilebilir.
"""
from __future__ import annotations

import threading
import time
from typing import Callable


class RateLimiter:
    def __init__(
        self,
        calls_per_second: float,
        *,
        clock: Callable[[], float] = time.monotonic,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        if calls_per_second <= 0:
            raise ValueError("calls_per_second > 0 olmalı")
        self._min_interval = 1.0 / calls_per_second
        self._clock = clock
        self._sleep = sleep
        self._last_call = float("-inf")
        self._lock = threading.Lock()

    def wait(self) -> None:
        with self._lock:
            now = self._clock()
            elapsed = now - self._last_call
            if elapsed < self._min_interval:
                self._sleep(self._min_interval - elapsed)
                now = self._clock()
            self._last_call = now
