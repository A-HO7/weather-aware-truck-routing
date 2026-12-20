"""Route geometry: distances along a polyline, checkpoints, and ETAs.

Distances are great-circle (haversine) miles measured along the route's own
geometry, never the straight line between origin and destination.
"""

import math
from bisect import bisect_right
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta
from functools import lru_cache
from itertools import pairwise

from planner.domain.types import Coordinate

EARTH_RADIUS_MILES = 3958.7613

# A trailing stretch shorter than this does not get its own interval checkpoint;
# the destination checkpoint covers it.
_MIN_TRAILING_MILES = 0.01


def haversine_miles(a: Coordinate, b: Coordinate) -> float:
    lon1, lat1, lon2, lat2 = map(math.radians, (*a, *b))
    h = (
        math.sin((lat2 - lat1) / 2) ** 2
        + math.cos(lat1) * math.cos(lat2) * math.sin((lon2 - lon1) / 2) ** 2
    )
    return 2 * EARTH_RADIUS_MILES * math.asin(math.sqrt(min(1.0, h)))


class Polyline:
    """A route line with cumulative distances, for lookups by distance along it."""

    def __init__(self, coordinates: Sequence[Coordinate]):
        if len(coordinates) < 2:
            raise ValueError("A route line needs at least two coordinates.")
        self.coordinates: tuple[Coordinate, ...] = tuple(coordinates)
        cumulative = [0.0]
        for a, b in pairwise(self.coordinates):
            cumulative.append(cumulative[-1] + haversine_miles(a, b))
        self.cumulative = cumulative
        if self.length <= 0:
            raise ValueError("A route line must have a positive length.")

    @property
    def length(self) -> float:
        return self.cumulative[-1]

    def point_at(self, distance: float) -> Coordinate:
        """The coordinate ``distance`` miles along the line (clamped to its ends)."""
        if distance <= 0:
            return self.coordinates[0]
        if distance >= self.length:
            return self.coordinates[-1]
        i = bisect_right(self.cumulative, distance) - 1
        start, end = self.cumulative[i], self.cumulative[i + 1]
        t = (distance - start) / (end - start) if end > start else 0.0
        (lon1, lat1), (lon2, lat2) = self.coordinates[i], self.coordinates[i + 1]
        return (lon1 + (lon2 - lon1) * t, lat1 + (lat2 - lat1) * t)

    def slice(self, start: float, end: float) -> list[Coordinate]:
        """The part of the line between two distances, including both end points."""
        if end < start:
            raise ValueError("Slice end must not be before its start.")
        inner = [
            coord
            for coord, dist in zip(self.coordinates, self.cumulative, strict=True)
            if start < dist < end
        ]
        return [self.point_at(start), *inner, self.point_at(end)]


@lru_cache(maxsize=16)
def polyline_for(coordinates: tuple[Coordinate, ...]) -> Polyline:
    """Shared ``Polyline`` per route geometry, so a route is measured once per request."""
    return Polyline(coordinates)


def checkpoint_distances(total_miles: float, interval_miles: float) -> list[float]:
    """0, interval, 2 × interval, … and always the destination."""
    if total_miles <= 0 or interval_miles <= 0:
        raise ValueError("Distance and interval must be positive.")
    distances = []
    k = 0
    while k * interval_miles < total_miles - _MIN_TRAILING_MILES:
        distances.append(k * interval_miles)
        k += 1
    distances.append(total_miles)
    return distances


def travel_seconds_at(
    distance: float,
    *,
    distance_miles: float,
    duration_seconds: float,
    timing: Sequence[tuple[float, float]] = (),
) -> float:
    """Seconds from departure until the truck reaches ``distance`` miles.

    Interpolates between the provider's timed points (``timing``), so the truck is
    slower where the provider says traffic is slow. Points that are outside the
    route or go backwards in distance or time are ignored. With no usable points
    this is the proportional estimate ``(d / D) × T``.
    """
    knots = [(0.0, 0.0)]
    for miles, seconds in timing:
        last_miles, last_seconds = knots[-1]
        if (
            last_miles < miles < distance_miles
            and last_seconds <= seconds <= duration_seconds
            and math.isfinite(miles)
            and math.isfinite(seconds)
        ):
            knots.append((miles, seconds))
    knots.append((distance_miles, duration_seconds))

    if distance <= 0:
        return 0.0
    if distance >= distance_miles:
        return duration_seconds
    i = bisect_right([miles for miles, _ in knots], distance) - 1
    (d1, t1), (d2, t2) = knots[i], knots[i + 1]
    return t1 + (t2 - t1) * (distance - d1) / (d2 - d1)


@dataclass(frozen=True)
class CheckpointPosition:
    index: int
    distance_miles: float
    coordinate: Coordinate
    eta: datetime


def generate_checkpoints(
    coordinates: Sequence[Coordinate],
    *,
    distance_miles: float,
    duration_seconds: float,
    departure_time: datetime,
    interval_miles: float,
    timing: Sequence[tuple[float, float]] = (),
) -> list[CheckpointPosition]:
    """Checkpoints every ``interval_miles`` along the route, with estimated arrival times.

    Distances use the routing provider's route distance. Each checkpoint is placed
    at the same fraction of the drawn geometry, so positions stay on the line even
    when the provider's distance and the measured geometry differ slightly.

    ETA follows the provider's travel-time profile (``timing``) when given, and
    otherwise the proportional approximation ``departure + (d / D) × T``.
    """
    if departure_time.tzinfo is None:
        raise ValueError("Departure time must be timezone-aware.")
    line = polyline_for(tuple(coordinates))
    checkpoints = []
    for index, distance in enumerate(checkpoint_distances(distance_miles, interval_miles)):
        fraction = distance / distance_miles
        checkpoints.append(
            CheckpointPosition(
                index=index,
                distance_miles=distance,
                coordinate=line.point_at(fraction * line.length),
                eta=departure_time
                + timedelta(
                    seconds=travel_seconds_at(
                        distance,
                        distance_miles=distance_miles,
                        duration_seconds=duration_seconds,
                        timing=timing,
                    )
                ),
            )
        )
    return checkpoints


_MILES_PER_DEGREE_LAT = 69.05


def simplify(coordinates: Sequence[Coordinate], tolerance_miles: float) -> list[Coordinate]:
    """Ramer–Douglas–Peucker simplification for display.

    Drops points that lie within ``tolerance_miles`` of the simplified line, keeping
    the first and last points. Used only for what is sent to the browser; risk
    calculations always use the full provider geometry.
    """
    points = list(coordinates)
    if len(points) <= 2 or tolerance_miles <= 0:
        return points

    # Local flat projection in miles; accurate enough at route scale.
    lat0 = math.radians(sum(lat for _, lat in points) / len(points))
    x_scale = _MILES_PER_DEGREE_LAT * math.cos(lat0)
    xy = [(lon * x_scale, lat * _MILES_PER_DEGREE_LAT) for lon, lat in points]

    keep = [False] * len(points)
    keep[0] = keep[-1] = True
    stack = [(0, len(points) - 1)]
    while stack:
        start, end = stack.pop()
        (x1, y1), (x2, y2) = xy[start], xy[end]
        dx, dy = x2 - x1, y2 - y1
        length = math.hypot(dx, dy)
        farthest, max_distance = -1, tolerance_miles
        for i in range(start + 1, end):
            px, py = xy[i]
            if length == 0:
                distance = math.hypot(px - x1, py - y1)
            else:
                distance = abs(dy * px - dx * py + x2 * y1 - y2 * x1) / length
            if distance > max_distance:
                farthest, max_distance = i, distance
        if farthest != -1:
            keep[farthest] = True
            stack.append((start, farthest))
            stack.append((farthest, end))
    return [p for p, k in zip(points, keep, strict=True) if k]
