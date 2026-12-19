"""Provider-independent data structures shared by the domain layer.

Nothing in this package knows which routing or weather provider is used.
"""

from dataclasses import dataclass
from enum import IntEnum, StrEnum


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
