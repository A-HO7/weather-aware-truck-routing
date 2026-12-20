"""Limits shared by several backend copies through Redis (as on Vercel).

fakeredis stands in for Redis: two cache objects connected to the same fake
server behave like two backend copies using one Redis database.
"""

import itertools

import fakeredis
import pytest
from django.core.cache.backends.locmem import LocMemCache
from django.core.cache.backends.redis import RedisCache
from redis.exceptions import ConnectionError as RedisConnectionError
from rest_framework.request import Request
from rest_framework.settings import api_settings
from rest_framework.test import APIClient, APIRequestFactory

from config.cache import (
    FALLBACK_SECONDS,
    LOCMEM_BACKEND,
    RESILIENT_REDIS_BACKEND,
    ResilientRedisCache,
    shared_cache,
)
from planner.api.throttling import ClientRateThrottle, GlobalRoutePlanThrottle
from planner.integrations.quota import BudgetExceededError, CallBudget, Window

_servers = itertools.count()


@pytest.fixture
def redis_url():
    """A fresh fake Redis server per test."""
    return f"redis://fake-{next(_servers)}:6379/0"


def backend_copy(url: str) -> ResilientRedisCache:
    """One backend copy's connection to the shared Redis."""
    return ResilientRedisCache(
        url, {"KEY_PREFIX": "test", "OPTIONS": {"connection_class": fakeredis.FakeRedisConnection}}
    )


class TestConfiguration:
    def test_local_development_uses_memory(self):
        assert shared_cache("quota", "", max_entries=10)["BACKEND"] == LOCMEM_BACKEND

    def test_hosted_uses_redis_with_short_timeouts(self):
        config = shared_cache("quota", "rediss://default:token@example.upstash.io:6379", 10)
        assert config["BACKEND"] == RESILIENT_REDIS_BACKEND
        assert config["KEY_PREFIX"] == "quota"
        assert config["OPTIONS"]["socket_timeout"] <= 2


class TestSharedAcrossCopies:
    def test_weather_budget_counts_calls_from_every_copy(self, redis_url):
        windows = [Window("minute", 60, 10)]
        copy_a = CallBudget("open-meteo", windows, backend_copy(redis_url), clock=lambda: 30.0)
        copy_b = CallBudget("open-meteo", windows, backend_copy(redis_url), clock=lambda: 30.0)
        copy_a.spend(6)
        copy_b.spend(4)  # 10 in total: allowed
        with pytest.raises(BudgetExceededError):
            copy_a.spend(1)  # copy A sees copy B's calls

    def test_rate_limit_counts_requests_from_every_copy(self, redis_url, monkeypatch):
        rates = {**api_settings.DEFAULT_THROTTLE_RATES, "anon": "2/min"}
        monkeypatch.setattr("rest_framework.throttling.SimpleRateThrottle.THROTTLE_RATES", rates)
        request = Request(APIRequestFactory().get("/", REMOTE_ADDR="203.0.113.7"))

        def copy(name):
            throttle = ClientRateThrottle()
            throttle.cache = backend_copy(redis_url)
            throttle.local_cache = LocMemCache(f"local-{name}-{redis_url}", {})
            return throttle

        assert copy("a").allow_request(request, None)
        assert copy("b").allow_request(request, None)
        assert not copy("a").allow_request(request, None)  # 3rd request, any copy: refused


class TestRedisFailure:
    def test_falls_back_to_memory_then_retries_redis(self, redis_url, monkeypatch, caplog):
        cache = backend_copy(redis_url)
        now = [1000.0]
        cache.clock = lambda: now[0]
        cache.set("k", 1)

        calls = []

        def broken_get(self, *args, **kwargs):
            calls.append(args)
            raise RedisConnectionError("Error connecting to secret-host:6379")

        monkeypatch.setattr(RedisCache, "get", broken_get)
        assert cache.get("k") is None  # fallback memory, no crash
        assert cache.using_fallback
        assert "secret-host" not in caplog.text  # no server address in logs

        cache.get("k")
        assert len(calls) == 1  # while falling back, Redis is not tried again

        now[0] += FALLBACK_SECONDS + 1
        monkeypatch.undo()
        assert cache.get("k") == 1  # Redis is used again
        assert not cache.using_fallback

    def test_budget_keeps_working_without_redis(self, redis_url, monkeypatch):
        def broken(self, *args, **kwargs):
            raise RedisConnectionError("down")

        for name in ("add", "get", "incr"):
            monkeypatch.setattr(RedisCache, name, broken)
        budget = CallBudget("t", [Window("minute", 60, 2)], backend_copy(redis_url), lambda: 5.0)
        budget.spend(2)
        with pytest.raises(BudgetExceededError):
            budget.spend(1)

    def test_missing_key_is_not_mistaken_for_an_outage(self, redis_url):
        cache = backend_copy(redis_url)
        with pytest.raises(ValueError):
            cache.incr("missing")
        assert not cache.using_fallback


class CountingCache:
    """Wraps a cache and counts how often it is used."""

    def __init__(self, inner):
        self.inner = inner
        self.uses = 0

    def __getattr__(self, name):
        self.uses += 1
        return getattr(self.inner, name)


class TestRedisIsSpared:
    def test_client_over_the_limit_is_refused_without_touching_redis(self, monkeypatch):
        rates = {**api_settings.DEFAULT_THROTTLE_RATES, "anon": "2/min"}
        monkeypatch.setattr("rest_framework.throttling.SimpleRateThrottle.THROTTLE_RATES", rates)
        shared = CountingCache(ClientRateThrottle.cache)
        monkeypatch.setattr(ClientRateThrottle, "cache", shared)
        client = APIClient(REMOTE_ADDR="203.0.113.8")

        assert [client.get("/api/v1/health/").status_code for _ in range(2)] == [200, 200]
        used = shared.uses
        assert client.get("/api/v1/health/").status_code == 429
        assert shared.uses == used  # refused by this copy's own count

    def test_checking_stops_at_the_first_refusal(self, monkeypatch):
        rates = {**api_settings.DEFAULT_THROTTLE_RATES, "route_plans": "1/min"}
        monkeypatch.setattr("rest_framework.throttling.SimpleRateThrottle.THROTTLE_RATES", rates)
        global_cap = CountingCache(GlobalRoutePlanThrottle.cache)
        monkeypatch.setattr(GlobalRoutePlanThrottle, "cache", global_cap)
        client = APIClient(REMOTE_ADDR="203.0.113.9")

        client.post("/api/v1/route-plans/", {}, format="json")  # allowed (then fails validation)
        used = global_cap.uses
        assert client.post("/api/v1/route-plans/", {}, format="json").status_code == 429
        assert global_cap.uses == used  # the shared cap was never consulted
