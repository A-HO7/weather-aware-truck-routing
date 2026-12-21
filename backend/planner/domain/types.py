"""Provider-independent data structures shared by the domain layer.

Nothing in this package knows which routing or weather provider is used.
"""

from dataclasses import dataclass
from enum import IntEnum, StrEnum

# GeoJSON order: (longitude, latitude).
Coordinate = tuple[float, float]


@dataclass(frozen=True)
class Place:
    label: str
    lat: float
    lon: float

    @property
    def coordinate(self) -> Coordinate:
        return (self.lon, self.lat)


class RouteSource(StrEnum):
    """Where a route came from, so the UI can label top-up routes honestly."""

    PROVIDER_PRIMARY = "provider_primary"
    PROVIDER_ALTERNATIVE = "provider_alternative"
    FALLBACK_ECO = "fallback_eco"
    FALLBACK_SHORTEST = "fallback_shortest"
    FALLBACK_TOLL_FREE = "fallback_toll_free"


@dataclass(frozen=True)
class ProviderRoute:
    """A route as returned by any routing provider, already normalized."""

    coordinates: tuple[Coordinate, ...]
    distance_miles: float
    duration_seconds: float
    source: RouteSource
    via: str | None = None
    # Provider travel-time profile: (miles from start, seconds from start) pairs,
    # in route order. Lets checkpoint ETAs follow real speeds (slow in cities, fast
    # on highways). Empty when the provider gives none.
    timing: tuple[tuple[float, float], ...] = ()


class RiskLevel(IntEnum):
    """Route-risk levels. The integer value is the weight used for average risk."""

    LOW = 0
    MODERATE = 1
    HIGH = 2
    SEVERE = 3
    NO_TRAVEL = 4

    @property
    def api_name(self) -> str:
        return self.name.lower()


class RiskDriver(StrEnum):
    """Condition that produced a checkpoint's risk level."""

    WIND = "wind"
    RAIN = "rain"
    SNOW = "snow"
    LOAD = "load"


@dataclass(frozen=True)
class Weather:
    """Normalized weather at one place and time.

    ``rain_in_per_hour`` already includes convective showers.
    """

    wind_mph: float
    rain_in_per_hour: float
    snow_in_per_hour: float


@dataclass(frozen=True)
class RiskAssessment:
    level: RiskLevel
    drivers: tuple[RiskDriver, ...]


@dataclass(frozen=True)
class CheckpointRisk:
    """A checkpoint's position along its route and its classified risk."""

    distance_miles: float
    level: RiskLevel


@dataclass(frozen=True)
class RiskInterval:
    """A stretch of route represented by one risk level."""

    from_mile: float
    to_mile: float
    level: RiskLevel

    @property
    def miles(self) -> float:
        return self.to_mile - self.from_mile


@dataclass(frozen=True)
class RouteSummary:
    """Distance-weighted risk totals for one route."""

    low_miles: float
    moderate_miles: float
    high_miles: float
    severe_miles: float
    no_travel_miles: float
    # Mean of Low..Severe weights over Low..Severe miles; None when there are none.
    average_risk: float | None

    @property
    def is_recommendation_eligible(self) -> bool:
        """Product policy: any No Travel mileage excludes a route from recommendation."""
        return self.no_travel_miles == 0


@dataclass(frozen=True)
class RouteEvaluation:
    """What the ranking engine needs to know about one route."""

    route_id: str
    duration_seconds: float
    summary: RouteSummary

    @property
    def is_recommendation_eligible(self) -> bool:
        return self.summary.is_recommendation_eligible
