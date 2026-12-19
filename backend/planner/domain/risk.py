"""Weather and load risk classification.

The assessment's ranges overlap at their endpoints (for example 0.25 in/hr is
listed under both Moderate and High). These functions use non-overlapping
intervals so every value maps to exactly one level:

==========  ==========  ===============  ===============  ===================  ===========
Condition   Low         Moderate         High             Severe               No Travel
==========  ==========  ===============  ===============  ===================  ===========
Wind (mph)  < 25        25 to < 35       35 to < 45       45 to < 55           >= 55
Rain (in/h) < 0.10      0.10 to < 0.25   0.25 to < 0.50   0.50 to 1.00 incl.   > 1.00
Snow (in/h) < 0.5       0.5 to < 1.0     1.0 to < 2.0     2.0 to 3.0 incl.     > 3.0
==========  ==========  ===============  ===============  ===================  ===========

Load rules only affect wind (loads compared with strictly greater than):

* wind 45 to < 55 mph and load > 30,000 lb -> No Travel
* wind 35 to < 45 mph and load > 40,000 lb -> Severe
"""

import math

from planner.domain.types import RiskAssessment, RiskDriver, RiskLevel, Weather

WIND_MODERATE_MPH = 25.0
WIND_HIGH_MPH = 35.0
WIND_SEVERE_MPH = 45.0
WIND_NO_TRAVEL_MPH = 55.0

RAIN_MODERATE_IN = 0.10
RAIN_HIGH_IN = 0.25
RAIN_SEVERE_IN = 0.50
RAIN_NO_TRAVEL_ABOVE_IN = 1.00

SNOW_MODERATE_IN = 0.5
SNOW_HIGH_IN = 1.0
SNOW_SEVERE_IN = 2.0
SNOW_NO_TRAVEL_ABOVE_IN = 3.0

LOAD_NO_TRAVEL_IN_SEVERE_WIND_LB = 30_000
LOAD_SEVERE_IN_HIGH_WIND_LB = 40_000


def _require_non_negative(name: str, value: float) -> None:
    if math.isnan(value) or value < 0:
        raise ValueError(f"{name} must be a non-negative number, got {value!r}")


def classify_base_wind(wind_mph: float) -> RiskLevel:
    """Wind level before any load adjustment."""
    _require_non_negative("wind_mph", wind_mph)
    if wind_mph >= WIND_NO_TRAVEL_MPH:
        return RiskLevel.NO_TRAVEL
    if wind_mph >= WIND_SEVERE_MPH:
        return RiskLevel.SEVERE
    if wind_mph >= WIND_HIGH_MPH:
        return RiskLevel.HIGH
    if wind_mph >= WIND_MODERATE_MPH:
        return RiskLevel.MODERATE
    return RiskLevel.LOW


def classify_wind(wind_mph: float, load_weight_lb: float) -> RiskLevel:
    """Wind level including the assessment's load rules."""
    _require_non_negative("load_weight_lb", load_weight_lb)
    base = classify_base_wind(wind_mph)
    if base == RiskLevel.SEVERE and load_weight_lb > LOAD_NO_TRAVEL_IN_SEVERE_WIND_LB:
        return RiskLevel.NO_TRAVEL
    if base == RiskLevel.HIGH and load_weight_lb > LOAD_SEVERE_IN_HIGH_WIND_LB:
        return RiskLevel.SEVERE
    return base


def classify_rain(rain_in_per_hour: float) -> RiskLevel:
    _require_non_negative("rain_in_per_hour", rain_in_per_hour)
    if rain_in_per_hour > RAIN_NO_TRAVEL_ABOVE_IN:
        return RiskLevel.NO_TRAVEL
    if rain_in_per_hour >= RAIN_SEVERE_IN:
        return RiskLevel.SEVERE
    if rain_in_per_hour >= RAIN_HIGH_IN:
        return RiskLevel.HIGH
    if rain_in_per_hour >= RAIN_MODERATE_IN:
        return RiskLevel.MODERATE
    return RiskLevel.LOW


def classify_snow(snow_in_per_hour: float) -> RiskLevel:
    _require_non_negative("snow_in_per_hour", snow_in_per_hour)
    if snow_in_per_hour > SNOW_NO_TRAVEL_ABOVE_IN:
        return RiskLevel.NO_TRAVEL
    if snow_in_per_hour >= SNOW_SEVERE_IN:
        return RiskLevel.SEVERE
    if snow_in_per_hour >= SNOW_HIGH_IN:
        return RiskLevel.HIGH
    if snow_in_per_hour >= SNOW_MODERATE_IN:
        return RiskLevel.MODERATE
    return RiskLevel.LOW


def classify_weather(weather: Weather, load_weight_lb: float) -> RiskAssessment:
    """Overall risk is the worst of wind, rain, and snow.

    ``drivers`` lists every condition at that worst level (empty when Low).
    ``LOAD`` is added when the load rules raised the wind level.
    """
    wind = classify_wind(weather.wind_mph, load_weight_lb)
    levels = {
        RiskDriver.WIND: wind,
        RiskDriver.RAIN: classify_rain(weather.rain_in_per_hour),
        RiskDriver.SNOW: classify_snow(weather.snow_in_per_hour),
    }
    worst = max(levels.values())
    if worst == RiskLevel.LOW:
        return RiskAssessment(level=worst, drivers=())

    drivers = [condition for condition, level in levels.items() if level == worst]
    if RiskDriver.WIND in drivers and wind > classify_base_wind(weather.wind_mph):
        drivers.append(RiskDriver.LOAD)
    return RiskAssessment(level=worst, drivers=tuple(drivers))
