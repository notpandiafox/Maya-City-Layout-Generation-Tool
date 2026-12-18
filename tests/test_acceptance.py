"""The spec's acceptance criteria, run against generate()."""

import math
import random
import re
from dataclasses import replace

import pytest
from helpers import fully_inside, rotate

from citylayout import LayoutError, PaintedMap, Params, generate
from citylayout.geometry import area_centroid, point_in_polygon


def _ellipse(rx, rz, n=64):
    # Half-step offset so the left and right sides are vertical edges.
    return tuple(
        (rx * math.cos(2 * math.pi * (k + 0.5) / n), rz * math.sin(2 * math.pi * (k + 0.5) / n))
        for k in range(n)
    )


CITY = rotate(_ellipse(220.0, 160.0), 10)
CENTERS = ((30.0, 20.0), (-120.0, -40.0))
SQUARE = ((-150.0, -150.0), (150.0, -150.0), (150.0, 150.0), (-150.0, 150.0))
L_SHAPE = ((0.0, 0.0), (240.0, 0.0), (240.0, 120.0), (120.0, 120.0), (120.0, 240.0), (0.0, 240.0))
TURNED_RECT = rotate(((-200.0, -80.0), (200.0, -80.0), (200.0, 80.0), (-200.0, 80.0)), 25)
ALL_BUILT = Params(min_density=1.0)


def _footprint(box):
    """The box's four ground corners, counter-clockwise."""
    c, s = math.cos(math.radians(box.angle)), math.sin(math.radians(box.angle))
    hw, hd = box.width / 2, box.depth / 2
    return tuple(
        (box.center[0] + x * c - z * s, box.center[1] + x * s + z * c)
        for x, z in ((-hw, -hd), (hw, -hd), (hw, hd), (-hw, hd))
    )


def _nearest(point, centers):
    return min(math.dist(point, c) for c in centers)


@pytest.mark.parametrize("outline", [SQUARE, L_SHAPE, TURNED_RECT, CITY])
def test_every_box_footprint_lies_inside_the_outline(outline):
    layout = generate(outline, ((60.0, 60.0),), ALL_BUILT)
    assert layout.boxes
    for box in layout.boxes:
        assert fully_inside(_footprint(box), outline)


def test_every_box_lies_inside_its_block_and_none_overlap():
    layout = generate(CITY, CENTERS, ALL_BUILT)
    lots = {lot.id: lot for lot in layout.lots}
    for box in layout.boxes:
        footprint = _footprint(box)
        assert all(point_in_polygon(p, lots[box.lot_id].corners) for p in footprint)
        assert any(all(point_in_polygon(p, block) for p in footprint) for block in layout.blocks)
    # In the grid frame every footprint is an axis-aligned rectangle; no two may share area.
    flat = [rotate(_footprint(box), -layout.angle) for box in layout.boxes]
    ranges = [
        (min(x for x, _ in f), max(x for x, _ in f), min(z for _, z in f), max(z for _, z in f))
        for f in flat
    ]
    ranges.sort()
    for k, (_, x1, z0, z1) in enumerate(ranges):
        for u0, _, v0, v1 in ranges[k + 1 :]:
            if u0 >= x1 - 1e-9:
                break
            assert v0 >= z1 - 1e-9 or v1 <= z0 + 1e-9


def test_every_height_is_within_range():
    rng = random.Random(5)
    for _ in range(20):
        params = Params(
            min_height=rng.uniform(1, 10),
            max_height=rng.uniform(10, 100),
            height_jitter=rng.uniform(0, 1),
            min_density=rng.uniform(0, 1),
            seed=rng.randint(0, 10**6),
        )
        for box in generate(CITY, CENTERS, params).boxes:
            assert params.min_height <= box.height <= params.max_height


def test_height_never_rises_with_distance_without_jitter():
    layout = generate(CITY, CENTERS, replace(ALL_BUILT, height_jitter=0.0))
    by_distance = sorted(layout.boxes, key=lambda b: _nearest(b.center, CENTERS))
    heights = [b.height for b in by_distance]
    assert all(a >= b - 1e-9 for a, b in zip(heights, heights[1:], strict=False))
    assert heights[0] > heights[-1]


def test_no_box_beyond_the_radius_at_zero_density():
    params = Params(min_density=0.0)
    layout = generate(CITY, CENTERS, params)
    assert layout.boxes
    for box in layout.boxes:
        assert _nearest(box.center, CENTERS) < params.falloff_radius
    assert any(_nearest(lot.corners[0], CENTERS) > 100 for lot in layout.lots)


def test_painted_plus_one_gives_max_height_and_minus_one_at_a_center_gives_min():
    params = replace(ALL_BUILT, height_jitter=0.0)
    up = PaintedMap((-300.0, -300.0), 600.0, ((1.0, 1.0), (1.0, 1.0)))
    down = PaintedMap((-300.0, -300.0), 600.0, ((-1.0, -1.0), (-1.0, -1.0)))
    for box in generate(CITY, CENTERS, params, up).boxes:
        assert box.height == params.max_height
    lot_center = generate(CITY, CENTERS, params).boxes[0].center
    at_center = generate(CITY, (lot_center,), params, down)
    box = next(b for b in at_center.boxes if b.center == lot_center)
    assert box.height == params.min_height


def test_moving_a_center_leaves_far_boxes_unchanged():
    params = Params()
    old, new = CENTERS[0], (80.0, 60.0)
    before = generate(CITY, CENTERS, params)
    after = generate(CITY, (new, CENTERS[1]), params)
    boxes_before = {b.lot_id: b for b in before.boxes}
    boxes_after = {b.lot_id: b for b in after.boxes}
    far = [
        lot.id
        for lot in before.lots
        if min(math.dist(lot.corners[0], old), math.dist(lot.corners[0], new))
        > params.falloff_radius + 20
    ]
    assert len(far) > 100
    for lot_id in far:
        assert boxes_before.get(lot_id) == boxes_after.get(lot_id)
    assert boxes_before != boxes_after


def test_growing_the_outline_leaves_existing_boxes_unchanged():
    # A box depends only on its lot id, the seed and its influence, so lots added elsewhere
    # (which come earlier in the lot order too) must not reshuffle the boxes already there.
    small = generate(CITY, CENTERS)
    big = generate(rotate(_ellipse(300.0, 240.0), 10), CENTERS)
    big_boxes = {b.lot_id: b for b in big.boxes}
    big_lots = {lot.id for lot in big.lots}
    assert len(big.lots) > len(small.lots) + 200
    assert {lot.id for lot in small.lots} <= big_lots
    # The two outlines give grid angles a few 1e-14 degrees apart, so compare with a tolerance.
    for box in small.boxes:
        assert big_boxes[box.lot_id].height == pytest.approx(box.height)
        assert big_boxes[box.lot_id].center == pytest.approx(box.center)
    small_built = {b.lot_id for b in small.boxes}
    assert {i for i in big_boxes if i in {lot.id for lot in small.lots}} == small_built


def test_rotating_the_input_rotates_the_layout():
    params = Params()
    base = generate(CITY, CENTERS, params)
    turn = 40.0  # base.angle is about 10, so the grid turns to about 50: no wrap past 90
    turned = generate(rotate(CITY, turn), rotate(CENTERS, turn), params)
    assert turned.angle == pytest.approx(base.angle + turn)
    assert [b.lot_id for b in turned.boxes] == [b.lot_id for b in base.boxes]
    for a, b in zip(base.boxes, turned.boxes, strict=True):
        assert b.center == pytest.approx(rotate((a.center,), turn)[0])
        assert b.height == pytest.approx(a.height)


def test_rotating_past_ninety_rotates_the_shape_of_the_layout():
    # Past 90 degrees the lots get new ids, so their random numbers change. With no randomness
    # in play (every lot built, no jitter), the boxes must still turn with the outline.
    params = replace(ALL_BUILT, height_jitter=0.0)
    base = generate(CITY, CENTERS, params)
    turned = generate(rotate(CITY, 100.0), rotate(CENTERS, 100.0), params)

    def shape(layout, turn):
        return sorted(
            (round(x, 6), round(z, 6), round(b.height, 6))
            for b in layout.boxes
            for x, z in rotate((b.center,), turn)
        )

    assert shape(turned, 0) == shape(base, 100.0)


def test_lot_ids_are_unique_and_the_same_between_runs():
    first = generate(CITY, CENTERS)
    ids = [lot.id for lot in first.lots]
    assert len(set(ids)) == len(ids)
    assert ids == [lot.id for lot in generate(CITY, CENTERS).lots]


def test_same_inputs_give_equal_layouts_and_another_seed_differs():
    assert generate(CITY, CENTERS) == generate(CITY, CENTERS)
    assert generate(CITY, CENTERS, Params(seed=1)).boxes != generate(CITY, CENTERS).boxes


def test_no_centers_is_one_center_at_the_area_centroid():
    assert generate(L_SHAPE, ()) == generate(L_SHAPE, (area_centroid(L_SHAPE),))


def test_lots_carry_their_influence_and_boxes_use_the_grid_angle():
    params = Params()
    layout = generate(CITY, CENTERS, params)
    assert all(0.0 <= lot.influence <= 1.0 for lot in layout.lots)
    size = params.block_size / params.lots_per_side - 2 * params.gap
    for box in layout.boxes:
        assert box.angle == layout.angle
        assert (box.width, box.depth) == (size, size)


def test_tiny_outline_gives_an_empty_layout():
    layout = generate(((0.0, 0.0), (5.0, 0.0), (5.0, 5.0)), ())
    assert (layout.lots, layout.boxes, layout.blocks) == ((), (), ())


@pytest.mark.parametrize(
    ("args", "message"),
    [
        ((((0, 0), (1, 0)), ()), "at least 3"),
        ((((0, 0), (1, 1), (1, 0), (0, 1)), ()), "crosses itself"),
        ((CITY, (), Params(block_size=-1.0)), "block_size"),
        ((CITY, (), Params(seed=1.5)), "seed"),
        ((CITY, (), Params(), PaintedMap((0.0, 0.0), 1.0, ((2.0,),))), "map value 2.0"),
        ((CITY, ((math.nan, 0.0),)), "center"),
        ((((0, 0, 0), (100, 0, 0), (100, 0, 100)), ()), "outline point"),
        ((CITY, ((10.0, 0.0, 5.0),)), "center"),
        ((CITY, (), Params(), PaintedMap((math.nan, 0.0), 1.0, ((0.5,),))), "map origin"),
        ((((0.0, 0.0), (1e308, 0.0), (0.0, 1e308)), ()), "too large"),
        ((((0.0, 0.0), (1e150, 0.0), (1e150, 1e150), (0.0, 1e150)), ()), "limit of 100000"),
        ((SQUARE, (), Params(block_size=0.1, street_width=0.1, gap=0.0)), "raise block_size"),
        ((SQUARE, (), Params(lots_per_side=300, gap=0.0)), "limit of 100000"),
        ((SQUARE, (), Params(), None, math.nan), "angle nan is not finite"),
        ((SQUARE, (), Params(), None, "east"), "angle 'east' must be a number"),
    ],
)
def test_bad_input_raises_layout_error(args, message):
    with pytest.raises(LayoutError, match=message):
        generate(*args)


def test_lot_ids_are_valid_usd_and_maya_names():
    # USD prim names and Maya node names allow only letters, digits and "_"; "-" is renamed.
    ids = [lot.id for lot in generate(CITY, CENTERS).lots]
    assert all(re.fullmatch(r"lot_(m?\d+_){2}\d+_\d+", lot_id) for lot_id in ids)
    assert any("m" in lot_id for lot_id in ids)  # the city crosses the origin


def _sampled_ellipse(end_extra=None, n=64):
    """A closed curve sampled the way Maya might, optionally with an end point past the start."""
    angles = [2 * math.pi * k / n for k in range(n)]
    if end_extra is not None:
        angles.append(2 * math.pi + end_extra)
    return tuple((220.0 * math.cos(t), 160.0 * math.sin(t)) for t in angles)


def test_an_end_point_a_hair_past_the_start_counts_as_the_start():
    assert generate(_sampled_ellipse(1e-12), CENTERS) == generate(_sampled_ellipse(), CENTERS)


def test_points_a_hair_apart_count_as_one_point():
    doubled = [(x, z) for x, z in SQUARE for _ in range(2)]
    nudged = tuple((x + 1e-12 * (k % 2), z) for k, (x, z) in enumerate(doubled))
    assert generate(nudged, CENTERS) == generate(SQUARE, CENTERS)


def test_an_end_point_really_past_the_start_still_crosses_itself():
    with pytest.raises(LayoutError, match="crosses itself"):
        generate(_sampled_ellipse(1e-3), CENTERS)


@pytest.mark.parametrize("outline", [CITY, TURNED_RECT, L_SHAPE])
def test_passing_the_chosen_angle_gives_the_same_layout(outline):
    layout = generate(outline, CENTERS)
    assert generate(outline, CENTERS, angle=layout.angle) == layout


def test_a_fixed_angle_keeps_lots_still_when_the_outline_changes():
    before = generate(CITY, CENTERS)
    edited = ((CITY[0][0] * 1.3, CITY[0][1] * 1.3), *CITY[1:])  # one point pulled outward
    assert generate(edited, CENTERS).angle != pytest.approx(before.angle)  # it would turn the grid
    after = generate(edited, CENTERS, angle=before.angle)
    old, new = {lot.id: lot for lot in before.lots}, {lot.id: lot for lot in after.lots}
    assert len(old.keys() & new.keys()) > 0.9 * len(old)
    assert all(new[i].corners == old[i].corners for i in old.keys() & new.keys())


def test_a_given_angle_is_wrapped_like_the_chosen_one():
    assert generate(SQUARE, (), angle=95) == generate(SQUARE, (), angle=5)
    assert generate(SQUARE, (), angle=-85).angle == pytest.approx(5)
    assert generate(SQUARE, (), angle=90).angle == 0.0
