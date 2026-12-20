import logging
import sys

import pytest
from rest_framework.settings import api_settings
from rest_framework.test import APIClient

from config.logging_filters import REDACTED, RedactSecretsFilter, redact
from planner.tests.test_api import URL, body


class TestSecretRedaction:
    @pytest.mark.parametrize(
        ("text", "expected"),
        [
            (
                "GET https://api.tomtom.com/routing/1/x/json?key=abc123SECRET&travelMode=truck",
                f"GET https://api.tomtom.com/routing/1/x/json?key={REDACTED}&travelMode=truck",
            ),
            ("apiKey=XYZ789 failed", f"apiKey={REDACTED} failed"),
            ("api_key=s3cr3t", f"api_key={REDACTED}"),
            ("no secrets here", "no secrets here"),
        ],
    )
    def test_redact(self, text, expected):
        assert redact(text) == expected

    def test_filter_redacts_message_arguments_and_tracebacks(self):
        try:
            raise RuntimeError("request to https://x.test/?key=TOPSECRET failed")
        except RuntimeError:
            record = logging.LogRecord(
                "test",
                logging.ERROR,
                __file__,
                1,
                "calling %s",
                ("https://x.test/?key=TOPSECRET",),
                exc_info=sys.exc_info(),
            )
        RedactSecretsFilter().filter(record)
        assert "TOPSECRET" not in record.getMessage()
        assert "TOPSECRET" not in record.exc_text
        assert REDACTED in record.exc_text

    def test_redaction_is_attached_to_the_console_handler(self):
        handler = next(
            h for h in logging.getLogger().handlers if isinstance(h, logging.StreamHandler)
        )
        assert any(isinstance(f, RedactSecretsFilter) for f in handler.filters)


class TestInputHardening:
    @pytest.mark.parametrize("value", ["NaN", "Infinity", "-Infinity"])
    def test_non_finite_coordinates_are_rejected(self, value):
        origin = {"label": "Somewhere", "lat": value, "lon": -87.6}
        response = APIClient().post(URL, body(origin=origin), format="json")
        assert response.status_code == 400
        assert "origin" in response.json()

    @pytest.mark.parametrize("value", ["NaN", "Infinity"])
    def test_non_finite_load_is_rejected(self, value):
        response = APIClient().post(URL, body(load_weight_lb=value), format="json")
        assert response.status_code == 400
        assert "load_weight_lb" in response.json()

    def test_only_json_is_accepted(self):
        response = APIClient().post(URL, {"origin": "x"}, format="multipart")
        assert response.status_code == 415

    def test_oversized_label_is_rejected(self):
        origin = {"label": "x" * 201, "lat": 41.9, "lon": -87.6}
        response = APIClient().post(URL, body(origin=origin), format="json")
        assert response.status_code == 400


def test_route_plan_requests_are_rate_limited(monkeypatch):
    rates = {**api_settings.DEFAULT_THROTTLE_RATES, "route_plans": "2/min"}
    monkeypatch.setattr("rest_framework.throttling.SimpleRateThrottle.THROTTLE_RATES", rates)
    client = APIClient()
    statuses = [client.post(URL, {}, format="json").status_code for _ in range(3)]
    assert statuses == [400, 400, 429]


def test_security_headers_are_set():
    response = APIClient().get("/api/v1/health/")
    assert response["X-Frame-Options"] == "DENY"
    assert response["Referrer-Policy"] == "same-origin"
    assert response["X-Content-Type-Options"] == "nosniff"


def test_global_cap_applies_across_different_clients(monkeypatch):
    rates = {**api_settings.DEFAULT_THROTTLE_RATES, "route_plans_global": "2/min"}
    monkeypatch.setattr("rest_framework.throttling.SimpleRateThrottle.THROTTLE_RATES", rates)
    statuses = [
        APIClient(REMOTE_ADDR=f"203.0.113.{n}").post(URL, {}, format="json").status_code
        for n in range(1, 4)
    ]
    assert statuses == [400, 400, 429]


class TestJsonErrors:
    def test_unexpected_exception_returns_json_without_details(self, monkeypatch):
        class Exploding:
            def plan_trip(self, _request):
                raise KeyError("internal detail that must not leak")

        monkeypatch.setattr("planner.api.views.build_trip_planning_service", lambda: Exploding())
        response = APIClient().post(URL, body(), format="json")
        assert response.status_code == 500
        assert response.json()["code"] == "server_error"
        assert "internal detail" not in response.content.decode()

    def test_unknown_url_returns_json_404(self):
        response = APIClient().get("/api/v1/does-not-exist/")
        assert response.status_code == 404
        assert response.json()["code"] == "not_found"

    def test_throttled_response_is_json(self, monkeypatch):
        rates = {**api_settings.DEFAULT_THROTTLE_RATES, "route_plans": "1/min"}
        monkeypatch.setattr("rest_framework.throttling.SimpleRateThrottle.THROTTLE_RATES", rates)
        client = APIClient()
        client.post(URL, {}, format="json")
        response = client.post(URL, {}, format="json")
        assert response.status_code == 429
        assert "detail" in response.json()
        assert "Retry-After" in response


def test_cached_provider_data_cannot_reset_rate_limits():
    """Rate-limit history lives in its own caches, so a full data cache cannot wipe it."""
    from django.core.cache import caches

    from planner.api.throttling import ClientRateThrottle, ClientScopedRateThrottle
    from planner.api.throttling import SharedRateThrottle as Shared

    data = caches["default"]
    assert ClientRateThrottle.cache is not data
    assert ClientScopedRateThrottle.cache is ClientRateThrottle.cache
    assert Shared.cache not in (data, ClientRateThrottle.cache)

    ClientRateThrottle.cache.set("throttle_probe", [1.0])
    Shared.cache.set("quota_probe", 1)
    for n in range(6000):  # more than the data cache holds
        data.set(f"filler-{n}", n)
    assert ClientRateThrottle.cache.get("throttle_probe") == [1.0]
    assert Shared.cache.get("quota_probe") == 1
