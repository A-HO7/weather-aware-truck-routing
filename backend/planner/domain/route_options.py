"""Removing near-duplicate routes.

Routing providers sometimes return alternatives that differ only by a few
hundred metres. Two routes count as the same when each one runs along the
other for at least ``threshold`` of its length.
"""

from collections.abc import Iterable, Sequence

from planner.domain.sampling import Polyline, polyline_for
from planner.domain.types import Coordinate, ProviderRoute

DUPLICATE_THRESHOLD = 0.9
_SAMPLE_MILES = 0.5
_DENSIFY_MILES = 0.25
# Grid cell for "close to the other route" checks: ~0.35 mi north–south.
_CELL_DEGREES = 0.005


def _cells_near(line: Polyline) -> set[tuple[int, int]]:
    cells = set()
    steps = int(line.length / _DENSIFY_MILES) + 1
    for k in range(steps + 1):
        lon, lat = line.point_at(k * line.length / steps)
        cells.add((int(lat // _CELL_DEGREES), int(lon // _CELL_DEGREES)))
    return cells


def _is_near(coord: Coordinate, cells: set[tuple[int, int]]) -> bool:
    lon, lat = coord
    row, col = int(lat // _CELL_DEGREES), int(lon // _CELL_DEGREES)
    return any((row + dr, col + dc) in cells for dr in (-1, 0, 1) for dc in (-1, 0, 1))


def overlap_fraction(a: Sequence[Coordinate], b: Sequence[Coordinate]) -> float:
    """Share of route ``a`` that runs close to route ``b``."""
    line_a, cells_b = polyline_for(tuple(a)), _cells_near(polyline_for(tuple(b)))
    steps = max(1, int(line_a.length / _SAMPLE_MILES))
    samples = [line_a.point_at(k * line_a.length / steps) for k in range(steps + 1)]
    return sum(_is_near(p, cells_b) for p in samples) / len(samples)


def is_near_duplicate(
    a: Sequence[Coordinate], b: Sequence[Coordinate], threshold: float = DUPLICATE_THRESHOLD
) -> bool:
    return overlap_fraction(a, b) >= threshold and overlap_fraction(b, a) >= threshold


def add_distinct_routes(
    kept: Sequence[ProviderRoute], candidates: Iterable[ProviderRoute]
) -> list[ProviderRoute]:
    """``kept`` plus each candidate that is not a near-duplicate of a route already kept."""
    result = list(kept)
    for candidate in candidates:
        if not any(is_near_duplicate(candidate.coordinates, r.coordinates) for r in result):
            result.append(candidate)
    return result
