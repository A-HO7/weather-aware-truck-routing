"""Cache configuration and a Redis cache that keeps working when Redis does not.

On Vercel the backend runs as several short-lived copies, each with its own
memory. Counters that must be shared by every copy (rate limits, the weather
call budget) therefore live in Redis. Cached provider data stays in each copy's
memory: it only saves time, and keeping it out of Redis keeps the free Redis
plan's command allowance for the counters.

If Redis fails (network, outage, or the free plan's monthly command limit),
``ResilientRedisCache`` switches to the copy's own memory for a short time
instead of failing the request. Limits then count per copy until Redis is back:
weaker, but the app keeps working and still protects the provider quotas.
"""

import logging
import time
from collections.abc import Callable
from typing import Any

from django.core.cache.backends.locmem import LocMemCache
from django.core.cache.backends.redis import RedisCache
from redis.exceptions import RedisError

logger = logging.getLogger(__name__)

LOCMEM_BACKEND = "django.core.cache.backends.locmem.LocMemCache"
RESILIENT_REDIS_BACKEND = "config.cache.ResilientRedisCache"
FALLBACK_SECONDS = 30
# A slow Redis must not hold a request for long; the fallback takes over instead.
REDIS_TIMEOUT_SECONDS = 2


def local_cache(name: str, max_entries: int) -> dict:
    return {"BACKEND": LOCMEM_BACKEND, "LOCATION": name, "OPTIONS": {"MAX_ENTRIES": max_entries}}


def shared_cache(name: str, redis_url: str, max_entries: int) -> dict:
    """Redis when ``redis_url`` is set (hosted), otherwise this process's memory (local dev)."""
    if not redis_url:
        return local_cache(name, max_entries)
    return {
        "BACKEND": RESILIENT_REDIS_BACKEND,
        "LOCATION": redis_url,
        "KEY_PREFIX": name,
        "OPTIONS": {
            "socket_connect_timeout": REDIS_TIMEOUT_SECONDS,
            "socket_timeout": REDIS_TIMEOUT_SECONDS,
        },
    }


class ResilientRedisCache(RedisCache):
    """``RedisCache`` that falls back to process memory for a while when Redis fails."""

    def __init__(self, server: str, params: dict[str, Any]):
        super().__init__(server, params)
        self._fallback = LocMemCache(
            f"redis-fallback-{params.get('KEY_PREFIX', '')}", {"OPTIONS": {"MAX_ENTRIES": 20000}}
        )
        self._redis_down_until = 0.0
        self.clock: Callable[[], float] = time.monotonic

    @property
    def using_fallback(self) -> bool:
        return self.clock() < self._redis_down_until

    def _run(self, name: str, *args: Any, **kwargs: Any) -> Any:
        if not self.using_fallback:
            try:
                return getattr(super(), name)(*args, **kwargs)
            except RedisError as exc:
                self._redis_down_until = self.clock() + FALLBACK_SECONDS
                # Only the error class: messages can include the server address.
                logger.warning(
                    "Redis unavailable (%s); using in-memory limits for %d s.",
                    type(exc).__name__,
                    FALLBACK_SECONDS,
                )
        return getattr(self._fallback, name)(*args, **kwargs)

    # The operations the app uses. Anything else goes to Redis directly.
    def add(self, *args: Any, **kwargs: Any) -> bool:
        return self._run("add", *args, **kwargs)

    def get(self, *args: Any, **kwargs: Any) -> Any:
        return self._run("get", *args, **kwargs)

    def set(self, *args: Any, **kwargs: Any) -> None:
        return self._run("set", *args, **kwargs)

    def delete(self, *args: Any, **kwargs: Any) -> bool:
        return self._run("delete", *args, **kwargs)

    def incr(self, *args: Any, **kwargs: Any) -> int:
        return self._run("incr", *args, **kwargs)

    def decr(self, *args: Any, **kwargs: Any) -> int:
        return self._run("decr", *args, **kwargs)

    def get_many(self, *args: Any, **kwargs: Any) -> dict:
        return self._run("get_many", *args, **kwargs)

    def clear(self) -> None:
        self._fallback.clear()
        try:
            super().clear()
        except RedisError:
            logger.warning("Redis unavailable; could not clear it.")
