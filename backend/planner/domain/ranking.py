"""Distance-weighted route statistics and route ranking.

Risk miles are measured along the route, never by counting checkpoints. Each
checkpoint represents the stretch of route nearer to it than to any other
checkpoint: the boundary between two consecutive checkpoints is their
midpoint, the first checkpoint's stretch starts at the origin and the last
one's ends at the destination. Every checkpoint, including the one at the
destination, therefore contributes mileage, and the stretches sum to the
route's total distance.

Recommendation follows the assessment's strict priority order (no weighted
score): fewest Severe miles, then fewest High miles, then lowest average risk,
then shortest travel time. Routes with any No Travel mileage are excluded from
recommendation by product policy but stay visible.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from itertools import pairwise

from planner.domain.types import (
    CheckpointRisk,
    RiskInterval,
    RiskLevel,
    RouteEvaluation,
    RouteSummary,
)

# Ranking compares miles and average risk after rounding, so floating-point
# noise in distance sums cannot decide between otherwise identical routes.
MILES_PRECISION = 2
AVERAGE_RISK_PRECISION = 4

_SCORED_LEVELS = (RiskLevel.LOW, RiskLevel.MODERATE, RiskLevel.HIGH, RiskLevel.SEVERE)


# --- Route statistics ---------------------------------------------------------


def risk_intervals(
    checkpoints: Sequence[CheckpointRisk], total_distance_miles: float
) -> list[RiskInterval]:
    """Split the route into the stretches represented by each checkpoint."""
    if not checkpoints:
        raise ValueError("A route needs at least one checkpoint.")
    if total_distance_miles <= 0:
        raise ValueError("Route distance must be positive.")
    distances = [cp.distance_miles for cp in checkpoints]
    if any(later < earlier for earlier, later in pairwise(distances)):
        raise ValueError("Checkpoints must be ordered by distance along the route.")
    if distances[0] < 0 or distances[-1] > total_distance_miles:
        raise ValueError("Checkpoints must lie within the route.")

    boundaries = [0.0]
    boundaries += [(a + b) / 2 for a, b in pairwise(distances)]
    boundaries.append(total_distance_miles)

    return [
        RiskInterval(from_mile=start, to_mile=end, level=cp.level)
        for cp, (start, end) in zip(checkpoints, pairwise(boundaries), strict=True)
    ]


def merge_intervals(intervals: Sequence[RiskInterval]) -> list[RiskInterval]:
    """Join neighbouring intervals that share a level (for map segments)."""
    merged: list[RiskInterval] = []
    for interval in intervals:
        if interval.miles <= 0:
            continue
        if merged and merged[-1].level == interval.level:
            previous = merged.pop()
            interval = RiskInterval(previous.from_mile, interval.to_mile, interval.level)
        merged.append(interval)
    return merged


def summarize_route(intervals: Sequence[RiskInterval]) -> RouteSummary:
    miles = {level: 0.0 for level in RiskLevel}
    for interval in intervals:
        miles[interval.level] += interval.miles

    scored_miles = sum(miles[level] for level in _SCORED_LEVELS)
    average_risk = (
        sum(miles[level] * level.value for level in _SCORED_LEVELS) / scored_miles
        if scored_miles > 0
        else None
    )
    return RouteSummary(
        low_miles=miles[RiskLevel.LOW],
        moderate_miles=miles[RiskLevel.MODERATE],
        high_miles=miles[RiskLevel.HIGH],
        severe_miles=miles[RiskLevel.SEVERE],
        no_travel_miles=miles[RiskLevel.NO_TRAVEL],
        average_risk=average_risk,
    )


# --- Ranking ------------------------------------------------------------------


def _average_risk_key(summary: RouteSummary) -> float:
    if summary.average_risk is None:
        return float("inf")
    return round(summary.average_risk, AVERAGE_RISK_PRECISION)


def ranking_key(route: RouteEvaluation) -> tuple[float, float, float, float]:
    """The assessment's priority order, compared lexicographically."""
    s = route.summary
    return (
        round(s.severe_miles, MILES_PRECISION),
        round(s.high_miles, MILES_PRECISION),
        _average_risk_key(s),
        route.duration_seconds,
    )


def display_key(route: RouteEvaluation) -> tuple[float, ...]:
    """Eligible routes in ranking order, then ineligible ones by fewest No Travel miles."""
    if route.is_recommendation_eligible:
        return (0, *ranking_key(route))
    return (1, round(route.summary.no_travel_miles, MILES_PRECISION), *ranking_key(route))


@dataclass(frozen=True)
class RecommendationReason:
    decided_by: str
    text: str


@dataclass(frozen=True)
class RankingResult:
    display_order: tuple[RouteEvaluation, ...]
    recommended: RouteEvaluation | None
    reason: RecommendationReason | None


def rank_routes(routes: Sequence[RouteEvaluation]) -> RankingResult:
    # sorted() is stable, so full ties keep the provider's order.
    display_order = tuple(sorted(routes, key=display_key))
    eligible = [route for route in display_order if route.is_recommendation_eligible]
    if not eligible:
        return RankingResult(display_order, recommended=None, reason=None)

    winner = eligible[0]
    runner_up = eligible[1] if len(eligible) > 1 else None
    return RankingResult(display_order, winner, explain_recommendation(winner, runner_up))


def format_duration(seconds: float) -> str:
    minutes = round(seconds / 60)
    hours, minutes = divmod(minutes, 60)
    return f"{hours}h {minutes:02d}m" if hours else f"{minutes}m"


def explain_recommendation(
    winner: RouteEvaluation, runner_up: RouteEvaluation | None
) -> RecommendationReason:
    """Name the first ranking criterion that separates the winner from the runner-up."""
    if runner_up is None:
        return RecommendationReason(
            "only_eligible_route", "The only route without No Travel conditions."
        )

    w, r = winner.summary, runner_up.summary
    win_key, run_key = ranking_key(winner), ranking_key(runner_up)

    if win_key[0] != run_key[0]:
        return RecommendationReason(
            "severe_miles",
            f"Fewest Severe miles among eligible routes "
            f"({w.severe_miles:.1f} vs {r.severe_miles:.1f} mi).",
        )
    if win_key[1] != run_key[1]:
        return RecommendationReason(
            "high_miles",
            f"Same Severe miles; fewest High miles ({w.high_miles:.1f} vs {r.high_miles:.1f} mi).",
        )
    if win_key[2] != run_key[2]:
        return RecommendationReason(
            "average_risk",
            f"Same Severe and High miles; lowest average risk "
            f"({w.average_risk:.2f} vs {_format_average(r.average_risk)}).",
        )
    if win_key[3] != run_key[3]:
        return RecommendationReason(
            "duration",
            f"Same weather risk; shortest travel time "
            f"({format_duration(winner.duration_seconds)} vs "
            f"{format_duration(runner_up.duration_seconds)}).",
        )
    return RecommendationReason(
        "tie", "Tied with another route on every criterion; listed first by the routing provider."
    )


def _format_average(value: float | None) -> str:
    return "—" if value is None else f"{value:.2f}"
