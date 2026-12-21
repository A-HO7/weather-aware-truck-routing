from datetime import UTC, datetime, timedelta

import httpx
import pytest
from django.core.cache.backends.locmem import LocMemCache

from planner.domain.types import RouteSource
from planner.integrations.routing import (
    RouteNotFoundError,
    RouteVariant,
    RoutingNotConfiguredError,
    RoutingServiceError,
    TomTomRoutingClient,
)
from planner.tests.fakes import CHICAGO, NEW_YORK

SECRET = "SECRET-TOMTOM-KEY-123"
NOW = datetime(2026, 12, 21, 12, 0, tzinfo=UTC)
DEPARTURE = datetime(2026, 12, 21, 14, 0, tzinfo=UTC)


def tomtom_route(miles=800.0, hours=12.0, points=((41.88, -87.63), (41.0, -80.0), (40.71, -74.0))):
    return {
        "summary": {"lengthInMeters": miles * 1609.344, "travelTimeInSeconds": hours * 3600},
        "legs": [{"points": [{"latitude": lat, "longitude": lon} for lat, lon in points]}],
        "guidance": {
            "instructions": [
                {"routeOffsetInMeters": 0, "travelTimeInSeconds": 0, "roadNumbers": ["I-90 E"]},
                {
                    "routeOffsetInMeters": 100_000,
                    "travelTimeInSeconds": 5400,
                    "roadNumbers": ["I-80 E"],
                },
                {"routeOffsetInMeters": 900_000, "roadNumbers": ["I-78 E"]},  # no time: skipped
                {"routeOffsetInMeters": 1_200_000, "travelTimeInSeconds": 40_000},
            ]
        },
    }


class Recorder:
    def __init__(self, *responses):
        self.responses = list(responses)
        self.requests: list[httpx.Request] = []

    def __call__(self, request):
        self.requests.append(request)
        response = self.responses.pop(0)
        if isinstance(response, Exception):
            raise response
        return response


def client(recorder, **kwargs):
    return TomTomRoutingClient(
        SECRET,
        http_client=httpx.Client(transport=httpx.MockTransport(recorder)),
        sleep=lambda _s: None,
        clock=lambda: NOW,
        **kwargs,
    )


def ok(*routes):
    return httpx.Response(200, json={"routes": list(routes)})


def test_default_request_asks_for_truck_routes_with_two_alternatives():
    recorder = Recorder(ok(tomtom_route()))
    client(recorder).get_routes(CHICAGO, NEW_YORK, DEPARTURE, RouteVariant.DEFAULT)
    request = recorder.requests[0]
    params = request.url.params
    assert "/routing/1/calculateRoute/41.878100,-87.629800:40.712800,-74.006000/json" in str(
        request.url.path
    )
    assert params["travelMode"] == "truck"
    assert params["vehicleCommercial"] == "true"
    assert params["routeType"] == "fastest"
    assert params["maxAlternatives"] == "2"
    assert params["departAt"] == "2026-12-21T14:00:00Z"
    assert params["key"] == SECRET
    assert "vehicleWeight" not in params  # cargo weight is not gross vehicle weight


def test_shortest_variant_requests_one_shortest_route():
    recorder = Recorder(ok(tomtom_route()))
    [route] = client(recorder).get_routes(CHICAGO, NEW_YORK, DEPARTURE, RouteVariant.SHORTEST)
    assert recorder.requests[0].url.params["routeType"] == "shortest"
    assert recorder.requests[0].url.params["maxAlternatives"] == "0"
    assert route.source == RouteSource.FALLBACK_SHORTEST


@pytest.mark.parametrize(
    ("variant", "expected", "source"),
    [
        (RouteVariant.ECO, {"routeType": "eco"}, RouteSource.FALLBACK_ECO),
        (
            RouteVariant.TOLL_FREE,
            {"routeType": "fastest", "avoid": "tollRoads"},
            RouteSource.FALLBACK_TOLL_FREE,
        ),
    ],
)
def test_extra_route_kinds(variant, expected, source):
    recorder = Recorder(ok(tomtom_route()))
    [route] = client(recorder).get_routes(CHICAGO, NEW_YORK, DEPARTURE, variant)
    params = recorder.requests[0].url.params
    assert {key: params[key] for key in expected} == expected
    assert params["maxAlternatives"] == "0"
    assert params["travelMode"] == "truck"
    assert route.source == source


def test_departure_in_the_past_is_sent_as_now():
    recorder = Recorder(ok(tomtom_route()))
    client(recorder).get_routes(CHICAGO, NEW_YORK, NOW - timedelta(minutes=5), RouteVariant.DEFAULT)
    assert recorder.requests[0].url.params["departAt"] == "now"


def test_routes_are_normalized():
    recorder = Recorder(ok(tomtom_route(), tomtom_route(miles=900, hours=13.5)))
    first, second = client(recorder).get_routes(CHICAGO, NEW_YORK, DEPARTURE, RouteVariant.DEFAULT)
    assert first.distance_miles == pytest.approx(800)
    assert first.duration_seconds == pytest.approx(12 * 3600)
    assert first.coordinates[0] == (-87.63, 41.88)  # GeoJSON order: lon, lat
    assert first.source == RouteSource.PROVIDER_PRIMARY
    assert second.source == RouteSource.PROVIDER_ALTERNATIVE
    # I-80 E covers 800 km, I-78 E 300 km, I-90 E 100 km.
    assert first.via == "I-80 E · I-78 E"


def test_at_most_three_routes_are_kept():
    recorder = Recorder(ok(*[tomtom_route()] * 5))
    routes = client(recorder).get_routes(CHICAGO, NEW_YORK, DEPARTURE, RouteVariant.DEFAULT)
    assert len(routes) == 3


def test_identical_requests_are_cached():
    recorder = Recorder(ok(tomtom_route()))
    routing = client(recorder, cache=LocMemCache("test-routing", {}))
    routing.get_routes(CHICAGO, NEW_YORK, DEPARTURE, RouteVariant.DEFAULT)
    routing.get_routes(CHICAGO, NEW_YORK, DEPARTURE, RouteVariant.DEFAULT)
    assert len(recorder.requests) == 1


@pytest.mark.parametrize("code", ["NO_ROUTE_FOUND", "MAP_MATCHING_FAILURE"])
def test_no_route_codes_become_route_not_found(code):
    body = {"detailedError": {"code": code, "message": "Engine error"}}
    with pytest.raises(RouteNotFoundError):
        client(Recorder(httpx.Response(400, json=body))).get_routes(
            CHICAGO, NEW_YORK, DEPARTURE, RouteVariant.DEFAULT
        )


class TestFailuresNeverExposeTheKey:
    def test_rejected_key(self):
        body = {"detailedError": {"code": "Unauthorized", "message": "missing credentials"}}
        with pytest.raises(RoutingServiceError) as exc:
            client(Recorder(httpx.Response(401, json=body))).get_routes(
                CHICAGO, NEW_YORK, DEPARTURE, RouteVariant.DEFAULT
            )
        assert "401" in str(exc.value)
        assert SECRET not in str(exc.value)

    def test_server_errors_are_retried_then_reported(self):
        recorder = Recorder(httpx.Response(503), httpx.Response(503))
        with pytest.raises(RoutingServiceError) as exc:
            client(recorder).get_routes(CHICAGO, NEW_YORK, DEPARTURE, RouteVariant.DEFAULT)
        assert len(recorder.requests) == 2
        assert SECRET not in str(exc.value)

    def test_network_error(self):
        recorder = Recorder(httpx.ConnectError("boom"), httpx.ConnectError("boom"))
        with pytest.raises(RoutingServiceError) as exc:
            client(recorder).get_routes(CHICAGO, NEW_YORK, DEPARTURE, RouteVariant.DEFAULT)
        assert SECRET not in str(exc.value)

    def test_slow_answer_is_not_sent_again(self):
        # TomTom was still computing; a second identical request would only double the wait.
        recorder = Recorder(httpx.ReadTimeout("slow"), ok(tomtom_route()))
        with pytest.raises(RoutingServiceError, match="did not answer in time") as exc:
            client(recorder).get_routes(CHICAGO, NEW_YORK, DEPARTURE, RouteVariant.DEFAULT)
        assert len(recorder.requests) == 1
        assert SECRET not in str(exc.value)

    def test_long_routes_get_a_longer_wait(self):
        routing = TomTomRoutingClient(SECRET)
        assert routing.http.timeout.read == 45.0
        assert routing.http.timeout.connect == 5.0

    def test_repr_hides_the_key(self):
        assert SECRET not in repr(client(Recorder()))


@pytest.mark.parametrize(
    "bad_route",
    [
        {"summary": {"lengthInMeters": 0, "travelTimeInSeconds": 10}, "legs": []},
        {"summary": {"lengthInMeters": 1000, "travelTimeInSeconds": 10}, "legs": [{"points": []}]},
        tomtom_route(points=((95.0, -87.0), (40.0, -74.0))),
        {"unexpected": True},
    ],
)
def test_malformed_routes_are_rejected(bad_route):
    with pytest.raises(RoutingServiceError):
        client(Recorder(ok(bad_route))).get_routes(
            CHICAGO, NEW_YORK, DEPARTURE, RouteVariant.DEFAULT
        )


def test_missing_key_is_not_configured():
    with pytest.raises(RoutingNotConfiguredError):
        TomTomRoutingClient("")


def test_naive_departure_is_rejected():
    with pytest.raises(ValueError):
        client(Recorder()).get_routes(
            CHICAGO, NEW_YORK, datetime(2026, 12, 21), RouteVariant.DEFAULT
        )


def test_travel_time_profile_comes_from_instructions():
    [route] = client(Recorder(ok(tomtom_route()))).get_routes(
        CHICAGO, NEW_YORK, DEPARTURE, RouteVariant.DEFAULT
    )
    (m1, t1), (m2, t2) = route.timing  # the instruction without a time is skipped
    assert (m1, t1) == (pytest.approx(100_000 / 1609.344), 5400)
    assert (m2, t2) == (pytest.approx(1_200_000 / 1609.344), 40_000)
