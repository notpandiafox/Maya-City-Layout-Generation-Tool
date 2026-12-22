import math
import random

import pytest
from helpers import assert_faces_point_up, rotate
from reference.naive_crossing import naive_self_crossing

from citylayout import LayoutError, generate
from citylayout.geometry import (
    area_centroid,
    convex_hull,
    enclosing_rectangles,
    grid_angle,
    ground_faces,
    has_self_crossing,
    parse_outline,
    point_in_polygon,
    segments_intersect,
    signed_area,
)

SQUARE = ((0.0, 0.0), (1.0, 0.0), (1.0, 1.0), (0.0, 1.0))
L_SHAPE = ((0.0, 0.0), (2.0, 0.0), (2.0, 1.0), (1.0, 1.0), (1.0, 2.0), (0.0, 2.0))
BOW_TIE = ((0.0, 0.0), (1.0, 1.0), (1.0, 0.0), (0.0, 1.0))


def test_signed_area_is_positive_counter_clockwise_and_negative_clockwise():
    assert signed_area(SQUARE) == 1.0
    assert signed_area(SQUARE[::-1]) == -1.0
    assert signed_area(((0.0, 0.0), (4.0, 0.0), (0.0, 3.0))) == 6.0
    assert signed_area(L_SHAPE) == 3.0


def test_area_centroid():
    assert area_centroid(SQUARE) == pytest.approx((0.5, 0.5))
    assert area_centroid(SQUARE[::-1]) == pytest.approx((0.5, 0.5))
    assert area_centroid(L_SHAPE) == pytest.approx((2.5 / 3, 2.5 / 3))


@pytest.mark.parametrize(
    ("point", "inside"),
    [
        ((0.5, 0.5), True),
        ((0.5, 1.5), True),
        ((1.5, 0.5), True),
        ((1.5, 1.5), False),
        ((-0.5, 0.5), False),
        ((3.0, 3.0), False),
    ],
)
def test_point_in_polygon_l_shape(point, inside):
    assert point_in_polygon(point, L_SHAPE) is inside


@pytest.mark.parametrize(
    ("segments", "expected"),
    [
        (((0, 0), (2, 2), (0, 2), (2, 0)), True),
        (((0, 0), (1, 0), (0, 1), (1, 1)), False),
        (((0, 0), (1, 1), (1, 1), (2, 0)), True),
        (((0, 0), (2, 0), (1, 0), (1, 5)), True),
        (((0, 0), (2, 0), (1, 0), (3, 0)), True),
        (((0, 0), (1, 0), (2, 0), (3, 0)), False),
        (((0, 0), (1, 1), (2, 2), (3, 0)), False),
    ],
)
def test_segments_intersect_counts_touching_and_overlap(segments, expected):
    assert segments_intersect(*segments) is expected


def test_self_crossing_hand_cases():
    assert has_self_crossing(BOW_TIE)
    assert not has_self_crossing(SQUARE)
    assert not has_self_crossing(L_SHAPE)
    assert not has_self_crossing(((0.0, 0.0), (1.0, 0.0), (0.0, 1.0)))
    assert has_self_crossing(((0.0, 0.0), (2.0, 0.0), (2.0, 2.0), (1.0, 0.0), (0.0, 2.0)))
    assert has_self_crossing(((0.0, 0.0), (2.0, 0.0), (1.0, 0.0), (1.0, 1.0)))


def _random_polygon(rng):
    n = rng.randint(4, 24)
    points = [(rng.uniform(0, 100), rng.uniform(0, 100)) for _ in range(n)]
    if rng.random() < 0.5:
        cx = sum(p[0] for p in points) / n
        cz = sum(p[1] for p in points) / n
        points.sort(key=lambda p: math.atan2(p[1] - cz, p[0] - cx))
    return tuple(points)


def test_sweep_matches_the_naive_check_on_random_polygons():
    rng = random.Random(1234)
    results = []
    for _ in range(500):
        poly = _random_polygon(rng)
        expected = naive_self_crossing(poly)
        assert has_self_crossing(poly) == expected, poly
        results.append(expected)
    assert any(results) and not all(results)


def test_parse_outline_accepts_a_simple_polygon_and_drops_repeated_points():
    closed = (*SQUARE, SQUARE[0])
    assert parse_outline(closed) == SQUARE
    assert parse_outline([[0, 0], [1, 0], [1, 0], [1, 1], [0, 1]]) == SQUARE


@pytest.mark.parametrize(
    ("outline", "message"),
    [
        (((0.0, 0.0), (1.0, 0.0)), "at least 3"),
        (((0.0, 0.0), (1.0, 0.0), (1.0, 0.0), (0.0, 0.0)), "at least 3"),
        (((0.0, 0.0), (1.0, 0.0), (2.0, 0.0)), "no area"),
        (BOW_TIE, "crosses itself"),
        (((0.0, 0.0), (1.0, 0.0), (float("nan"), 1.0)), "finite"),
        (((0.0, 0.0), (1.0, 0.0), (float("inf"), 1.0)), "finite"),
    ],
)
def test_parse_outline_rejects_bad_outlines(outline, message):
    with pytest.raises(LayoutError, match=message):
        parse_outline(outline)


def _angle_gap(a, b):
    """Distance between two grid angles, where 0 and 90 are the same grid."""
    d = (a - b) % 90
    return min(d, 90 - d)


RECT = ((0.0, 0.0), (40.0, 0.0), (40.0, 10.0), (0.0, 10.0))


def _octagon(radius=10.0):
    return tuple(
        (
            radius * math.cos(math.radians(22.5 + 45 * k)),
            radius * math.sin(math.radians(22.5 + 45 * k)),
        )
        for k in range(8)
    )


def test_convex_hull_is_counter_clockwise_without_inside_or_collinear_points():
    points = ((1.0, 1.0), (0.0, 0.0), (2.0, 0.0), (1.0, 0.0), (2.0, 2.0), (0.0, 2.0), (0.5, 1.5))
    assert convex_hull(points) == ((0.0, 0.0), (2.0, 0.0), (2.0, 2.0), (0.0, 2.0))
    assert convex_hull(L_SHAPE) == ((0.0, 0.0), (2.0, 0.0), (2.0, 1.0), (1.0, 2.0), (0.0, 2.0))


@pytest.mark.parametrize(("turn", "expected"), [(0, 0), (30, 30), (120, 30), (90, 0), (-15, 75)])
def test_grid_angle_of_a_turned_rectangle(turn, expected):
    assert grid_angle(rotate(RECT, turn)) == pytest.approx(expected, abs=1e-9)


def test_grid_angle_is_in_zero_to_ninety():
    for turn in range(0, 360, 7):
        assert 0 <= grid_angle(rotate(RECT, turn)) < 90


def test_grid_angle_tie_picks_the_smallest_angle():
    # A regular octagon's edges give the same smallest rectangle at 0 and 45 degrees.
    assert grid_angle(_octagon()) == pytest.approx(0, abs=1e-9)
    assert grid_angle(rotate(_octagon(), 30)) == pytest.approx(30)
    assert grid_angle(rotate(_octagon(), 60)) == pytest.approx(15)
    assert grid_angle(SQUARE) == 0.0


def test_grid_angle_of_concave_outline_uses_its_hull():
    assert grid_angle(rotate(L_SHAPE, 10)) == pytest.approx(10)


def test_a_triangle_hull_ties_on_every_side_so_the_smallest_angle_wins():
    # Each side's rectangle is base x height, twice the triangle's area.
    triangle = rotate(((0.0, 0.0), (10.0, 0.0), (3.0, 8.0)), 50)
    sides = zip(triangle, triangle[1:] + triangle[:1], strict=True)
    side_angles = [math.degrees(math.atan2(b[1] - a[1], b[0] - a[0])) % 90 for a, b in sides]
    assert grid_angle(triangle) == pytest.approx(min(side_angles))
    assert sorted(side_angles)[1] - min(side_angles) > 10  # a real choice, not one angle


def test_turning_an_outline_turns_the_grid_by_the_same_angle():
    rng = random.Random(99)
    checked = 0
    for _ in range(200):
        poly = _random_polygon(rng)
        rectangles = enclosing_rectangles(poly)
        smallest = min(area for area, _ in rectangles)
        if len({round(a, 6) for area, a in rectangles if area <= smallest * (1 + 1e-6)}) > 1:
            continue  # a tie (like any triangle above): a turn can make another side win
        checked += 1
        turn = rng.uniform(-180, 180)
        expected = (grid_angle(poly) + turn) % 90
        assert _angle_gap(grid_angle(rotate(poly, turn)), expected) < 1e-6, (poly, turn)
    assert checked > 150


@pytest.mark.parametrize("turn", [-270, -180, -90, 90, 180, 270, 360, 450])
def test_quarter_turns_give_angle_zero_not_almost_ninety(turn):
    # Without snapping, float noise turns the L-shape at 450 degrees into 89.99999999999997.
    assert grid_angle(rotate(L_SHAPE, turn)) == pytest.approx(0, abs=1e-9)


def test_ground_faces_point_up():
    blocks = generate(rotate(((-200, -80), (200, -80), (200, 80), (-200, 80)), 25), ()).blocks
    points, counts, connects = ground_faces(blocks)
    assert counts == [4] * len(blocks)
    assert sorted(connects) == list(range(len(points)))
    assert_faces_point_up(points, counts, connects)
