"""Deterministic test doubles for the routing and weather providers."""

from collections.abc import Callable, Sequence
from datetime import datetime, timedelta

from planner.domain.forecast import HourlyForecast
from planner.domain.types import Coordinate, Place, ProviderRoute, RouteSource
from planner.integrations.routing import RouteVariant

CHICAGO = Place("Chicago, IL", 41.8781, -87.6298)
NEW_YORK = Place("New York, NY", 40.7128, -74.0060)

# (point, time) -> (wind_mph, rain_in, snow_in); None means a missing value.
WeatherFn = Callable[[Coordinate, datetime], tuple[float | None, float | None, float | None]]


def calm(_point: Coordinate, _time: datetime) -> tuple[float, float, float]:
    return (5.0, 0.0, 0.0)


def make_route(
    waypoints: Sequence[Coordinate],
    *,
    miles: float,
    hours: float,
    source: RouteSource = RouteSource.PROVIDER_ALTERNATIVE,
    via: str | None = None,
) -> ProviderRoute:
    return ProviderRoute(
        coordinates=tuple(waypoints),
        distance_miles=miles,
        duration_seconds=hours * 3600,
        source=source,
        via=via,
    )


class FakeRouting:
    def __init__(self, routes: dict[RouteVariant, list[ProviderRoute]]):
        self.routes = routes
        self.calls: list[RouteVariant] = []

    def get_routes(
        self, origin: Place, destination: Place, departure_time: datetime, variant: RouteVariant
    ) -> list[ProviderRoute]:
        self.calls.append(variant)
        return list(self.routes.get(variant, []))


class FakeWeather:
    def __init__(self, fn: WeatherFn = calm, *, hours_available: int | None = None):
        self.fn = fn
        self.hours_available = hours_available
        self.requests: list[tuple[int, datetime, datetime]] = []
        self.grids: list[float] = []

    def get_hourly_forecasts(
        self, points: Sequence[Coordinate], start: datetime, end: datetime, *, grid: float = 0.01
    ) -> list[HourlyForecast]:
        self.requests.append((len(points), start, end))
        self.grids.append(grid)
        hours = int((end - start).total_seconds() // 3600) + 1
        if self.hours_available is not None:
            hours = min(hours, self.hours_available)
        times = tuple(start + timedelta(hours=h) for h in range(hours))
        forecasts = []
        for point in points:
            values = [self.fn(point, t) for t in times]
            forecasts.append(
                HourlyForecast(
                    times=times,
                    wind_mph=tuple(v[0] for v in values),
                    rain_in=tuple(v[1] for v in values),
                    snow_in=tuple(v[2] for v in values),
                )
            )
        return forecasts
