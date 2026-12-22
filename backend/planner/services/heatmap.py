"""Corridor heatmap use case: route lines → corridor samples → 0–48 h risk codes.

This is separate from route risk on purpose:

* Route risk uses the weather at each checkpoint at the *truck's* arrival time.
* The heatmap shows every sample at the *same* moment, ``departure + N hours``
  for N = 0..48, so the slider can show how the weather moves over the corridor.
  It never changes the route ranking.

Both use the same forecast-matching (``weather_at``) and risk rules
(``classify_weather``, including the load rules).

Each sample is one weather grid cell (0.1°, about 7 miles north-south and 5 miles
east-west in the US), reported at the cell's centre: the forecast is fetched for
that centre and applies to exactly that cell, which is what the map draws.

Every cell costs one Open-Meteo call, so the number of cells is capped by
``sample_budget``. Stations step along the road every 3 miles when the budget
allows, which is less than the narrowest cell, so the road row has no gaps. Side
rows (one cell to each side) are kept only while the road row stays gap-free;
otherwise the budget goes to the road, and on long trips the stations spread out
and the cells have gaps between them. A gap means "not sampled", never "Low".
"""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Protocol

from planner.domain.corridor import CorridorSample, corridor_samples
from planner.domain.forecast import (
    ForecastCoverageError,
    HourlyForecast,
    MissingWeatherError,
    weather_at,
)
from planner.domain.risk import classify_weather
from planner.domain.sampling import Polyline
from planner.domain.types import Coordinate
from planner.integrations.weather import HEATMAP_GRID_DEGREES, snap_to_grid

FORECAST_HOURS = 48
UNKNOWN_CODE = 5  # display only: the forecast had no usable value for that hour

# Smaller than the narrowest 0.1° cell (about 4.5 miles east-west at the Canadian
# border), so stepping along the road reaches the cells it passes through.
MIN_SPACING_MILES = 3.0
# Side rows are kept only while the road row is still gap-free.
MAX_CORRIDOR_SPACING_MILES = 4.0
# About one cell from the road, so the side cells sit right next to the road cells.
CORRIDOR_OFFSET_MILES = 6.0
_SPACING_STEP = 1.1
_MAX_LAYOUT_ATTEMPTS = 80


class HeatmapWeatherProvider(Protocol):
    def get_hourly_forecasts(
        self, points: Sequence[Coordinate], start: datetime, end: datetime, *, grid: float
    ) -> list[HourlyForecast]: ...


@dataclass(frozen=True)
class HeatmapRoute:
    id: str
    coordinates: tuple[Coordinate, ...]


@dataclass(frozen=True)
class HeatmapRequest:
    departure_time: datetime  # timezone-aware
    load_weight_lb: float
    routes: tuple[HeatmapRoute, ...]


@dataclass(frozen=True)
class HeatmapSample:
    id: str
    route_ids: tuple[str, ...]  # every route whose corridor uses this weather cell
    coordinate: Coordinate
    distance_miles: float  # along the first route in ``route_ids``
    risk_codes: tuple[int, ...]  # FORECAST_HOURS + 1 codes: 0-4 risk level, 5 unknown


@dataclass(frozen=True)
class Heatmap:
    forecast_start_time: datetime
    sample_spacing_miles: float
    lateral_offset_miles: float
    cell_size_degrees: float  # each sample's coordinate is the centre of a cell this size
    samples: list[HeatmapSample]


@dataclass(frozen=True)
class _Layout:
    spacing_miles: float
    offset_miles: float
    cells: dict[Coordinate, list[CorridorSample]]  # grid cell -> samples in it, in route order


class HeatmapService:
    def __init__(
        self,
        weather: HeatmapWeatherProvider,
        *,
        sample_budget: int,
        grid: float = HEATMAP_GRID_DEGREES,
    ):
        if sample_budget < 10:
            raise ValueError("The heatmap sample budget must be at least 10.")
        self.weather = weather
        self.sample_budget = sample_budget
        self.grid = grid

    def build(self, request: HeatmapRequest) -> Heatmap:
        departure = request.departure_time.astimezone(UTC)
        lines = [(route.id, Polyline(route.coordinates)) for route in request.routes]
        layout = self._layout(lines)

        cells = list(layout.cells)
        forecasts = self.weather.get_hourly_forecasts(
            cells,
            _floor_hour(departure),
            _ceil_hour(departure + timedelta(hours=FORECAST_HOURS)),
            grid=self.grid,
        )

        samples = []
        for number, (cell, forecast) in enumerate(zip(cells, forecasts, strict=True)):
            members = layout.cells[cell]
            first = members[0]
            samples.append(
                HeatmapSample(
                    id=f"s{number}",
                    route_ids=tuple(dict.fromkeys(m.route_id for m in members)),
                    coordinate=cell,
                    distance_miles=first.distance_miles,
                    risk_codes=risk_codes(forecast, departure, request.load_weight_lb),
                )
            )
        return Heatmap(
            forecast_start_time=departure,
            sample_spacing_miles=layout.spacing_miles,
            lateral_offset_miles=layout.offset_miles,
            cell_size_degrees=self.grid,
            samples=samples,
        )

    def _layout(self, lines: list[tuple[str, Polyline]]) -> _Layout:
        """The densest spacing whose weather cells fit the budget.

        Overlapping routes share cells, so the search starts below the no-overlap
        estimate and widens the spacing step by step until the cells fit.
        """
        total = sum(line.length for _, line in lines)
        for offset, rows in ((CORRIDOR_OFFSET_MILES, 3), (0.0, 1)):
            spacing = max(MIN_SPACING_MILES, rows * total / self.sample_budget / 2)
            for _ in range(_MAX_LAYOUT_ATTEMPTS):
                if rows == 3 and spacing > MAX_CORRIDOR_SPACING_MILES:
                    break  # too sparse along the road: use the road row only
                cells = self._cells(lines, spacing, offset)
                if len(cells) <= self.sample_budget:
                    return _Layout(round(spacing, 2), offset, cells)
                spacing *= _SPACING_STEP
        raise ValueError("The routes are too long to sample within the heatmap budget.")

    def _cells(
        self, lines: list[tuple[str, Polyline]], spacing: float, offset: float
    ) -> dict[Coordinate, list[CorridorSample]]:
        cells: dict[Coordinate, list[CorridorSample]] = {}
        for sample in corridor_samples(lines, spacing_miles=spacing, offset_miles=offset):
            cells.setdefault(snap_to_grid(sample.coordinate, self.grid), []).append(sample)
        return cells


def risk_codes(
    forecast: HourlyForecast, departure: datetime, load_weight_lb: float
) -> tuple[int, ...]:
    """Risk level at ``departure + h`` hours for h = 0..48; Unknown where data is missing."""
    codes = []
    for hour in range(FORECAST_HOURS + 1):
        try:
            weather = weather_at(forecast, departure + timedelta(hours=hour))
            codes.append(int(classify_weather(weather, load_weight_lb).level))
        except (ForecastCoverageError, MissingWeatherError, ValueError):
            codes.append(UNKNOWN_CODE)
    return tuple(codes)


def _floor_hour(moment: datetime) -> datetime:
    return moment.replace(minute=0, second=0, microsecond=0)


def _ceil_hour(moment: datetime) -> datetime:
    floored = _floor_hour(moment)
    return floored if floored == moment else floored + timedelta(hours=1)
