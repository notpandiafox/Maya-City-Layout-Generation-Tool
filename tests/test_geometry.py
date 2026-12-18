import math
import random

import pytest
from reference.naive_crossing import naive_self_crossing

from citylayout import LayoutError
from citylayout.geometry import (
    area_centroid,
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
