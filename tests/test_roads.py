import math
from collections import Counter
from dataclasses import fields, replace

import pytest
from helpers import rotate

from citylayout import Layout, LayoutError, Params, generate
from citylayout.roads import RoadParams, check_roads, fit_roads, pieces

P = Params()  # block 20, street 6: pitch 26
SQUARE = ((-100.0, -100.0), (100.0, -100.0), (100.0, 100.0), (-100.0, 100.0))
L_SHAPE = ((0.0, 0.0), (200.0, 0.0), (200.0, 80.0), (80.0, 80.0), (80.0, 200.0), (0.0, 200.0))
# The blocks around each intersection shape at turn 0, as directions (x, z) from its middle.
AROUND = {
    "corner": {(1, 1)},
    "tee": {(1, 1), (-1, 1)},
    "diagonal": {(1, 1), (-1, -1)},
    "inner_corner": {(1, 1), (-1, 1), (-1, -1)},
    "cross": {(1, 1), (-1, 1), (-1, -1), (1, -1)},
}
QUADRANTS = ((1, 1), (-1, 1), (-1, -1), (1, -1))


def _key(point):
    return (round(point[0], 6) + 0.0, round(point[1], 6) + 0.0)  # + 0.0 turns -0.0 into 0.0


def _directions(points, degrees):
    return {_key(p) for p in rotate(tuple(points), degrees)}


def _city(cells, angle=0.0):
    """A layout with a block at each grid position (i, j), and nothing else."""
    blocks = []
    for i, j in cells:
        x, z = i * 26.0 + 3.0, j * 26.0 + 3.0
        square = ((x, z), (x + 20.0, z), (x + 20.0, z + 20.0), (x, z + 20.0))
        blocks.append(rotate(square, angle))
    return Layout(angle, tuple(blocks), (), ())


def _by_name(layout, params=P):
    return {piece.name: piece for piece in pieces(layout, params)}


@pytest.mark.parametrize(
    ("outline", "angle"),
    [(SQUARE, None), (L_SHAPE, None), (rotate(L_SHAPE, 33), None), (SQUARE, 20.0)],
    ids=["square", "L", "turned L", "square on a turned grid"],
)
def test_every_block_is_ringed_and_no_piece_appears_twice(outline, angle):
    layout = generate(outline, (), P, angle=angle)
    blocks, streets, crossings = [], set(), {}
    for corners in layout.blocks:
        middle = (sum(x for x, _ in corners) / 4, sum(z for _, z in corners) / 4)
        blocks.append(_key(middle))
        # The ring road's middle is half a block and half a street from the block's middle.
        square = rotate(tuple((13.0 * x, 13.0 * z) for x, z in QUADRANTS), layout.angle)
        for a, b in zip(square, square[1:] + square[:1], strict=True):
            streets.add(_key((middle[0] + (a[0] + b[0]) / 2, middle[1] + (a[1] + b[1]) / 2)))
            crossing = _key((middle[0] + a[0], middle[1] + a[1]))
            crossings.setdefault(crossing, set()).add(_key((-a[0] / 13, -a[1] / 13)))
    found = pieces(layout, P)
    assert len({piece.name for piece in found}) == len(found)
    assert Counter(_key(p.center) for p in found if p.shape == "block") == Counter(blocks)
    assert Counter(_key(p.center) for p in found if p.shape == "street") == Counter(streets)
    met = [p for p in found if p.shape in AROUND]
    assert Counter(_key(p.center) for p in met) == Counter(list(crossings))
    for p in met:
        assert _directions(AROUND[p.shape], p.turn) == crossings[_key(p.center)]


def test_one_block_by_hand():
    found = {p.name: (p.shape, p.center, p.turn) for p in pieces(_city([(3, -2)]), P)}
    assert found == {
        "block_3_m2": ("block", (91.0, -39.0), 0.0),
        "street_x_3_m2": ("street", (91.0, -52.0), 0.0),
        "street_x_3_m1": ("street", (91.0, -26.0), 0.0),
        "street_z_3_m2": ("street", (78.0, -39.0), 90.0),
        "street_z_4_m2": ("street", (104.0, -39.0), 90.0),
        "intersection_3_m2": ("corner", (78.0, -52.0), 0.0),
        "intersection_4_m2": ("corner", (104.0, -52.0), 90.0),
        "intersection_4_m1": ("corner", (104.0, -26.0), 180.0),
        "intersection_3_m1": ("corner", (78.0, -26.0), 270.0),
    }


@pytest.mark.parametrize("angle", [0.0, 33.0])
@pytest.mark.parametrize("mask", range(1, 16))
def test_each_intersection_shape_at_every_turn(mask, angle):
    around = {q for k, q in enumerate(QUADRANTS) if mask >> k & 1}
    layout = _city([((x - 1) // 2, (z - 1) // 2) for x, z in around], angle)
    middle = _by_name(layout)["intersection_0_0"]
    assert middle.center == pytest.approx((0.0, 0.0))
    assert _directions(AROUND[middle.shape], middle.turn) == _directions(around, angle)


def test_a_symmetric_intersection_is_not_turned_more_than_it_needs():
    # An artist's asset can be less symmetric than the shape it replaces, so its turn shows.
    cross = _by_name(_city([(0, 0), (-1, 0), (-1, -1), (0, -1)]))["intersection_0_0"]
    diagonals = [
        _by_name(_city(cells))["intersection_0_0"]
        for cells in ([(0, 0), (-1, -1)], [(-1, 0), (0, -1)])
    ]
    assert (cross.shape, cross.turn) == ("cross", 0.0)
    assert [(p.shape, p.turn) for p in diagonals] == [("diagonal", 0.0), ("diagonal", 90.0)]


def test_the_shapes_in_a_whole_square_city():
    shapes = Counter(p.shape for p in pieces(generate(SQUARE, (), P), P))
    assert shapes == {"block": 64, "street": 144, "corner": 4, "tee": 28, "cross": 49}


def test_names_stay_when_the_outline_grows():
    small = _by_name(generate(SQUARE, (), P))
    grown = tuple((x * 1.5, z * 1.5) for x, z in SQUARE)
    big = _by_name(generate(grown, (), P))
    assert small and len(big) > len(small)
    for name, piece in small.items():
        assert big[name].center == pytest.approx(piece.center)
    assert small["intersection_4_0"].shape == "tee"  # the edge of the small city
    assert big["intersection_4_0"].shape == "cross"


def test_turning_the_grid_turns_the_pieces():
    cells = [(0, 0), (1, 0), (0, 1), (-2, -3)]
    flat, turned = _by_name(_city(cells)), _by_name(_city(cells, 25.0))
    assert flat and flat.keys() == turned.keys()
    for name, piece in flat.items():
        assert turned[name].shape == piece.shape
        assert turned[name].center == pytest.approx(rotate((piece.center,), 25)[0])
        assert turned[name].turn == pytest.approx(piece.turn + 25)


def test_the_order_does_not_depend_on_the_blocks_order():
    cells = [(0, 0), (1, 0), (0, 1), (-2, -3)]
    found = pieces(_city(cells), P)
    assert found and found == pieces(_city(cells[::-1]), P)


def test_a_tiny_grid_far_from_the_origin_keeps_its_grid_positions():
    params = replace(P, block_size=0.02, street_width=0.006, gap=0.001)
    outline = tuple((x / 1000 + 5000, z / 1000 - 5000) for x, z in SQUARE)
    layout = generate(outline, (), params)
    lots = {"_".join(lot.id.split("_")[1:3]) for lot in layout.lots}
    blocks = {
        n.removeprefix("block_") for n, p in _by_name(layout, params).items() if p.shape == "block"
    }
    assert blocks == lots


def test_an_empty_layout_has_no_pieces():
    assert pieces(Layout(0.0, (), (), ()), P) == ()


def test_road_defaults_match_the_spec():
    assert RoadParams() == RoadParams(
        sidewalk_width=1.0, curb_height=0.15, corner_radius=1.5, gutter_width=0.3, crown_height=0.1
    )
    assert fit_roads(RoadParams(), P) == RoadParams()


@pytest.mark.parametrize("value", [-0.001, -math.inf, math.inf, math.nan])
@pytest.mark.parametrize("name", [field.name for field in fields(RoadParams)])
def test_a_bad_setting_is_refused_by_name(name, value):
    with pytest.raises(LayoutError, match=f"^{name} must be .*{value}"):
        check_roads(replace(RoadParams(), **{name: value}))


def test_zero_and_too_big_settings_are_not_refused():
    check_roads(RoadParams(0.0, 0.0, 0.0, 0.0, 0.0))
    check_roads(RoadParams(1e6, 1e6, 1e6, 1e6, 1e6))


@pytest.mark.parametrize(
    ("name", "limit", "params"),
    [
        ("sidewalk_width", 5.0, P),
        ("gutter_width", 1.5, P),
        ("crown_height", 0.15, P),
        ("corner_radius", 3.4, P),
        ("corner_radius", 5.0, replace(P, gap=2.0)),
        ("corner_radius", 0.0, replace(P, gap=0.0)),
    ],
)
def test_a_too_big_setting_is_cut_to_its_limit(name, limit, params):
    roads = replace(RoadParams(), corner_radius=0.0)
    fitted = fit_roads(replace(roads, **{name: 1e6}), params)
    assert fitted == replace(roads, **{name: pytest.approx(limit)})
    if limit:
        under = replace(roads, **{name: limit * 0.99})
        assert fit_roads(under, params) == under


def test_the_curb_height_is_never_cut():
    assert fit_roads(RoadParams(curb_height=50.0), P).curb_height == 50.0
