"""Process-local TTL cache for public bars/quotes.

Keeps repeated desk polls from hammering Yahoo/Alpaca on every refresh.
"""

from __future__ import annotations

import threading
import time
from typing import Any, Callable, Hashable, TypeVar

T = TypeVar("T")

_lock = threading.Lock()
_store: dict[Hashable, tuple[float, Any]] = {}


def cache_get(key: Hashable) -> Any | None:
    with _lock:
        row = _store.get(key)
        if row is None:
            return None
        expires_at, value = row
        if expires_at <= time.monotonic():
            _store.pop(key, None)
            return None
        return value


def cache_set(key: Hashable, value: Any, ttl_seconds: float) -> Any:
    with _lock:
        _store[key] = (time.monotonic() + max(0.0, ttl_seconds), value)
    return value


def cache_clear() -> None:
    with _lock:
        _store.clear()


def cached(key: Hashable, ttl_seconds: float, factory: Callable[[], T]) -> T:
    hit = cache_get(key)
    if hit is not None:
        return hit
    value = factory()
    return cache_set(key, value, ttl_seconds)
