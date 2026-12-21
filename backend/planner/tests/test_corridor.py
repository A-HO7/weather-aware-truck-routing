import pytest

from planner.domain.corridor import bearing_degrees, corridor_samples, destination_point
from planner.domain.sampling import Polyline, haversine_miles

# About 106 miles due east along latitude 40.
EAST_LINE = Polyline([(-90.0, 40.0), (-88.0, 40.0)])


class TestGeometry:
    @pytest.mark.parametrize(
        ("target", "expected"),
        [((-90.0, 41.0), 0.0), ((-89.0, 40.0), 90.0), ((-90.0, 39.0), 180.0)],
    )
    def test_bearing(self, target, expected):
        assert bearing_degrees((-90.0, 40.0), target) == pytest.approx(expected, abs=0.5)

    @pytest.mark.parametrize("bearing", [0, 45, 90, 180, 270])
    def test_destination_point_is_the_requested_distance_away(self, bearing):
        start = (-90.0, 40.0)
        end = destination_point(start, bearing, 10.0)
        assert haversine_miles(start, end) == pytest.approx(10.0, rel=1e-6)

    def test_destination_point_heads_the_right_way(self):
        north = destination_point((-90.0, 40.0), 0, 10.0)
        assert north[0] == pytest.approx(-90.0)
        assert north[1] > 40.0


class TestCorridorSamples:
    def test_three_samples_per_station_left_road_right(self):
        samples = corridor_samples([("r", EAST_LINE)], spacing_miles=50, offset_miles=10)
        stations = sorted({s.distance_miles for s in samples})
        assert stations[0] == 0
        assert stations[-1] == pytest.approx(EAST_LINE.length)
        assert len(samples) == 3 * len(stations)

        left, road, right = samples[3:6]  # the station at mile 50
        assert road.coordinate[1] == pytest.approx(40.0, abs=0.01)
        # Heading east, left is north and right is south, each about 10 miles away.
        assert left.coordinate[1] > 40.1
        assert right.coordinate[1] < 39.9
        assert haversine_miles(left.coordinate, road.coordinate) == pytest.approx(10.0, rel=0.01)
        assert haversine_miles(right.coordinate, road.coordinate) == pytest.approx(10.0, rel=0.01)

    def test_road_only_when_no_offset(self):
        samples = corridor_samples([("r", EAST_LINE)], spacing_miles=50, offset_miles=0)
        assert [round(s.distance_miles) for s in samples] == [0, 50, 100, 106]
        assert {s.route_id for s in samples} == {"r"}

    def test_samples_keep_their_route(self):
        other = Polyline([(-90.0, 35.0), (-88.0, 35.0)])
        samples = corridor_samples(
            [("a", EAST_LINE), ("b", other)], spacing_miles=50, offset_miles=0
        )
        assert [s.route_id for s in samples] == ["a"] * 4 + ["b"] * 4

    def test_invalid_spacing(self):
        with pytest.raises(ValueError):
            corridor_samples([("r", EAST_LINE)], spacing_miles=0, offset_miles=10)
