"""Sample points for the corridor heatmap.

The heatmap is a picture of the weather *around* the routes, separate from the
route-risk checkpoints. Stations are placed every ``spacing`` miles along each
route; each station gives a point on the road and, optionally, one point on each
side at ``offset`` miles, at right angles to the road's direction.

Offsets use the great-circle "destination point" formula, not degrees added to
latitude/longitude, so a 10-mile offset is 10 miles everywhere.
"""

import math
from collections.abc import Sequence
from dataclasses import dataclass

from planner.domain.sampling import EARTH_RADIUS_MILES, Polyline, checkpoint_distances
from planner.domain.types import Coordinate

# Direction is measured over this distance on each side of a station, so a single
# short kink in the line does not turn the side points the wrong way.
_BEARING_SPAN_MILES = 1.0


@dataclass(frozen=True)
class CorridorSample:
    route_id: str
    distance_miles: float  # along the route, from the origin
    coordinate: Coordinate


def bearing_degrees(a: Coordinate, b: Coordinate) -> float:
    """Initial compass bearing from ``a`` to ``b`` (0 = north, 90 = east)."""
    lon1, lat1, lon2, lat2 = map(math.radians, (*a, *b))
    d_lon = lon2 - lon1
    y = math.sin(d_lon) * math.cos(lat2)
    x = math.cos(lat1) * math.sin(lat2) - math.sin(lat1) * math.cos(lat2) * math.cos(d_lon)
    return math.degrees(math.atan2(y, x)) % 360


def destination_point(start: Coordinate, bearing: float, miles: float) -> Coordinate:
    """The point ``miles`` away from ``start`` in direction ``bearing`` (degrees)."""
    lon1, lat1 = map(math.radians, start)
    angle = miles / EARTH_RADIUS_MILES
    theta = math.radians(bearing)
    lat2 = math.asin(
        math.sin(lat1) * math.cos(angle) + math.cos(lat1) * math.sin(angle) * math.cos(theta)
    )
    lon2 = lon1 + math.atan2(
        math.sin(theta) * math.sin(angle) * math.cos(lat1),
        math.cos(angle) - math.sin(lat1) * math.sin(lat2),
    )
    return ((math.degrees(lon2) + 540) % 360 - 180, math.degrees(lat2))


def corridor_samples(
    routes: Sequence[tuple[str, Polyline]], *, spacing_miles: float, offset_miles: float
) -> list[CorridorSample]:
    """Stations every ``spacing_miles`` on each route (always including both ends).

    With ``offset_miles > 0`` each station gives three samples: left, road, right.
    """
    if spacing_miles <= 0 or offset_miles < 0:
        raise ValueError("Spacing must be positive and the offset not negative.")
    samples = []
    for route_id, line in routes:
        for distance in checkpoint_distances(line.length, spacing_miles):
            center = line.point_at(distance)
            if offset_miles == 0:
                samples.append(CorridorSample(route_id, distance, center))
                continue
            behind = line.point_at(max(0.0, distance - _BEARING_SPAN_MILES))
            ahead = line.point_at(min(line.length, distance + _BEARING_SPAN_MILES))
            heading = bearing_degrees(behind, ahead)
            samples.extend(
                [
                    CorridorSample(
                        route_id, distance, destination_point(center, heading - 90, offset_miles)
                    ),
                    CorridorSample(route_id, distance, center),
                    CorridorSample(
                        route_id, distance, destination_point(center, heading + 90, offset_miles)
                    ),
                ]
            )
    return samples
