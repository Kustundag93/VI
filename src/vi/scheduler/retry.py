"""Exponential backoff retry (Bölüm 11.3).

Spec default: 1dk → 5dk → 30dk, toplam 3 deneme.
Test için sleep & delays inject edilebilir.
"""
from __future__ import annotations

import logging
import time
from typing import Callable, Sequence, TypeVar

log = logging.getLogger(__name__)

T = TypeVar("T")

DEFAULT_DELAYS: tuple[float, ...] = (60.0, 300.0, 1800.0)


def retry_with_backoff(
    func: Callable[..., T],
    *args,
    attempts: int = 3,
    delays: Sequence[float] = DEFAULT_DELAYS,
    exceptions: tuple[type[BaseException], ...] = (Exception,),
    sleep: Callable[[float], None] = time.sleep,
    **kwargs,
) -> T:
    """func'ı en fazla `attempts` kez dener; her deneme arasında delays[i] saniye bekler.

    Hedef exception'lar tutulur; diğerleri hemen yükselir.
    Son deneme de başarısız olursa exception re-raise edilir.
    """
    last_exc: BaseException | None = None
    for i in range(attempts):
        try:
            return func(*args, **kwargs)
        except exceptions as exc:
            last_exc = exc
            if i == attempts - 1:
                break
            delay = delays[i] if i < len(delays) else delays[-1]
            log.warning(
                "%s başarısız (deneme %d/%d): %s — %ss sonra retry",
                getattr(func, "__name__", "func"), i + 1, attempts, exc, delay,
            )
            sleep(delay)
    assert last_exc is not None
    raise last_exc
