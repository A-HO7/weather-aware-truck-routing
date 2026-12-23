from datetime import timedelta

import pytest
from django.utils import timezone
from rest_framework.test import APIClient

from planner.integrations.routing import (
    RouteNotFoundError,
    RouteVariant,
    RoutingServiceError,
)
from planner.integrations.weather import (
    TooManyWeatherPointsError,
    WeatherBusyError,
    WeatherServiceError,
)
from planner.services.plan_trip import TripPlanningService, WeatherDataError
from planner.tests.fakes import FakeRouting, FakeWeather, make_route

URL = "/api/v1/route-plans/"
ROUTE = make_route([(-87.63, 41.88), (-80.0, 41.0), (-74.01, 40.71)], miles=790, hours=12.75)


def body(**overrides) -> dict:
    departure = (timezone.now() + timedelta(hours=1)).astimezone(timezone.get_fixed_timezone(-360))
    data = {
        "origin": {"label": "Chicago, IL", "lat": 41.8781, "lon": -87.6298},
        "destination": {"label": "New York, NY", "lat": 40.7128, "lon": -74.0060},
        "departure_time": departure.isoformat(),
        "load_weight_lb": 32000,
        "checkpoint_interval_miles": 25,
    }
    data.update(overrides)
    return data


def post(data):
    return APIClient().post(URL, data, format="json")


@pytest.fixture
def fake_service(monkeypatch):
    service = TripPlanningService(FakeRouting({RouteVariant.DEFAULT: [ROUTE]}), FakeWeather())
    monkeypatch.setattr("planner.api.views.build_trip_planning_service", lambda: service)
    return service


class TestValidation:
    def test_naive_departure_time_is_rejected(self):
        response = post(body(departure_time="2026-12-21T08:00:00"))
        assert response.status_code == 400
        assert "time-zone offset" in response.json()["departure_time"][0]

    def test_departure_more_than_15_minutes_ago_is_rejected(self):
        past = (timezone.now() - timedelta(minutes=16)).isoformat()
        response = post(body(departure_time=past))
        assert response.status_code == 400
        assert "15 minutes" in response.json()["departure_time"][0]

    def test_departure_whose_48_hour_horizon_is_beyond_the_forecast_is_rejected(self):
        late = (timezone.now() + timedelta(days=6)).isoformat()
        response = post(body(departure_time=late))
        assert response.status_code == 400
        assert "48-hour" in response.json()["departure_time"][0]

    @pytest.mark.parametrize("load", [0, -100])
    def test_load_must_be_positive(self, load):
        response = post(body(load_weight_lb=load))
        assert response.status_code == 400
        assert "load_weight_lb" in response.json()

    def test_load_has_an_upper_limit(self):
        assert post(body(load_weight_lb=200_000)).status_code != 400
        response = post(body(load_weight_lb=200_001))
        assert response.status_code == 400
        assert "200,000" in response.json()["load_weight_lb"][0]

    def test_interval_must_be_10_25_or_50(self):
        response = post(body(checkpoint_interval_miles=20))
        assert response.status_code == 400
        assert "checkpoint_interval_miles" in response.json()

    def test_origin_and_destination_must_differ(self):
        same = {"label": "Chicago, IL", "lat": 41.8781, "lon": -87.6298}
        response = post(body(destination=same))
        assert response.status_code == 400
        assert "destination" in response.json()

    @pytest.mark.parametrize("field", ["origin", "destination", "departure_time", "load_weight_lb"])
    def test_required_fields(self, field):
        data = body()
        del data[field]
        assert post(data).status_code == 400


class TestSuccess:
    def test_checkpoint_interval_defaults_to_25_miles(self, fake_service):
        data = body()
        del data["checkpoint_interval_miles"]
        response = post(data)
        assert response.status_code == 200
        distances = [cp["distance_miles"] for cp in response.json()["routes"][0]["checkpoints"]]
        assert distances[:3] == [0, 25, 50]

    def test_departure_a_few_minutes_ago_is_allowed(self, fake_service):
        recent = (timezone.now() - timedelta(minutes=5)).isoformat()
        assert post(body(departure_time=recent)).status_code == 200

    def test_response_follows_the_contract(self, fake_service):
        response = post(body())
        assert response.status_code == 200
        data = response.json()
        assert data["recommended_route_id"] == "route-1"
        assert data["recommendation_reason"]["decided_by"] == "only_eligible_route"
        assert data["routes_note"] == "Only 1 distinct route found for this trip."

        [route] = data["routes"]
        assert route["name"] == "Route A"
        assert route["geometry"]["type"] == "LineString"
        assert route["distance_miles"] == 790
        assert route["duration_seconds"] == 45900
        assert route["departure_time"].endswith("Z")
        assert set(route["summary"]) == {
            "low_miles",
            "moderate_miles",
            "high_miles",
            "severe_miles",
            "no_travel_miles",
            "average_risk",
        }
        assert route["summary"]["low_miles"] == 790
        assert route["summary"]["average_risk"] == 0

        checkpoint = route["checkpoints"][0]
        assert checkpoint["risk"] == "low"
        assert checkpoint["risk_drivers"] == []
        assert checkpoint["eta"].endswith("Z")
        assert len(route["checkpoints"]) == 33  # 0, 25, …, 775, 790
        assert route["risk_segments"][0]["risk"] == "low"


class TestErrors:
    def test_unconfigured_routing_provider(self):
        response = post(body())
        assert response.status_code == 503
        assert response.json()["code"] == "routing_not_configured"

    @pytest.mark.parametrize(
        ("error", "status", "code"),
        [
            (RouteNotFoundError("none"), 422, "no_route"),
            (RoutingServiceError("down"), 502, "routing_unavailable"),
            (WeatherServiceError("down"), 503, "weather_unavailable"),
            (TooManyWeatherPointsError("500 > 450"), 422, "too_many_checkpoints"),
            (WeatherBusyError("minute budget", retry_after_seconds=30), 503, "weather_busy"),
            (WeatherDataError("gap", code="forecast_coverage"), 422, "forecast_coverage"),
        ],
    )
    def test_provider_failures_map_to_clear_errors(self, monkeypatch, error, status, code):
        class Failing:
            def plan_trip(self, _request):
                raise error

        monkeypatch.setattr("planner.api.views.build_trip_planning_service", lambda: Failing())
        response = post(body())
        assert response.status_code == status
        assert response.json()["code"] == code


def test_weather_busy_tells_the_client_when_to_retry(monkeypatch):
    class Busy:
        def plan_trip(self, _request):
            raise WeatherBusyError("minute budget", retry_after_seconds=30)

    monkeypatch.setattr("planner.api.views.build_trip_planning_service", lambda: Busy())
    response = post(body())
    assert response.status_code == 503
    assert response["Retry-After"] == "30"
