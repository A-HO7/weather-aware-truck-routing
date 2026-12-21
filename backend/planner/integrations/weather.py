"""Open-Meteo forecast adapter.

Turns Open-Meteo's hourly response into the provider-independent
``HourlyForecast``. Points are snapped to a grid so nearby points (overlapping
routes, repeated requests) share one forecast, then fetched in multi-location
batches with bounded retries and cached.

Grids: route checkpoints use 0.01° (~1 km), finer than the ~3 km HRRR model
Open-Meteo uses for the US, so snapping does not move a checkpoint into a
different model cell in any way that matters. The corridor heatmap, which only
has to look right, uses a coarser grid to save API calls.

Every location fetched costs one Open-Meteo call, so fetches go through a shared
``CallBudget`` and one request may not ask for more than ``max_points`` cells.

Weather data by Open-Meteo (https://open-meteo.com), licensed CC BY 4.0.
"""

import logging
import time
from collections.abc import Callable, Sequence
from datetime import UTC, datetime

import httpx
from django.core.cache import BaseCache

from planner.domain.forecast import HourlyForecast
from planner.domain.types import Coordinate
from planner.integrations.http import error_reason, get_with_retries, new_client
from planner.integrations.quota import BudgetExceededError, CallBudget

logger = logging.getLogger(__name__)

CHECKPOINT_GRID_DEGREES = 0.01
HEATMAP_GRID_DEGREES = 0.1
DEFAULT_MAX_POINTS = 450
CACHE_TTL_SECONDS = 15 * 60
PROVIDER_BUSY_RETRY_SECONDS = 60  # Open-Meteo's limits are per minute
_HOURLY_VARIABLES = "wind_speed_10m,rain,showers,snowfall"


class WeatherServiceError(Exception):
    """Open-Meteo could not provide the forecast (after retries where sensible)."""


class WeatherBusyError(WeatherServiceError):
    """Our shared Open-Meteo call budget is used up for now."""

    def __init__(self, message: str, retry_after_seconds: int):
        super().__init__(message)
        self.retry_after_seconds = retry_after_seconds


class TooManyWeatherPointsError(WeatherServiceError):
    """One request asked for weather at more places than allowed."""


def snap_to_grid(coordinate: Coordinate, grid: float = CHECKPOINT_GRID_DEGREES) -> Coordinate:
    lon, lat = coordinate
    return (round(round(lon / grid) * grid, 4), round(round(lat / grid) * grid, 4))


def _hour_param(moment: datetime) -> str:
    return moment.astimezone(UTC).strftime("%Y-%m-%dT%H:%M")


def _sum_rain(rain: float | None, showers: float | None) -> float | None:
    # Rain is required; showers are added when the model reports them.
    if rain is None:
        return None
    return rain + (showers or 0.0)


def parse_location(payload: dict) -> HourlyForecast:
    hourly = payload["hourly"]
    rain, showers = hourly["rain"], hourly.get("showers") or [None] * len(hourly["rain"])
    return HourlyForecast(
        times=tuple(datetime.fromtimestamp(t, tz=UTC) for t in hourly["time"]),
        wind_mph=tuple(hourly["wind_speed_10m"]),
        rain_in=tuple(_sum_rain(r, s) for r, s in zip(rain, showers, strict=True)),
        snow_in=tuple(hourly["snowfall"]),
    )


class OpenMeteoClient:
    def __init__(
        self,
        base_url: str,
        *,
        http_client: httpx.Client | None = None,
        cache: BaseCache | None = None,
        budget: CallBudget | None = None,
        max_points: int = DEFAULT_MAX_POINTS,
        chunk_size: int = 100,
        max_attempts: int = 3,
        backoff_seconds: float = 0.5,
        sleep: Callable[[float], None] = time.sleep,
    ):
        self.base_url = base_url
        self.http = http_client or new_client()
        self.cache = cache
        self.budget = budget
        self.max_points = max_points
        self.chunk_size = chunk_size
        self.max_attempts = max_attempts
        self.backoff_seconds = backoff_seconds
        self.sleep = sleep

    def get_hourly_forecasts(
        self,
        points: Sequence[Coordinate],
        start: datetime,
        end: datetime,
        *,
        grid: float = CHECKPOINT_GRID_DEGREES,
    ) -> list[HourlyForecast]:
        """One forecast per input point, covering ``start``..``end`` (UTC hours, inclusive)."""
        if start.tzinfo is None or end.tzinfo is None:
            raise ValueError("Forecast window must be timezone-aware.")
        snapped = [snap_to_grid(p, grid) for p in points]
        unique = list(dict.fromkeys(snapped))
        if len(unique) > self.max_points:
            raise TooManyWeatherPointsError(
                f"Weather is needed at {len(unique)} places; the limit is {self.max_points}."
            )
        window = (_hour_param(start), _hour_param(end))

        found: dict[Coordinate, HourlyForecast] = {}
        missing = []
        for cell in unique:
            cached = self.cache.get(self._cache_key(cell, window)) if self.cache else None
            if cached is not None:
                found[cell] = cached
            else:
                missing.append(cell)

        for i in range(0, len(missing), self.chunk_size):
            chunk = missing[i : i + self.chunk_size]
            self._spend(len(chunk))
            for cell, forecast in zip(chunk, self._fetch(chunk, window), strict=True):
                found[cell] = forecast
                if self.cache:
                    self.cache.set(self._cache_key(cell, window), forecast, CACHE_TTL_SECONDS)

        logger.info(
            "Open-Meteo: %d points, %d grid cells, %d fetched",
            len(points),
            len(unique),
            len(missing),
        )
        return [found[cell] for cell in snapped]

    def _spend(self, calls: int) -> None:
        if self.budget is None:
            return
        try:
            self.budget.spend(calls)
        except BudgetExceededError as exc:
            logger.warning("Open-Meteo budget reached: %s", exc)
            raise WeatherBusyError(str(exc), exc.retry_after_seconds) from exc

    @staticmethod
    def _cache_key(cell: Coordinate, window: tuple[str, str]) -> str:
        return f"open-meteo:v1:{cell[0]:.4f},{cell[1]:.4f}:{window[0]}:{window[1]}"

    def _fetch(self, cells: Sequence[Coordinate], window: tuple[str, str]) -> list[HourlyForecast]:
        params = {
            "latitude": ",".join(f"{lat:.4f}" for _, lat in cells),
            "longitude": ",".join(f"{lon:.4f}" for lon, _ in cells),
            "hourly": _HOURLY_VARIABLES,
            "wind_speed_unit": "mph",
            "precipitation_unit": "inch",
            "timezone": "GMT",
            "timeformat": "unixtime",
            "start_hour": window[0],
            "end_hour": window[1],
        }
        payload = self._get_with_retries(params)
        locations = payload if isinstance(payload, list) else [payload]
        if len(locations) != len(cells):
            raise WeatherServiceError(
                f"Open-Meteo returned {len(locations)} locations for {len(cells)} requested."
            )
        try:
            return [parse_location(location) for location in locations]
        except (KeyError, TypeError, ValueError) as exc:
            raise WeatherServiceError("Open-Meteo returned an unexpected response.") from exc

    def _get_with_retries(self, params: dict) -> dict | list:
        try:
            response = get_with_retries(
                self.http,
                self.base_url,
                params,
                provider="Open-Meteo",
                error=WeatherServiceError,
                max_attempts=self.max_attempts,
                backoff_seconds=self.backoff_seconds,
                sleep=self.sleep,
            )
        except WeatherServiceError as exc:
            # Open-Meteo's own limit (it counts per minute, and the host's outgoing IP
            # may be shared): tell the user when to try again instead of "unavailable".
            if getattr(exc, "last_status", None) == 429:
                logger.warning("Open-Meteo is rate limiting this server")
                raise WeatherBusyError(
                    "Open-Meteo is rate limiting requests.", PROVIDER_BUSY_RETRY_SECONDS
                ) from exc
            raise
        if response.status_code != 200:
            raise WeatherServiceError(f"Open-Meteo rejected the request: {error_reason(response)}")
        try:
            return response.json()
        except ValueError as exc:
            raise WeatherServiceError("Open-Meteo returned invalid JSON.") from exc
