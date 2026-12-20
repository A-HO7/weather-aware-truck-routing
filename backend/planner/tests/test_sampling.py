from datetime import UTC, datetime, timedelta

import pytest

from planner.domain.sampling import (
    Polyline,
    checkpoint_distances,
    generate_checkpoints,
    haversine_miles,
    simplify,
    travel_seconds_at,
)

DEPARTURE = datetime(2026, 12, 21, 14, 0, tzinfo=UTC)
# Two straight 1-degree legs along the equator: each ~69.09 miles.
LINE = [(0.0, 0.0), (1.0, 0.0), (2.0, 0.0)]
DEGREE_MILES = 69.0933


def test_haversine_one_degree_along_equator():
    assert haversine_miles((0, 0), (1, 0)) == pytest.approx(DEGREE_MILES, rel=1e-4)


class TestPolyline:
    def test_length_is_measured_along_the_line(self):
        assert Polyline(LINE).length == pytest.approx(2 * DEGREE_MILES, rel=1e-4)

    def test_point_at_interpolates_and_clamps(self):
        line = Polyline(LINE)
        assert line.point_at(DEGREE_MILES * 1.5) == pytest.approx((1.5, 0.0), abs=1e-3)
        assert line.point_at(-5) == (0.0, 0.0)
        assert line.point_at(10_000) == (2.0, 0.0)

    def test_slice_keeps_end_points_and_inner_vertices(self):
        line = Polyline(LINE)
        part = line.slice(DEGREE_MILES * 0.5, DEGREE_MILES * 1.5)
        assert part[0] == pytest.approx((0.5, 0.0), abs=1e-3)
        assert part[1] == (1.0, 0.0)
        assert part[-1] == pytest.approx((1.5, 0.0), abs=1e-3)

    @pytest.mark.parametrize("coords", [[(0, 0)], [(1, 1), (1, 1)]])
    def test_degenerate_lines_are_rejected(self, coords):
        with pytest.raises(ValueError):
            Polyline(coords)


@pytest.mark.parametrize(
    ("total", "interval", "expected"),
    [
        (115, 25, [0, 25, 50, 75, 100, 115]),
        (100, 25, [0, 25, 50, 75, 100]),
        (100.005, 25, [0, 25, 50, 75, 100.005]),
        (5, 25, [0, 5]),
        (30, 10, [0, 10, 20, 30]),
    ],
)
def test_checkpoint_distances_always_include_destination(total, interval, expected):
    assert checkpoint_distances(total, interval) == expected


class TestGenerateCheckpoints:
    def test_etas_are_proportional_to_distance(self):
        checkpoints = generate_checkpoints(
            LINE,
            distance_miles=100,
            duration_seconds=4 * 3600,
            departure_time=DEPARTURE,
            interval_miles=25,
        )
        assert [cp.distance_miles for cp in checkpoints] == [0, 25, 50, 75, 100]
        assert [cp.eta for cp in checkpoints] == [DEPARTURE + timedelta(hours=h) for h in range(5)]
        assert [cp.index for cp in checkpoints] == [0, 1, 2, 3, 4]

    def test_positions_use_the_same_fraction_of_the_drawn_line(self):
        checkpoints = generate_checkpoints(
            LINE,
            distance_miles=100,  # provider distance differs from the ~138 mi geometry
            duration_seconds=3600,
            departure_time=DEPARTURE,
            interval_miles=50,
        )
        assert checkpoints[0].coordinate == (0.0, 0.0)
        assert checkpoints[1].coordinate == pytest.approx((1.0, 0.0), abs=1e-3)
        assert checkpoints[-1].coordinate == (2.0, 0.0)

    def test_naive_departure_is_rejected(self):
        with pytest.raises(ValueError):
            generate_checkpoints(
                LINE,
                distance_miles=100,
                duration_seconds=3600,
                departure_time=datetime(2026, 12, 21, 14, 0),
                interval_miles=25,
            )


class TestSimplify:
    def test_straight_line_keeps_only_end_points(self):
        line = [(float(x) / 100, 0.0) for x in range(101)]
        assert simplify(line, 0.01) == [(0.0, 0.0), (1.0, 0.0)]

    def test_corners_are_kept(self):
        line = [(0.0, 0.0), (0.5, 0.0), (1.0, 0.0), (1.0, 0.5), (1.0, 1.0)]
        assert simplify(line, 0.01) == [(0.0, 0.0), (1.0, 0.0), (1.0, 1.0)]

    def test_detail_within_tolerance_is_dropped_but_larger_detail_kept(self):
        bump_small = [(0.0, 0.0), (0.5, 0.0001), (1.0, 0.0)]  # ~37 ft off the line
        bump_large = [(0.0, 0.0), (0.5, 0.01), (1.0, 0.0)]  # ~0.7 mi off the line
        assert len(simplify(bump_small, 0.02)) == 2
        assert len(simplify(bump_large, 0.02)) == 3

    def test_short_lines_are_unchanged(self):
        assert simplify([(0.0, 0.0), (1.0, 1.0)], 0.02) == [(0.0, 0.0), (1.0, 1.0)]


class TestTravelTime:
    # 100-mile route, 2 hours: the first 10 miles (a city) take a full hour.
    TIMING = ((10.0, 3600.0), (55.0, 5400.0))

    def at(self, miles, timing=TIMING):
        return travel_seconds_at(miles, distance_miles=100, duration_seconds=7200, timing=timing)

    def test_follows_provider_speeds(self):
        assert self.at(5) == pytest.approx(1800)  # half-way through the slow city part
        assert self.at(10) == pytest.approx(3600)
        assert self.at(32.5) == pytest.approx(4500)
        assert self.at(100) == pytest.approx(7200)

    def test_without_timing_it_is_proportional(self):
        assert self.at(25, timing=()) == pytest.approx(1800)

    def test_bad_points_are_ignored(self):
        bad = ((10.0, 3600.0), (8.0, 4000.0), (20.0, 3000.0), (150.0, 9000.0), (50.0, 99999.0))
        # Only (10, 3600) is usable; the rest go backwards or fall outside the route.
        assert self.at(55, timing=bad) == pytest.approx(3600 + 45 / 90 * 3600)

    def test_ends_are_clamped(self):
        assert self.at(-1) == 0
        assert self.at(120) == 7200

    def test_checkpoint_etas_use_the_timing(self):
        checkpoints = generate_checkpoints(
            LINE,
            distance_miles=100,
            duration_seconds=7200,
            departure_time=DEPARTURE,
            interval_miles=50,
            timing=self.TIMING,
        )
        offsets = [(cp.eta - DEPARTURE).total_seconds() for cp in checkpoints]
        assert offsets == pytest.approx([0, 3600 + 40 / 45 * 1800, 7200])
