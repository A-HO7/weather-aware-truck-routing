"""Trip planning use case: routes → checkpoints → weather → risk → ranking.

The service depends on two small interfaces (``RoutingProvider`` and
``WeatherProvider``) rather than concrete APIs, so providers can be swapped and
the workflow can be tested with fakes.
"""

import logging
from collections.abc import Sequence
from dataclasses import dataclass, replace
from datetime import UTC, datetime, timedelta
from typing import Protocol

from planner.domain.forecast import (
    ForecastCoverageError,
    HourlyForecast,
    MissingWeatherError,
    weather_at,
)
from planner.domain.ranking import (
    RecommendationReason,
    merge_intervals,
    rank_routes,
    risk_intervals,
    summarize_route,
)
from planner.domain.risk import classify_weather
from planner.domain.route_options import add_distinct_routes
from planner.domain.sampling import (
    CheckpointPosition,
    Polyline,
    generate_checkpoints,
    simplify,
)
from planner.domain.types import (
    CheckpointRisk,
    Coordinate,
    Place,
    ProviderRoute,
    RiskAssessment,
    RiskLevel,
    RouteEvaluation,
    RouteSource,
    RouteSummary,
    Weather,
)
from planner.integrations.routing import RouteNotFoundError, RouteVariant, RoutingServiceError

logger = logging.getLogger(__name__)

TARGET_ROUTE_COUNT = 3
# Tried in this order when the provider gives fewer than three distinct routes. In
# live tests eco found a new route most often (Key West -> Seattle, Denver -> Phoenix).
TOP_UP_VARIANTS = (RouteVariant.ECO, RouteVariant.SHORTEST, RouteVariant.TOLL_FREE)
_TOP_UP_LABELS = {
    RouteSource.FALLBACK_ECO: "a fuel-saving (eco) option",
    RouteSource.FALLBACK_SHORTEST: "a shortest-distance option",
    RouteSource.FALLBACK_TOLL_FREE: "a toll-free option",
}
# Display geometry tolerance (~100 ft): ~10x fewer points, risk math uses full detail.
DISPLAY_TOLERANCE_MILES = 0.02


class RoutingProvider(Protocol):
    def get_routes(
        self, origin: Place, destination: Place, departure_time: datetime, variant: RouteVariant
    ) -> list[ProviderRoute]: ...


class WeatherProvider(Protocol):
    def get_hourly_forecasts(
        self, points: Sequence[Coordinate], start: datetime, end: datetime
    ) -> list[HourlyForecast]: ...


class WeatherDataError(Exception):
    """Required route-checkpoint weather is unavailable; no partial plan is returned."""

    def __init__(self, message: str, code: str):
        super().__init__(message)
        self.code = code


# --- Input and output ---------------------------------------------------------


@dataclass(frozen=True)
class TripRequest:
    origin: Place
    destination: Place
    departure_time: datetime  # timezone-aware
    load_weight_lb: float
    checkpoint_interval_miles: int


@dataclass(frozen=True)
class PlannedCheckpoint:
    id: str
    index: int
    coordinate: Coordinate
    distance_miles: float
    eta: datetime
    weather: Weather
    risk: RiskAssessment


@dataclass(frozen=True)
class RiskSegment:
    from_mile: float
    to_mile: float
    level: RiskLevel
    coordinates: list[Coordinate]


@dataclass(frozen=True)
class PlannedRoute:
    id: str
    name: str
    via: str | None
    source: RouteSource
    coordinates: tuple[Coordinate, ...]
    distance_miles: float
    duration_seconds: float
    departure_time: datetime
    arrival_time: datetime
    summary: RouteSummary
    ineligibility_reason: str | None
    risk_segments: list[RiskSegment]
    checkpoints: list[PlannedCheckpoint]

    @property
    def is_recommendation_eligible(self) -> bool:
        return self.summary.is_recommendation_eligible


@dataclass(frozen=True)
class TripPlan:
    routes: list[PlannedRoute]  # display order
    recommended_route_id: str | None
    recommendation_reason: RecommendationReason | None
    routes_note: str | None


# --- Service ------------------------------------------------------------------


class TripPlanningService:
    def __init__(self, routing: RoutingProvider, weather: WeatherProvider):
        self.routing = routing
        self.weather = weather

    def plan_trip(self, request: TripRequest) -> TripPlan:
        departure = request.departure_time.astimezone(UTC)
        provider_routes = self._collect_routes(request, departure)

        positions = [
            generate_checkpoints(
                route.coordinates,
                distance_miles=route.distance_miles,
                duration_seconds=route.duration_seconds,
                departure_time=departure,
                interval_miles=request.checkpoint_interval_miles,
                timing=route.timing,
            )
            for route in provider_routes
        ]
        forecasts = self._fetch_forecasts(positions, departure)

        drafts = []
        for number, (route, route_positions) in enumerate(
            zip(provider_routes, positions, strict=True), start=1
        ):
            route_id = f"route-{number}"
            checkpoints = [
                self._assess(route_id, position, forecasts, request.load_weight_lb)
                for position in route_positions
            ]
            drafts.append(self._build_route(route_id, route, departure, checkpoints))

        ranking = rank_routes(
            [RouteEvaluation(d.id, d.duration_seconds, d.summary) for d in drafts]
        )
        by_id = {d.id: d for d in drafts}
        ordered = [
            _with_name(by_id[e.route_id], f"Route {chr(ord('A') + i)}")
            for i, e in enumerate(ranking.display_order)
        ]
        return TripPlan(
            routes=ordered,
            recommended_route_id=ranking.recommended.route_id if ranking.recommended else None,
            recommendation_reason=ranking.reason,
            routes_note=_routes_note(ordered),
        )

    # -- steps -----------------------------------------------------------------

    def _collect_routes(self, request: TripRequest, departure: datetime) -> list[ProviderRoute]:
        """Up to three distinct routes.

        The provider's own alternatives come first. If they are fewer than three,
        extra routes are asked for one kind at a time (eco, shortest, toll-free),
        stopping as soon as there are three distinct routes. Each extra route is
        labelled with its kind. A failed extra request is skipped: the routes
        already found are still a valid answer.
        """
        o, d = request.origin, request.destination
        routes = add_distinct_routes(
            [], self.routing.get_routes(o, d, departure, RouteVariant.DEFAULT)
        )
        if not routes:
            raise RouteNotFoundError("No route was found between these places.")
        for variant in TOP_UP_VARIANTS:
            if len(routes) >= TARGET_ROUTE_COUNT:
                break
            try:
                extra = self.routing.get_routes(o, d, departure, variant)
            except (RoutingServiceError, RouteNotFoundError) as exc:
                logger.warning("Extra %s route skipped: %s", variant, exc.__class__.__name__)
                continue
            routes = add_distinct_routes(routes, extra)
        return routes[:TARGET_ROUTE_COUNT]

    def _fetch_forecasts(
        self, positions: list[list[CheckpointPosition]], departure: datetime
    ) -> dict[Coordinate, HourlyForecast]:
        points = list(dict.fromkeys(p.coordinate for route in positions for p in route))
        latest_eta = max(p.eta for route in positions for p in route)
        forecasts = self.weather.get_hourly_forecasts(
            points, _floor_hour(departure), _ceil_hour(latest_eta)
        )
        return dict(zip(points, forecasts, strict=True))

    @staticmethod
    def _assess(
        route_id: str,
        position: CheckpointPosition,
        forecasts: dict[Coordinate, HourlyForecast],
        load_weight_lb: float,
    ) -> PlannedCheckpoint:
        try:
            weather = weather_at(forecasts[position.coordinate], position.eta)
        except ForecastCoverageError as exc:
            raise WeatherDataError(
                "The weather forecast does not cover the whole trip. "
                "Choose an earlier departure or a shorter trip.",
                code="forecast_coverage",
            ) from exc
        except MissingWeatherError as exc:
            raise WeatherDataError(
                "Weather data is missing for part of the route.", code="weather_missing"
            ) from exc
        return PlannedCheckpoint(
            id=f"{route_id}-cp-{position.index}",
            index=position.index,
            coordinate=position.coordinate,
            distance_miles=position.distance_miles,
            eta=position.eta,
            weather=weather,
            risk=classify_weather(weather, load_weight_lb),
        )

    @staticmethod
    def _build_route(
        route_id: str,
        route: ProviderRoute,
        departure: datetime,
        checkpoints: list[PlannedCheckpoint],
    ) -> PlannedRoute:
        intervals = risk_intervals(
            [CheckpointRisk(cp.distance_miles, cp.risk.level) for cp in checkpoints],
            route.distance_miles,
        )
        summary = summarize_route(intervals)
        # Simplify once for display, then cut the risk segments from the simplified line.
        display_line = Polyline(simplify(route.coordinates, DISPLAY_TOLERANCE_MILES))
        scale = display_line.length / route.distance_miles
        segments = [
            RiskSegment(
                from_mile=i.from_mile,
                to_mile=i.to_mile,
                level=i.level,
                coordinates=display_line.slice(i.from_mile * scale, i.to_mile * scale),
            )
            for i in merge_intervals(intervals)
        ]
        reason = (
            None
            if summary.is_recommendation_eligible
            else f"{summary.no_travel_miles:.1f} miles with No Travel conditions."
        )
        return PlannedRoute(
            id=route_id,
            name=route_id,
            via=route.via,
            source=route.source,
            coordinates=display_line.coordinates,
            distance_miles=route.distance_miles,
            duration_seconds=route.duration_seconds,
            departure_time=departure,
            arrival_time=departure + timedelta(seconds=route.duration_seconds),
            summary=summary,
            ineligibility_reason=reason,
            risk_segments=segments,
            checkpoints=checkpoints,
        )


# --- helpers ------------------------------------------------------------------


def _floor_hour(moment: datetime) -> datetime:
    return moment.replace(minute=0, second=0, microsecond=0)


def _ceil_hour(moment: datetime) -> datetime:
    floored = _floor_hour(moment)
    return floored if floored == moment else floored + timedelta(hours=1)


def _with_name(route: PlannedRoute, name: str) -> PlannedRoute:
    return replace(route, name=name)


def _routes_note(routes: list[PlannedRoute]) -> str | None:
    notes = []
    extras = [
        f"{r.name} is {_TOP_UP_LABELS[r.source]}" for r in routes if r.source in _TOP_UP_LABELS
    ]
    if extras:
        notes.append(
            f"{' and '.join(extras)}, added because the routing provider returned fewer than "
            "three distinct routes."
        )
    if len(routes) < TARGET_ROUTE_COUNT:
        count = len(routes)
        notes.append(f"Only {count} distinct route{'s' if count != 1 else ''} found for this trip.")
    return " ".join(notes) or None
