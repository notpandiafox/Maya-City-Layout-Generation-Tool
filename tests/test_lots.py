import math
import random
from dataclasses import replace

import pytest
from reference.simple_clip import simple_lot_ids

from citylayout import Params
from citylayout.geometry import point_in_polygon, segments_intersect
from citylayout.lots import place_lots

P = Params()  # block 20, street 6, 2 lots per side: pitch 26, lots 10 wide


def _square(lo, hi):
    return ((lo, lo), (hi, lo), (hi, hi), (lo, hi))


def _rotate(poly, degrees):
    c, s = math.cos(math.radians(degrees)), math.sin(math.radians(degrees))
    return tuple((x * c - z * s, x * s + z * c) for x, z in poly)


def _ids(lots):
    return [lot_id for lot_id, _ in lots]


def _fully_inside(corners, outline):
    sides = list(zip(corners, corners[1:] + corners[:1], strict=True))
    edges = list(zip(outline, outline[1:] + outline[:1], strict=True))
    return all(point_in_polygon(p, outline) for p in corners) and not any(
        segments_intersect(*side, *edge) for side in sides for edge in edges
    )


def test_square_from_origin_by_hand():
    # Blocks run 3..23, 29..49, ..., 185..205: blocks 0-6 hold 2 lots a row, block 7 only one.
    blocks, lots = place_lots(_square(0.0, 200.0), 0.0, P)
    assert len(lots) == 15 * 15
    assert len(blocks) == 8 * 8
    corners = dict(lots)
    assert corners["lot_0_0_0_0"] == ((3.0, 3.0), (13.0, 3.0), (13.0, 13.0), (3.0, 13.0))
    assert corners["lot_7_7_0_0"] == (
        (185.0, 185.0),
        (195.0, 185.0),
        (195.0, 195.0),
        (185.0, 195.0),
    )
    assert "lot_7_7_1_0" not in corners


def test_square_around_origin_has_negative_ids_and_partial_blocks():
    # Columns: block -4 is -101..-81 (its second lot fits), -3..2 are whole (12 lots),
    # block 3 is 81..101 (its first lot fits): 14 lots and 8 blocks a row.
    blocks, lots = place_lots(_square(-100.0, 100.0), 0.0, P)
    assert len(lots) == 14 * 14
    assert len(blocks) == 8 * 8
    ids = set(_ids(lots))
    assert {"lot_-4_-4_1_1", "lot_3_3_0_0", "lot_3_-4_0_1"} <= ids
    assert not {"lot_3_0_1_0", "lot_-4_0_0_0"} & ids


def test_lots_sit_in_their_blocks_and_streets_are_street_width():
    params = replace(P, block_size=30.0, street_width=4.0, lots_per_side=3)
    blocks, lots = place_lots(_square(0.0, 300.0), 0.0, params)
    for lot_id, corners in lots:
        i, j, a, b = (int(n) for n in lot_id.split("_")[1:])
        x0, z0 = corners[0]
        assert x0 == pytest.approx(i * 34 + 2 + a * 10)
        assert z0 == pytest.approx(j * 34 + 2 + b * 10)
        assert corners[2] == pytest.approx((x0 + 10, z0 + 10))
    assert blocks[0] == ((2.0, 2.0), (32.0, 2.0), (32.0, 32.0), (2.0, 32.0))
    gaps = {round(b2[0][0] - b1[1][0], 9) for b1, b2 in zip(blocks, blocks[1:], strict=False)}
    assert 4.0 in gaps


@pytest.mark.parametrize(
    ("outline", "angle"),
    [
        (_square(0.0, 200.0), 0.0),
        (
            (
                (0.0, 0.0),
                (200.0, 0.0),
                (200.0, 100.0),
                (100.0, 100.0),
                (100.0, 200.0),
                (0.0, 200.0),
            ),
            0.0,
        ),
        (_rotate(((0.0, 0.0), (300.0, 0.0), (300.0, 120.0), (0.0, 120.0)), 30), 30.0),
    ],
)
def test_every_lot_is_fully_inside_the_outline(outline, angle):
    _, lots = place_lots(outline, angle, P)
    assert lots
    for _, corners in lots:
        assert _fully_inside(corners, outline)


def test_l_shape_leaves_its_missing_corner_empty():
    l_shape = (
        (0.0, 0.0),
        (200.0, 0.0),
        (200.0, 100.0),
        (100.0, 100.0),
        (100.0, 200.0),
        (0.0, 200.0),
    )
    _, lots = place_lots(l_shape, 0.0, P)
    for _, corners in lots:
        assert not all(x > 100 and z > 100 for x, z in corners)


def test_turning_outline_and_grid_together_turns_the_lots():
    rect = ((-150.0, -60.0), (150.0, -60.0), (150.0, 60.0), (-150.0, 60.0))
    _, flat = place_lots(rect, 0.0, P)
    _, turned = place_lots(_rotate(rect, 30), 30.0, P)
    assert _ids(turned) == _ids(flat)
    for (_, a), (_, b) in zip(flat, turned, strict=True):
        assert [v for xz in b for v in xz] == pytest.approx(
            [v for xz in _rotate(a, 30) for v in xz]
        )


def test_lot_ids_are_unique_and_stable_when_the_outline_grows():
    _, small = place_lots(_square(-100.0, 100.0), 0.0, P)
    _, big = place_lots(_square(-160.0, 170.0), 0.0, P)
    assert len(set(_ids(big))) == len(big)
    assert dict(small).items() <= dict(big).items()


def test_tiny_outline_gives_no_lots_and_no_error():
    assert place_lots(_square(4.0, 12.0), 0.0, P) == ((), ())


def test_an_outline_exactly_on_a_lot_counts_as_outside():
    assert place_lots(_square(3.0, 13.0), 0.0, P) == ((), ())
    _, lots = place_lots(_square(2.999, 13.001), 0.0, P)
    assert _ids(lots) == ["lot_0_0_0_0"]


def _random_outline(rng):
    n = rng.randint(4, 24)
    cx, cz = rng.uniform(-200, 200), rng.uniform(-200, 200)
    points = [(cx + rng.uniform(-150, 150), cz + rng.uniform(-150, 150)) for _ in range(n)]
    points.sort(key=lambda p: math.atan2(p[1] - cz, p[0] - cx))  # a star shape: no self-crossing
    return tuple(points)


def test_band_sweep_keeps_exactly_the_lots_the_simple_rule_keeps():
    rng = random.Random(2024)
    total = 0
    for _ in range(300):
        outline = _random_outline(rng)
        angle = rng.uniform(0, 90)
        params = replace(P, lots_per_side=rng.randint(1, 3))
        _, lots = place_lots(outline, angle, params)
        assert set(_ids(lots)) == simple_lot_ids(outline, angle, params), (outline, angle)
        total += len(lots)
    assert total > 3000
