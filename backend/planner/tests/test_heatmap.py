from datetime import UTC, datetime, timedelta

import pytest
from django.utils import timezone
from rest_framework.settings import api_settings
from rest_framework.test import APIClient

from planner.domain.sampling import Polyline
from planner.integrations.weather import HEATMAP_GRID_DEGREES, WeatherBusyError, snap_to_grid
from planner.services.heatmap import (
    CORRIDOR_OFFSET_MILES,
    FORECAST_HOURS,
    MAX_CORRIDOR_SPACING_MILES,
    MIN_SPACING_MILES,
    UNKNOWN_CODE,
    HeatmapRequest,
    HeatmapRoute,
    HeatmapService,
)
from planner.tests.fakes import FakeWeather

DEPARTURE = datetime(2026, 12, 21, 8, 20, tzinfo=UTC)
SHORT = HeatmapRoute("route-1", ((-90.0, 40.0), (-88.0, 40.0)))  # ~104 miles
CHICAGO_NY = HeatmapRoute("route-1", ((-87.63, 41.88), (-80.0, 41.0), (-74.01, 40.71)))


def request(*routes: HeatmapRoute, load: float = 32_000) -> HeatmapRequest:
    return HeatmapRequest(departure_time=DEPARTURE, load_weight_lb=load, routes=routes or (SHORT,))


def build(*routes: HeatmapRoute, weather=None, budget: int = 150, load: float = 32_000):
    weather = weather or FakeWeather()
    heatmap = HeatmapService(weather, sample_budget=budget).build(request(*routes, load=load))
    return heatmap, weather


class TestRiskCodes:
    def test_49_codes_for_hours_0_to_48(self):
        heatmap, _ = build()
        assert all(len(s.risk_codes) == FORECAST_HOURS + 1 == 49 for s in heatmap.samples)

    def test_every_sample_uses_the_same_moment_not_the_truck_eta(self):
        # 50 mph wind everywhere from the 18:00 reading. Departure is 08:20, so hour 10
        # (18:20) is the first hour whose nearest wind reading is 18:00.
        def windy_later(_point, time):
            return (50.0 if time >= datetime(2026, 12, 21, 18, tzinfo=UTC) else 5.0, 0.0, 0.0)

        heatmap, _ = build(CHICAGO_NY, weather=FakeWeather(windy_later))
        for sample in heatmap.samples:
            assert set(sample.risk_codes[:10]) == {0}
            # 45-55 mph with more than 30,000 lb is No Travel (code 4).
            assert set(sample.risk_codes[10:]) == {4}

    def test_load_rules_apply(self):
        heatmap, _ = build(weather=FakeWeather(lambda _p, _t: (50.0, 0.0, 0.0)), load=20_000)
        assert set(heatmap.samples[0].risk_codes) == {3}  # Severe without the heavy load

    def test_missing_values_are_unknown_not_low(self):
        heatmap, _ = build(weather=FakeWeather(lambda _p, _t: (None, 0.0, 0.0)))
        assert set(heatmap.samples[0].risk_codes) == {UNKNOWN_CODE}

    def test_hours_beyond_the_forecast_are_unknown(self):
        heatmap, _ = build(weather=FakeWeather(hours_available=25))
        codes = heatmap.samples[0].risk_codes
        assert codes[0] == 0
        assert codes[-1] == UNKNOWN_CODE

    def test_forecast_window_covers_departure_to_48_hours_later(self):
        _, weather = build()
        _, start, end = weather.requests[0]
        assert start == datetime(2026, 12, 21, 8, tzinfo=UTC)
        assert end == datetime(2026, 12, 23, 9, tzinfo=UTC)  # 08:20 + 48 h, rounded up
        assert weather.grids == [HEATMAP_GRID_DEGREES]


class TestSampling:
    def test_short_trip_gets_a_gap_free_three_row_corridor(self):
        heatmap, _ = build()
        assert heatmap.sample_spacing_miles == MIN_SPACING_MILES
        assert heatmap.lateral_offset_miles == CORRIDOR_OFFSET_MILES
        # SHORT runs east along latitude 40 from -90 to -88: one cell every 0.1°, no gaps.
        road = sorted(lon for lon, lat in (s.coordinate for s in heatmap.samples) if lat == 40.0)
        assert road == [round(-90 + n / 10, 4) for n in range(21)]
        # The side rows are the very next cells north and south.
        assert {lat for _, lat in (s.coordinate for s in heatmap.samples)} == {39.9, 40.0, 40.1}

    def test_samples_are_reported_at_their_cell_centre(self):
        heatmap, _ = build(CHICAGO_NY)
        assert heatmap.cell_size_degrees == HEATMAP_GRID_DEGREES
        for sample in heatmap.samples:
            assert sample.coordinate == snap_to_grid(sample.coordinate, HEATMAP_GRID_DEGREES)

    def test_side_rows_are_dropped_before_the_road_row_gets_gaps(self):
        heatmap, _ = build(CHICAGO_NY)  # ~720 miles: three gap-free rows do not fit
        assert heatmap.lateral_offset_miles == 0
        assert heatmap.sample_spacing_miles <= MAX_CORRIDOR_SPACING_MILES

    def test_long_trip_keeps_the_road_row_dense_instead(self):
        # Three separate Chicago-New York routes: three rows would need ~23-mile spacing.
        routes = [
            HeatmapRoute(f"route-{n}", tuple((lon, lat + n) for lon, lat in CHICAGO_NY.coordinates))
            for n in range(3)
        ]
        heatmap, _ = build(*routes)
        assert heatmap.lateral_offset_miles == 0
        assert heatmap.sample_spacing_miles > MAX_CORRIDOR_SPACING_MILES  # spread out: gaps
        assert len(heatmap.samples) <= 150

    @pytest.mark.parametrize("budget", [10, 40, 150])
    def test_weather_calls_never_exceed_the_budget(self, budget):
        long_routes = [
            HeatmapRoute(f"route-{n}", ((-122.4, 37.8 + n), (-74.0, 40.7 + n))) for n in range(3)
        ]
        heatmap, weather = build(*long_routes, budget=budget)
        assert len(heatmap.samples) <= budget
        assert weather.requests[0][0] == len(heatmap.samples)

    def test_samples_are_one_per_weather_cell(self):
        heatmap, _ = build(CHICAGO_NY)
        cells = [snap_to_grid(s.coordinate, HEATMAP_GRID_DEGREES) for s in heatmap.samples]
        assert len(cells) == len(set(cells))

    def test_overlapping_routes_share_samples(self):
        twin = HeatmapRoute("route-2", SHORT.coordinates)
        alone, _ = build(SHORT)
        both, _ = build(SHORT, twin)
        assert len(both.samples) == len(alone.samples)
        assert all(s.route_ids == ("route-1", "route-2") for s in both.samples)

    def test_samples_stay_near_the_route(self):
        heatmap, _ = build(CHICAGO_NY)
        line = Polyline(CHICAGO_NY.coordinates)
        assert all(0 <= s.distance_miles <= line.length + 0.01 for s in heatmap.samples)


# --- API ----------------------------------------------------------------------

URL = "/api/v1/route-plans/heatmap/"


def body(**overrides) -> dict:
    data = {
        "departure_time": (timezone.now() + timedelta(hours=1)).isoformat(),
        "load_weight_lb": 32000,
        "routes": [{"id": "route-1", "coordinates": [[-90.0, 40.0], [-88.0, 40.0]]}],
    }
    data.update(overrides)
    return data


def post(data):
    return APIClient().post(URL, data, format="json")


@pytest.fixture
def fake_service(monkeypatch):
    service = HeatmapService(FakeWeather(), sample_budget=150)
    monkeypatch.setattr("planner.api.views.build_heatmap_service", lambda: service)
    return service


class TestApi:
    def test_response_follows_the_contract(self, fake_service):
        response = post(body())
        assert response.status_code == 200
        data = response.json()
        assert set(data) == {
            "forecast_start_time",
            "sample_spacing_miles",
            "lateral_offset_miles",
            "cell_size_degrees",
            "samples",
        }
        sample = data["samples"][0]
        assert set(sample) == {"id", "route_ids", "coordinates", "distance_miles", "risk_codes"}
        assert sample["route_ids"] == ["route-1"]
        assert len(sample["risk_codes"]) == 49
        assert data["forecast_start_time"].endswith("Z")

    @pytest.mark.parametrize(
        "routes",
        [
            [],
            [{"id": f"route-{n}", "coordinates": [[0, 0], [1, 1]]} for n in range(4)],
            [{"id": "route-1", "coordinates": [[0, 0]]}],
            [{"id": "route-1", "coordinates": [[0, n / 1000] for n in range(501)]}],
            [{"id": "route-1", "coordinates": [[0, 0], [200, 0]]}],
            [{"id": "route-1", "coordinates": [[0, 0], [0, 91]]}],
            [{"id": "route-1", "coordinates": [[0, 0], [True, 1]]}],
            [{"id": "route-1", "coordinates": [[0, 0], ["1", 1]]}],
            [{"id": "route-1", "coordinates": [[0, 0], [1, 1, 1]]}],
            [{"id": "route-1", "coordinates": [[1, 1], [1, 1]]}],
            [{"id": "Route 1!", "coordinates": [[0, 0], [1, 1]]}],
            [{"id": "route-1", "coordinates": [[0, 0], [1, 1]]}] * 2,
            [{"id": "route-1", "coordinates": "not a list"}],
        ],
        ids=[
            "no-routes",
            "too-many-routes",
            "one-point",
            "too-many-points",
            "longitude-out-of-range",
            "latitude-out-of-range",
            "boolean",
            "string",
            "three-numbers",
            "zero-length",
            "bad-id",
            "duplicate-ids",
            "not-a-list",
        ],
    )
    def test_bad_route_lines_are_rejected(self, fake_service, routes):
        response = post(body(routes=routes))
        assert response.status_code == 400
        assert "routes" in response.json()

    def test_total_point_cap(self, fake_service):
        line = [[0, n / 1000] for n in range(500)]
        routes = [{"id": f"route-{n}", "coordinates": line} for n in range(3)]
        assert post(body(routes=routes)).status_code == 200  # exactly 1500 is allowed
        routes[0]["coordinates"] = [*line, [0, 1]]
        assert post(body(routes=routes)).status_code == 400

    def test_nan_is_rejected(self, fake_service):
        departure = (timezone.now() + timedelta(hours=1)).isoformat()
        raw = (
            f'{{"departure_time": "{departure}", "load_weight_lb": 32000, '
            '"routes": [{"id": "route-1", "coordinates": [[NaN, 40], [-88, 40]]}]}'
        )
        response = APIClient().post(URL, raw, content_type="application/json")
        assert response.status_code == 400

    def test_departure_rules_match_route_plans(self, fake_service):
        past = (timezone.now() - timedelta(minutes=20)).isoformat()
        response = post(body(departure_time=past))
        assert response.status_code == 400
        assert "departure_time" in response.json()

    @pytest.mark.parametrize("load", [0, -5])
    def test_load_must_be_positive(self, fake_service, load):
        assert post(body(load_weight_lb=load)).status_code == 400

    def test_oversized_body_is_refused_before_parsing(self, fake_service):
        padding = [[-90.0 + n / 1e5, 40.123456789] for n in range(3000)]
        response = post(body(routes=[{"id": "route-1", "coordinates": padding}]))
        assert response.status_code == 413
        assert response.json()["code"] == "payload_too_large"

    def test_weather_busy_tells_the_client_when_to_retry(self, monkeypatch):
        class Busy:
            def build(self, _request):
                raise WeatherBusyError("minute budget", retry_after_seconds=20)

        monkeypatch.setattr("planner.api.views.build_heatmap_service", lambda: Busy())
        response = post(body())
        assert response.status_code == 503
        assert response.json()["code"] == "weather_busy"
        assert response["Retry-After"] == "20"

    def test_heatmaps_have_their_own_rate_limit(self, monkeypatch, fake_service):
        rates = {**api_settings.DEFAULT_THROTTLE_RATES, "heatmaps": "2/min"}
        monkeypatch.setattr("rest_framework.throttling.SimpleRateThrottle.THROTTLE_RATES", rates)
        client = APIClient()
        statuses = [client.post(URL, {}, format="json").status_code for _ in range(3)]
        assert statuses == [400, 400, 429]

    def test_shared_cap_applies_across_clients(self, monkeypatch, fake_service):
        rates = {**api_settings.DEFAULT_THROTTLE_RATES, "heatmaps_global": "2/min"}
        monkeypatch.setattr("rest_framework.throttling.SimpleRateThrottle.THROTTLE_RATES", rates)
        statuses = [
            APIClient(REMOTE_ADDR=f"203.0.113.{n}").post(URL, {}, format="json").status_code
            for n in range(1, 4)
        ]
        assert statuses == [400, 400, 429]
