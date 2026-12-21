from datetime import UTC, datetime, timedelta, timezone

import pytest

from planner.domain.types import RiskLevel, RouteSource
from planner.integrations.routing import RouteNotFoundError, RouteVariant, RoutingServiceError
from planner.services.plan_trip import TripPlanningService, TripRequest, WeatherDataError
from planner.tests.fakes import CHICAGO, NEW_YORK, FakeRouting, FakeWeather, make_route

STRAIGHT = [(-90.0, 40.0), (-89.0, 40.0), (-88.0, 40.0)]
NUDGED = [(-90.0, 40.0005), (-89.0, 40.0005), (-88.0, 40.0005)]
NORTH = [(-90.0, 40.0), (-89.0, 40.5), (-88.0, 40.0)]
SOUTH = [(-90.0, 40.0), (-89.0, 39.5), (-88.0, 40.0)]

DEPARTURE = datetime(2026, 12, 21, 14, 20, tzinfo=UTC)

straight = make_route(STRAIGHT, miles=106, hours=2, source=RouteSource.PROVIDER_PRIMARY, via="I-80")
north = make_route(NORTH, miles=115, hours=2.2)
south = make_route(SOUTH, miles=115, hours=2.5)


def snow_north_of_40_3(point, _time):
    return (5.0, 0.0, 2.5) if point[1] > 40.3 else (5.0, 0.0, 0.0)


def request(departure=DEPARTURE, interval=10, load=32_000) -> TripRequest:
    return TripRequest(CHICAGO, NEW_YORK, departure, load, interval)


def plan(routing, weather=None, **kwargs):
    return TripPlanningService(routing, weather or FakeWeather()).plan_trip(request(**kwargs))


class TestRecommendation:
    def setup_method(self):
        self.routing = FakeRouting({RouteVariant.DEFAULT: [straight, north, south]})
        self.result = plan(self.routing, FakeWeather(snow_north_of_40_3))

    def test_route_through_severe_snow_is_ranked_last(self):
        assert [r.id for r in self.result.routes] == ["route-1", "route-3", "route-2"]
        assert [r.name for r in self.result.routes] == ["Route A", "Route B", "Route C"]
        northern = self.result.routes[2]
        assert northern.summary.severe_miles > 0
        assert northern.is_recommendation_eligible  # Severe is not No Travel

    def test_fastest_of_the_equally_safe_routes_is_recommended(self):
        assert self.result.recommended_route_id == "route-1"
        assert self.result.recommendation_reason.decided_by == "duration"

    def test_no_top_up_request_when_three_distinct_routes_exist(self):
        assert self.routing.calls == [RouteVariant.DEFAULT]
        assert self.result.routes_note is None

    def test_checkpoints_carry_etas_weather_and_risk(self):
        route = self.result.routes[0]
        first, last = route.checkpoints[0], route.checkpoints[-1]
        assert first.eta == DEPARTURE
        assert last.eta == DEPARTURE + timedelta(hours=2)
        assert last.distance_miles == 106
        assert first.id == "route-1-cp-0"
        assert first.risk.level == RiskLevel.LOW

    def test_risk_segments_cover_the_whole_route(self):
        northern = self.result.routes[2]
        segments = northern.risk_segments
        assert segments[0].from_mile == 0
        assert segments[-1].to_mile == pytest.approx(115)
        assert {s.level for s in segments} == {RiskLevel.LOW, RiskLevel.SEVERE}
        assert all(len(s.coordinates) >= 2 for s in segments)

    def test_route_keeps_provider_metadata(self):
        route = self.result.routes[0]
        assert (route.via, route.source) == ("I-80", RouteSource.PROVIDER_PRIMARY)
        assert route.arrival_time == DEPARTURE + timedelta(hours=2)


def test_weather_window_spans_departure_hour_to_latest_eta():
    weather = FakeWeather()
    plan(FakeRouting({RouteVariant.DEFAULT: [straight, north, south]}), weather)
    [(_, start, end)] = weather.requests
    assert start == datetime(2026, 12, 21, 14, tzinfo=UTC)
    assert end == datetime(2026, 12, 21, 17, tzinfo=UTC)  # 14:20 + 2.5 h = 16:50 → 17:00


def test_departure_in_another_time_zone_is_normalized_to_utc():
    chicago_departure = DEPARTURE.astimezone(timezone(timedelta(hours=-6)))
    result = plan(FakeRouting({RouteVariant.DEFAULT: [straight]}), departure=chicago_departure)
    assert result.routes[0].departure_time.tzinfo == UTC


class TestRouteTopUp:
    def test_extra_kinds_are_tried_in_order_until_three_routes(self):
        eco = make_route(NORTH, miles=115, hours=2.3, source=RouteSource.FALLBACK_ECO)
        shortest = make_route(SOUTH, miles=112, hours=2.6, source=RouteSource.FALLBACK_SHORTEST)
        routing = FakeRouting(
            {
                RouteVariant.DEFAULT: [straight],
                RouteVariant.ECO: [eco],
                RouteVariant.SHORTEST: [shortest],
            }
        )
        result = plan(routing)
        # Three distinct routes after the shortest request: toll-free is never asked for.
        assert routing.calls == [RouteVariant.DEFAULT, RouteVariant.ECO, RouteVariant.SHORTEST]
        assert len(result.routes) == 3
        assert "a fuel-saving (eco) option and" in result.routes_note
        assert "a shortest-distance option, added because" in result.routes_note

    def test_duplicate_alternative_is_dropped_and_every_extra_kind_tried(self):
        fallback = make_route(SOUTH, miles=112, hours=2.6, source=RouteSource.FALLBACK_SHORTEST)
        nudged = make_route(NUDGED, miles=106, hours=2)
        routing = FakeRouting(
            {RouteVariant.DEFAULT: [straight, nudged], RouteVariant.SHORTEST: [fallback]}
        )
        result = plan(routing)
        assert routing.calls == [
            RouteVariant.DEFAULT,
            RouteVariant.ECO,
            RouteVariant.SHORTEST,
            RouteVariant.TOLL_FREE,
        ]
        assert len(result.routes) == 2
        assert RouteSource.FALLBACK_SHORTEST in {r.source for r in result.routes}
        assert "shortest-distance option" in result.routes_note
        assert "Only 2 distinct routes" in result.routes_note

    def test_a_failed_extra_request_is_skipped(self):
        toll_free = make_route(SOUTH, miles=118, hours=2.4, source=RouteSource.FALLBACK_TOLL_FREE)

        class FlakyRouting(FakeRouting):
            def get_routes(self, origin, destination, departure_time, variant):
                if variant == RouteVariant.ECO:
                    self.calls.append(variant)
                    raise RoutingServiceError("TomTom routing did not answer in time.")
                return super().get_routes(origin, destination, departure_time, variant)

        routing = FlakyRouting(
            {RouteVariant.DEFAULT: [straight], RouteVariant.TOLL_FREE: [toll_free]}
        )
        result = plan(routing)
        assert len(result.routes) == 2
        assert "a toll-free option" in result.routes_note

    def test_duplicate_top_up_route_is_not_added(self):
        routing = FakeRouting({RouteVariant.DEFAULT: [straight], RouteVariant.SHORTEST: [straight]})
        result = plan(routing)
        assert len(result.routes) == 1
        assert result.routes_note == "Only 1 distinct route found for this trip."

    def test_no_routes_at_all(self):
        routing = FakeRouting({RouteVariant.DEFAULT: []})
        with pytest.raises(RouteNotFoundError):
            plan(routing)
        assert routing.calls == [RouteVariant.DEFAULT]


class TestWeatherFailures:
    def test_forecast_that_ends_before_arrival_fails_the_plan(self):
        with pytest.raises(WeatherDataError) as exc:
            plan(FakeRouting({RouteVariant.DEFAULT: [straight]}), FakeWeather(hours_available=1))
        assert exc.value.code == "forecast_coverage"

    def test_missing_checkpoint_weather_fails_the_plan(self):
        weather = FakeWeather(lambda _p, _t: (None, 0.0, 0.0))
        with pytest.raises(WeatherDataError) as exc:
            plan(FakeRouting({RouteVariant.DEFAULT: [straight]}), weather)
        assert exc.value.code == "weather_missing"


def test_no_recommendation_when_every_route_has_no_travel():
    weather = FakeWeather(lambda _p, _t: (60.0, 0.0, 0.0))
    result = plan(FakeRouting({RouteVariant.DEFAULT: [straight, north, south]}), weather)
    assert result.recommended_route_id is None
    assert result.recommendation_reason is None
    assert all(not r.is_recommendation_eligible for r in result.routes)
    assert all("No Travel" in r.ineligibility_reason for r in result.routes)


def test_load_weight_changes_wind_risk():
    weather = FakeWeather(lambda _p, _t: (40.0, 0.0, 0.0))
    routing = FakeRouting({RouteVariant.DEFAULT: [straight]})
    light = plan(routing, weather, load=20_000).routes[0]
    heavy = plan(routing, weather, load=45_000).routes[0]
    assert light.summary.high_miles == pytest.approx(106)
    assert heavy.summary.severe_miles == pytest.approx(106)
