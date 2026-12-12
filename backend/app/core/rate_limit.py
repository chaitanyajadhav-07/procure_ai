"""Small in-memory login throttle (per email + client IP). Single-process; resets on restart."""

from __future__ import annotations

import threading
import time

_lock = threading.Lock()
_failures: dict[str, list[float]] = {}


def _prune(key: str, window: int, now: float) -> list[float]:
    kept = [t for t in _failures.get(key, []) if now - t < window]
    if kept:
        _failures[key] = kept
    else:
        _failures.pop(key, None)
    return kept


def seconds_until_unlocked(key: str, max_failures: int, window: int) -> int:
    """Return remaining lockout seconds (0 if the key is not locked)."""
    now = time.time()
    with _lock:
        kept = _prune(key, window, now)
        if len(kept) >= max_failures:
            return max(1, int(window - (now - kept[0])))
    return 0


def record_failure(key: str, window: int) -> None:
    now = time.time()
    with _lock:
        _prune(key, window, now)
        _failures.setdefault(key, []).append(now)


def clear(key: str) -> None:
    with _lock:
        _failures.pop(key, None)


def reset_all() -> None:
    with _lock:
        _failures.clear()
