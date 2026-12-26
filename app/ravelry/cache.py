"""Short-lived in-memory cache for Ravelry reference data."""

from collections.abc import Callable
from copy import deepcopy
from threading import Lock
from time import monotonic
from typing import Any


class TTLCache:
    """Small thread-safe in-memory cache for process-wide reference data."""

    def __init__(
        self,
        ttl_seconds: int,
        clock: Callable[[], float] = monotonic,
    ) -> None:
        if ttl_seconds <= 0:
            raise ValueError("Cache TTL must be greater than zero")
        self._ttl_seconds = ttl_seconds
        self._clock = clock
        self._entries: dict[str, tuple[float, Any]] = {}
        self._lock = Lock()

    def get_or_load(self, key: str, loader: Callable[[], Any]) -> Any:
        """Return an unexpired cached value, otherwise load and cache a copy."""
        with self._lock:
            entry = self._entries.get(key)
            if entry is not None and entry[0] > self._clock():
                return deepcopy(entry[1])

        value = loader()
        with self._lock:
            self._entries[key] = (self._clock() + self._ttl_seconds, deepcopy(value))
        return deepcopy(value)
