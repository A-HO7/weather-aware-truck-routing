from planner.domain.route_options import add_distinct_routes, is_near_duplicate, overlap_fraction
from planner.tests.fakes import make_route

STRAIGHT = [(-90.0, 40.0), (-89.0, 40.0), (-88.0, 40.0)]
NUDGED = [(-90.0, 40.0005), (-89.0, 40.0005), (-88.0, 40.0005)]  # ~55 m north
NORTHERN = [(-90.0, 40.0), (-89.0, 40.5), (-88.0, 40.0)]
SHARES_FIRST_HALF = [(-90.0, 40.0), (-89.0, 40.0), (-88.5, 40.4), (-88.0, 40.0)]


def test_identical_and_slightly_offset_routes_are_duplicates():
    assert is_near_duplicate(STRAIGHT, STRAIGHT)
    assert is_near_duplicate(STRAIGHT, NUDGED)


def test_genuinely_different_routes_are_kept():
    assert not is_near_duplicate(STRAIGHT, NORTHERN)


def test_partly_shared_route_is_not_a_duplicate():
    assert 0.4 < overlap_fraction(SHARES_FIRST_HALF, STRAIGHT) < 0.9
    assert not is_near_duplicate(STRAIGHT, SHARES_FIRST_HALF)


def test_add_distinct_routes_keeps_order_and_skips_duplicates():
    a = make_route(STRAIGHT, miles=106, hours=2)
    b = make_route(NUDGED, miles=106, hours=2)
    c = make_route(NORTHERN, miles=120, hours=2.3)
    assert add_distinct_routes([a], [b, c]) == [a, c]
