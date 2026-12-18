import threading
import time
from collections import OrderedDict
from typing import Optional

_MAX_ENTRIES = 256


class ResponseCache:
    """Small thread-safe TTL cache keyed by the exact LLM request payload."""

    def __init__(self, max_entries: int = _MAX_ENTRIES) -> None:
        self._entries: OrderedDict[str, tuple[float, str]] = OrderedDict()
        self._lock = threading.Lock()
        self._max_entries = max_entries

    def get(self, key: str) -> Optional[str]:
        with self._lock:
            entry = self._entries.get(key)
            if entry is None:
                return None
            expires_at, value = entry
            if expires_at < time.monotonic():
                self._entries.pop(key, None)
                return None
            self._entries.move_to_end(key)
            return value

    def set(self, key: str, value: str, ttl_seconds: int) -> None:
        if ttl_seconds <= 0:
            return
        with self._lock:
            self._entries[key] = (time.monotonic() + ttl_seconds, value)
            self._entries.move_to_end(key)
            while len(self._entries) > self._max_entries:
                self._entries.popitem(last=False)

    def clear(self) -> None:
        with self._lock:
            self._entries.clear()


_response_cache = ResponseCache()


def get_cached_content(key: str) -> Optional[str]:
    return _response_cache.get(key)


def cache_content(key: str, value: str, ttl_seconds: int) -> None:
    _response_cache.set(key, value, ttl_seconds)


def clear_cache() -> None:
    _response_cache.clear()
