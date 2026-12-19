import pytest

from planner.domain.ranking import (
    display_key,
    format_duration,
    merge_intervals,
    rank_routes,
    ranking_key,
    risk_intervals,
    summarize_route,
)
from planner.domain.types import (
    CheckpointRisk,
    RiskInterval,
    RiskLevel,
    RouteEvaluation,
    RouteSummary,
)

L, M, H, S, NT = (
    RiskLevel.LOW,
    RiskLevel.MODERATE,
    RiskLevel.HIGH,
    RiskLevel.SEVERE,
    RiskLevel.NO_TRAVEL,
)


def route(route_id, *, severe=0.0, high=0.0, no_travel=0.0, average=0.5, hours=10.0):
    return RouteEvaluation(
        route_id=route_id,
        duration_seconds=hours * 3600,
        summary=RouteSummary(
            low_miles=100.0,
            moderate_miles=0.0,
            high_miles=high,
            severe_miles=severe,
            no_travel_miles=no_travel,
            average_risk=average,
        ),
    )


def ids(routes):
    return [r.route_id for r in routes]


# --- Risk intervals and summaries ----------------------------------------------


class TestRiskIntervals:
    def test_each_checkpoint_covers_the_stretch_nearest_to_it(self):
        checkpoints = [CheckpointRisk(d, L) for d in (0, 25, 50, 75, 100, 115)]
        intervals = risk_intervals(checkpoints, 115)
        assert [(i.from_mile, i.to_mile) for i in intervals] == [
            (0, 12.5),
            (12.5, 37.5),
            (37.5, 62.5),
            (62.5, 87.5),
            (87.5, 107.5),
            (107.5, 115),
        ]

    def test_intervals_sum_to_route_distance(self):
        checkpoints = [CheckpointRisk(d, L) for d in (0, 10, 20, 30, 33.7)]
        assert sum(i.miles for i in risk_intervals(checkpoints, 33.7)) == pytest.approx(33.7)

    def test_destination_checkpoint_contributes_mileage(self):
        checkpoints = [CheckpointRisk(0, L), CheckpointRisk(50, L), CheckpointRisk(100, NT)]
        summary = summarize_route(risk_intervals(checkpoints, 100))
        assert summary.no_travel_miles == pytest.approx(25)
        assert not summary.is_recommendation_eligible

    def test_single_checkpoint_covers_whole_route(self):
        [interval] = risk_intervals([CheckpointRisk(0, H)], 3.0)
        assert (interval.from_mile, interval.to_mile, interval.level) == (0, 3.0, H)

    @pytest.mark.parametrize(
        ("checkpoints", "distance"),
        [
            ([], 10),
            ([CheckpointRisk(0, L)], 0),
            ([CheckpointRisk(10, L), CheckpointRisk(5, L)], 20),
            ([CheckpointRisk(0, L), CheckpointRisk(30, L)], 20),
        ],
    )
    def test_invalid_input_is_rejected(self, checkpoints, distance):
        with pytest.raises(ValueError):
            risk_intervals(checkpoints, distance)


class TestSummarizeRoute:
    def test_miles_are_distance_weighted_not_checkpoint_counts(self):
        intervals = [
            RiskInterval(0, 25, L),
            RiskInterval(25, 50, H),
            RiskInterval(50, 75, S),
            RiskInterval(75, 90, M),
        ]
        summary = summarize_route(intervals)
        assert summary.severe_miles == 25
        assert summary.high_miles == 25
        assert summary.moderate_miles == 15
        assert summary.low_miles == 25
        assert summary.average_risk == pytest.approx((0 * 25 + 2 * 25 + 3 * 25 + 1 * 15) / 90)

    def test_no_travel_miles_are_excluded_from_average_risk(self):
        summary = summarize_route([RiskInterval(0, 50, M), RiskInterval(50, 100, NT)])
        assert summary.no_travel_miles == 50
        assert summary.average_risk == pytest.approx(1.0)

    def test_only_no_travel_gives_null_average_risk(self):
        summary = summarize_route([RiskInterval(0, 40, NT)])
        assert summary.average_risk is None
        assert not summary.is_recommendation_eligible


def test_merge_intervals_joins_same_level_neighbours_and_drops_empty_ones():
    merged = merge_intervals(
        [
            RiskInterval(0, 10, L),
            RiskInterval(10, 20, L),
            RiskInterval(20, 20, S),
            RiskInterval(20, 30, H),
            RiskInterval(30, 40, L),
        ]
    )
    assert [(i.from_mile, i.to_mile, i.level) for i in merged] == [
        (0, 20, L),
        (20, 30, H),
        (30, 40, L),
    ]


# --- Ranking priorities --------------------------------------------------------


class TestRankingPriorities:
    def test_fewer_severe_miles_wins_even_if_much_slower(self):
        result = rank_routes([route("fast", severe=5, hours=8), route("safe", severe=0, hours=14)])
        assert result.recommended.route_id == "safe"
        assert result.reason.decided_by == "severe_miles"

    def test_fewer_high_miles_wins_when_severe_is_equal(self):
        result = rank_routes(
            [route("a", severe=3, high=20), route("b", severe=3, high=5, hours=12)]
        )
        assert result.recommended.route_id == "b"
        assert result.reason.decided_by == "high_miles"

    def test_average_risk_decides_when_severe_and_high_are_equal(self):
        result = rank_routes(
            [route("a", high=5, average=0.9), route("b", high=5, average=0.4, hours=12)]
        )
        assert result.recommended.route_id == "b"
        assert result.reason.decided_by == "average_risk"

    def test_travel_time_decides_only_when_risk_is_equal(self):
        result = rank_routes([route("slow", hours=12), route("quick", hours=9)])
        assert result.recommended.route_id == "quick"
        assert result.reason.decided_by == "duration"
        assert "9h 00m vs 12h 00m" in result.reason.text

    def test_floating_point_noise_does_not_override_travel_time(self):
        noisy = route("noisy", severe=10.000000001, hours=8)
        clean = route("clean", severe=10.0, hours=9)
        assert rank_routes([clean, noisy]).recommended.route_id == "noisy"

    def test_full_tie_keeps_provider_order(self):
        result = rank_routes([route("first"), route("second")])
        assert result.recommended.route_id == "first"
        assert result.reason.decided_by == "tie"

    def test_single_eligible_route_reason(self):
        result = rank_routes([route("ok"), route("blocked", no_travel=5)])
        assert result.recommended.route_id == "ok"
        assert result.reason.decided_by == "only_eligible_route"


class TestEligibilityAndDisplayOrder:
    def test_route_with_no_travel_cannot_win(self):
        result = rank_routes(
            [route("blocked", no_travel=0.5, hours=5), route("ok", severe=40, hours=20)]
        )
        assert result.recommended.route_id == "ok"

    def test_no_recommendation_when_every_route_has_no_travel(self):
        result = rank_routes([route("a", no_travel=3), route("b", no_travel=1)])
        assert result.recommended is None
        assert result.reason is None
        assert ids(result.display_order) == ["b", "a"]

    def test_eligible_routes_are_displayed_before_ineligible_ones(self):
        result = rank_routes(
            [route("blocked", no_travel=1, hours=5), route("risky", severe=50), route("safe")]
        )
        assert ids(result.display_order) == ["safe", "risky", "blocked"]

    def test_ineligible_routes_order_by_no_travel_miles_first(self):
        result = rank_routes(
            [route("more_nt", no_travel=10, severe=0), route("less_nt", no_travel=2, severe=90)]
        )
        assert ids(result.display_order) == ["less_nt", "more_nt"]

    def test_null_average_risk_does_not_break_sorting(self):
        only_no_travel = route("only_nt", no_travel=100, average=None)
        other = route("other", no_travel=100, average=2.0)
        result = rank_routes([only_no_travel, other, route("ok")])
        assert ids(result.display_order) == ["ok", "other", "only_nt"]
        assert ranking_key(only_no_travel)[2] == float("inf")
        assert display_key(only_no_travel)[0] == 1

    def test_all_routes_are_kept(self):
        routes = [route("a", no_travel=1), route("b"), route("c", severe=3)]
        assert sorted(ids(rank_routes(routes).display_order)) == ["a", "b", "c"]


@pytest.mark.parametrize(
    ("seconds", "expected"),
    [(45 * 60, "45m"), (12 * 3600 + 45 * 60, "12h 45m"), (3600, "1h 00m")],
)
def test_format_duration(seconds, expected):
    assert format_duration(seconds) == expected
