"""Matching hourly forecasts to a moment in time.

Open-Meteo hourly values have different time meanings:

* Wind is an instantaneous reading at the timestamp. Use the nearest hour.
* Rain, showers, and snowfall are totals for the hour *ending* at the
  timestamp. For 10:20 use the bucket labelled 11:00 (10:00–11:00): the first
  timestamp at or after the target time.

The hourly bucket is the forecast resolution the provider offers; it is not a
minute-precise observation.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta

from planner.domain.types import Weather

_ONE_HOUR = timedelta(hours=1)
_HALF_HOUR = timedelta(minutes=30)


class ForecastCoverageError(Exception):
    """The forecast does not cover the requested time."""


class MissingWeatherError(Exception):
    """The forecast covers the time but a required value is missing."""


@dataclass(frozen=True)
class HourlyForecast:
    """Normalized hourly forecast for one location. ``times`` are UTC, ascending, hourly."""

    times: tuple[datetime, ...]
    wind_mph: tuple[float | None, ...]
    rain_in: tuple[float | None, ...]  # rain + showers in the preceding hour
    snow_in: tuple[float | None, ...]  # snowfall in the preceding hour

    def __post_init__(self) -> None:
        lengths = {len(self.times), len(self.wind_mph), len(self.rain_in), len(self.snow_in)}
        if len(lengths) != 1:
            raise ValueError("Forecast series must all have the same length.")


def precipitation_index(times: Sequence[datetime], at: datetime) -> int:
    """Index of the hour-ending bucket that contains ``at``."""
    for i, t in enumerate(times):
        if t >= at:
            if t - at < _ONE_HOUR:
                return i
            break
    raise ForecastCoverageError(f"No precipitation forecast covers {at.isoformat()}.")


def wind_index(times: Sequence[datetime], at: datetime) -> int:
    """Index of the hourly reading nearest to ``at`` (the earlier one on a tie)."""
    if not times:
        raise ForecastCoverageError("The forecast is empty.")
    best = min(range(len(times)), key=lambda i: (abs(times[i] - at), times[i]))
    if abs(times[best] - at) > _HALF_HOUR:
        raise ForecastCoverageError(f"No wind forecast within 30 minutes of {at.isoformat()}.")
    return best


def weather_at(forecast: HourlyForecast, at: datetime) -> Weather:
    """Weather for one moment, following the per-variable rules above."""
    wind = forecast.wind_mph[wind_index(forecast.times, at)]
    p = precipitation_index(forecast.times, at)
    rain, snow = forecast.rain_in[p], forecast.snow_in[p]
    if wind is None or rain is None or snow is None:
        raise MissingWeatherError(f"Forecast values are missing for {at.isoformat()}.")
    return Weather(wind_mph=wind, rain_in_per_hour=rain, snow_in_per_hour=snow)
