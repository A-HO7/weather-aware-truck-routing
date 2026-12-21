"""Routing provider adapters.

Each adapter converts its provider's response into ``ProviderRoute`` objects
(GeoJSON-order coordinates, miles, seconds).

TomTom Routing API v1 (Calculate Route) with ``travelMode=truck`` and
``vehicleCommercial=true``. Only the cargo weight is known, not the truck's gross
or axle weight, so no vehicle weight is sent: the cargo weight is used in the
weather-risk rules instead (see the plan's truck-routing assumptions).
"""

import hashlib
import logging
import math
import time
from collections import Counter
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from enum import StrEnum

import httpx
from django.core.cache import BaseCache

from planner.domain.types import Coordinate, Place, ProviderRoute, RouteSource
from planner.integrations.http import error_reason, get_with_retries, new_client

logger = logging.getLogger(__name__)

TOMTOM_BASE_URL = "https://api.tomtom.com"
METERS_PER_MILE = 1609.344
MAX_ROUTES = 3
MAX_POINTS_PER_ROUTE = 200_000
MAX_RESPONSE_BYTES = 25 * 1024 * 1024
ROUTE_CACHE_TTL_SECONDS = 10 * 60
_NO_ROUTE_CODES = {"NO_ROUTE_FOUND", "MAP_MATCHING_FAILURE"}


class RouteVariant(StrEnum):
    """What kind of routes to ask the provider for."""

    DEFAULT = "default"  # fastest route plus up to two alternatives
    # One extra route each, used as disclosed top-ups when DEFAULT gives fewer than three:
    ECO = "eco"  # fuel-saving
    SHORTEST = "shortest"  # shortest distance
    TOLL_FREE = "toll_free"  # fastest without toll roads


_VARIANT_PARAMS: dict[RouteVariant, dict] = {
    RouteVariant.DEFAULT: {
        "routeType": "fastest",
        "maxAlternatives": 2,
        "alternativeType": "anyRoute",
    },
    RouteVariant.ECO: {"routeType": "eco", "maxAlternatives": 0},
    RouteVariant.SHORTEST: {"routeType": "shortest", "maxAlternatives": 0},
    RouteVariant.TOLL_FREE: {"routeType": "fastest", "avoid": "tollRoads", "maxAlternatives": 0},
}
_TOP_UP_SOURCES = {
    RouteVariant.ECO: RouteSource.FALLBACK_ECO,
    RouteVariant.SHORTEST: RouteSource.FALLBACK_SHORTEST,
    RouteVariant.TOLL_FREE: RouteSource.FALLBACK_TOLL_FREE,
}


# Long truck routes with alternatives take TomTom a while. Live tests (December 2026):
# Chicago -> New York 4 s, New York -> Miami 14 s, Key West -> Seattle (the longest
# trip in the lower 48 states) 23 s. 45 s leaves about twice that as a margin.
ROUTING_TIMEOUT = httpx.Timeout(45.0, connect=5.0)


class RoutingServiceError(Exception):
    """The routing provider failed or returned an unusable response."""


class RoutingNotConfiguredError(RoutingServiceError):
    """No routing provider credentials are configured."""


class RouteNotFoundError(Exception):
    """The provider found no route between the two places."""


class TomTomRoutingClient:
    def __init__(
        self,
        api_key: str,
        *,
        base_url: str = TOMTOM_BASE_URL,
        http_client: httpx.Client | None = None,
        cache: BaseCache | None = None,
        max_attempts: int = 2,
        backoff_seconds: float = 1.0,
        sleep: Callable[[float], None] = time.sleep,
        clock: Callable[[], datetime] = lambda: datetime.now(UTC),
    ):
        if not api_key:
            raise RoutingNotConfiguredError("TOMTOM_API_KEY is not set.")
        self._api_key = api_key
        self.base_url = base_url.rstrip("/")
        self.http = http_client or new_client(ROUTING_TIMEOUT)
        self.cache = cache
        self.max_attempts = max_attempts
        self.backoff_seconds = backoff_seconds
        self.sleep = sleep
        self.clock = clock

    def __repr__(self) -> str:  # never show the key in debug output
        return f"TomTomRoutingClient(base_url={self.base_url!r})"

    def get_routes(
        self, origin: Place, destination: Place, departure_time: datetime, variant: RouteVariant
    ) -> list[ProviderRoute]:
        if departure_time.tzinfo is None:
            raise ValueError("Departure time must be timezone-aware.")
        cache_key = self._cache_key(origin, destination, departure_time, variant)
        if self.cache and (cached := self.cache.get(cache_key)) is not None:
            return cached

        routes = self._request(origin, destination, departure_time, variant)
        if self.cache:
            self.cache.set(cache_key, routes, ROUTE_CACHE_TTL_SECONDS)
        return routes

    # -- request -----------------------------------------------------------------

    def _request(
        self, origin: Place, destination: Place, departure_time: datetime, variant: RouteVariant
    ) -> list[ProviderRoute]:
        locations = f"{origin.lat:.6f},{origin.lon:.6f}:{destination.lat:.6f},{destination.lon:.6f}"
        url = f"{self.base_url}/routing/1/calculateRoute/{locations}/json"
        params = {
            "key": self._api_key,
            "travelMode": "truck",
            "vehicleCommercial": "true",
            "traffic": "true",
            "departAt": self._depart_at(departure_time),
            "routeRepresentation": "polyline",
            "instructionsType": "coded",
            **_VARIANT_PARAMS[variant],
        }
        response = get_with_retries(
            self.http,
            url,
            params,
            provider="TomTom routing",
            error=RoutingServiceError,
            max_attempts=self.max_attempts,
            backoff_seconds=self.backoff_seconds,
            sleep=self.sleep,
            retry_read_timeouts=False,
        )
        if response.status_code == 200:
            if len(response.content) > MAX_RESPONSE_BYTES:
                raise RoutingServiceError("TomTom returned an unexpectedly large response.")
            return parse_routes(response, variant)
        if response.status_code == 400 and _error_code(response) in _NO_ROUTE_CODES:
            raise RouteNotFoundError(
                "No truck route was found between these places. "
                "Check that both are reachable by road."
            )
        if response.status_code in (401, 403):
            raise RoutingServiceError(f"TomTom rejected the API key (HTTP {response.status_code}).")
        raise RoutingServiceError(f"TomTom rejected the request: {error_reason(response)}")

    def _depart_at(self, departure_time: datetime) -> str:
        # Departures up to 15 minutes in the past are allowed; ask TomTom for "now".
        if departure_time <= self.clock() + timedelta(minutes=1):
            return "now"
        return departure_time.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")

    @staticmethod
    def _cache_key(
        origin: Place, destination: Place, departure_time: datetime, variant: RouteVariant
    ) -> str:
        raw = (
            f"{variant}|{origin.lat:.5f},{origin.lon:.5f}|{destination.lat:.5f},"
            f"{destination.lon:.5f}|{departure_time.astimezone(UTC):%Y-%m-%dT%H:%M}"
        )
        return "tomtom:route:v1:" + hashlib.sha256(raw.encode()).hexdigest()


# --- response parsing -------------------------------------------------------------


def parse_routes(response: httpx.Response, variant: RouteVariant) -> list[ProviderRoute]:
    try:
        raw_routes = response.json()["routes"]
        routes = [
            _parse_route(raw, _source(variant, index))
            for index, raw in enumerate(raw_routes[:MAX_ROUTES])
        ]
    except (KeyError, TypeError, ValueError) as exc:
        raise RoutingServiceError("TomTom returned an unexpected response.") from exc
    logger.info("TomTom %s: %d route(s)", variant, len(routes))
    return routes


def _source(variant: RouteVariant, index: int) -> RouteSource:
    if variant in _TOP_UP_SOURCES:
        return _TOP_UP_SOURCES[variant]
    return RouteSource.PROVIDER_PRIMARY if index == 0 else RouteSource.PROVIDER_ALTERNATIVE


def _parse_route(raw: dict, source: RouteSource) -> ProviderRoute:
    summary = raw["summary"]
    meters = float(summary["lengthInMeters"])
    seconds = float(summary["travelTimeInSeconds"])
    if not (meters > 0 and seconds > 0 and math.isfinite(meters) and math.isfinite(seconds)):
        raise ValueError("Route length and travel time must be positive.")

    coordinates: list[Coordinate] = []
    for leg in raw["legs"]:
        for point in leg["points"]:
            lat, lon = float(point["latitude"]), float(point["longitude"])
            if not (-90 <= lat <= 90 and -180 <= lon <= 180):
                raise ValueError("Route point out of range.")
            coordinates.append((lon, lat))
    if not 2 <= len(coordinates) <= MAX_POINTS_PER_ROUTE:
        raise ValueError("Route has an unusable number of points.")

    instructions = raw.get("guidance", {}).get("instructions", [])
    return ProviderRoute(
        coordinates=tuple(coordinates),
        distance_miles=meters / METERS_PER_MILE,
        duration_seconds=seconds,
        source=source,
        via=_main_roads(instructions, meters),
        timing=_timing(instructions),
    )


def _timing(instructions: list[dict]) -> tuple[tuple[float, float], ...]:
    """(miles, seconds) from the start at each guidance instruction.

    TomTom gives the running distance and travel time at every instruction, so
    checkpoint ETAs can follow the real speeds along the route. Malformed entries
    are skipped; the domain layer ignores points that go backwards.
    """
    timing = []
    for instruction in instructions:
        try:
            meters = float(instruction["routeOffsetInMeters"])
            seconds = float(instruction["travelTimeInSeconds"])
        except (KeyError, TypeError, ValueError):
            continue
        if math.isfinite(meters) and math.isfinite(seconds) and meters > 0 and seconds >= 0:
            timing.append((meters / METERS_PER_MILE, seconds))
    return tuple(timing)


def _main_roads(instructions: list[dict], route_meters: float, top: int = 2) -> str | None:
    """The road numbers the route spends the most distance on, e.g. ``I-80 E · I-90 E``."""
    distance_by_road: Counter[str] = Counter()
    for current, following in zip(instructions, [*instructions[1:], None], strict=True):
        roads = current.get("roadNumbers") or []
        if not roads:
            continue
        start = current.get("routeOffsetInMeters", 0)
        end = following.get("routeOffsetInMeters", route_meters) if following else route_meters
        distance_by_road[roads[0]] += max(0, end - start)
    names = [road for road, _ in distance_by_road.most_common(top)]
    return " · ".join(names) or None


def _error_code(response: httpx.Response) -> str | None:
    try:
        return response.json().get("detailedError", {}).get("code")
    except (ValueError, AttributeError):
        return None
