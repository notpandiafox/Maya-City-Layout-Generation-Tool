"""One building across lots: the rectangle of lots it covers (Maya tool task M8)."""

import dataclasses
import math

import pytest

from citylayout import Params, generate
from citymaya.rules import CityError, lot_frame, lot_numbers, lot_rectangle

PARAMS = Params()  # 20 m blocks, 6 m streets, 2 x 2 lots of 10 m
SIZE = PARAMS.block_size / PARAMS.lots_per_side
SQUARE = ((-200.0, -200.0), (200.0, -200.0), (200.0, 200.0), (-200.0, 200.0))
LAYOUT = generate(SQUARE, (), PARAMS, angle=30.0)


def _local(x, z, angle=LAYOUT.angle):
    """World (x, z) in the grid's own directions: along its x, then along its z."""
    c, s = math.cos(math.radians(angle)), math.sin(math.radians(angle))
    return x * c + z * s, -x * s + z * c


def _center(lot_id):
    lot = next(lot for lot in LAYOUT.lots if lot.id == lot_id)
    return tuple(sum(v) / 4 for v in zip(*lot.corners, strict=True))


def _whole_block(negative=False):
    """A block (i, j) with all four of its lots in the layout."""
    ids = {lot.id for lot in LAYOUT.lots}
    for lot in LAYOUT.lots:
        i, j, _, _ = lot_numbers(lot.id)
        if (i < 0 and j < 0) == negative and all(
            f"lot_{lot.id.split('_')[1]}_{lot.id.split('_')[2]}_{a}_{b}" in ids
            for a in range(2)
            for b in range(2)
        ):
            return lot.id.rsplit("_", 2)[0]  # lot_<i>_<j>
    raise AssertionError("no whole block")


def test_every_generated_lot_id_names_its_block_and_lot():
    """The id format is an interface between the generator and one-building swaps."""
    pitch, half = PARAMS.block_size + PARAMS.street_width, PARAMS.street_width / 2
    for lot in LAYOUT.lots:
        i, j, a, b = lot_numbers(lot.id)
        x, z = _local(*_center(lot.id))
        assert x == pytest.approx(i * pitch + half + (a + 0.5) * SIZE)
        assert z == pytest.approx(j * pitch + half + (b + 0.5) * SIZE)


@pytest.mark.parametrize(
    ("lot_id", "numbers"),
    [("lot_3_12_0_1", (3, 12, 0, 1)), ("lot_m3_m12_1_0", (-3, -12, 1, 0))],
)
def test_lot_numbers_read_m_as_minus(lot_id, numbers):
    assert lot_numbers(lot_id) == numbers


@pytest.mark.parametrize("bad", ["lot_3_12_0", "box_3_12_0_1", "lot_-3_12_0_1", "lot_3_12_0_1x"])
def test_a_malformed_lot_id_is_refused(bad):
    with pytest.raises(CityError, match=bad):
        lot_numbers(bad)


def test_one_lot_is_its_own_rectangle():
    block = _whole_block()
    lots, center, width, depth = lot_rectangle([f"{block}_1_0"], LAYOUT)
    assert lots == (f"{block}_1_0",)
    assert center == pytest.approx(_center(f"{block}_1_0"))
    assert (width, depth) == pytest.approx((SIZE, SIZE))


def test_two_side_by_side_lots_make_a_rectangle_two_lots_wide():
    block = _whole_block()
    lots, center, width, depth = lot_rectangle([f"{block}_1_0", f"{block}_0_0"], LAYOUT)
    assert lots == (f"{block}_0_0", f"{block}_1_0")
    a, b = _center(f"{block}_0_0"), _center(f"{block}_1_0")
    assert center == pytest.approx(((a[0] + b[0]) / 2, (a[1] + b[1]) / 2))
    assert (width, depth) == pytest.approx((2 * SIZE, SIZE))


@pytest.mark.parametrize("negative", [False, True])
def test_two_diagonal_lots_take_in_the_other_two(negative):
    block = _whole_block(negative)
    lots, center, width, depth = lot_rectangle([f"{block}_0_0", f"{block}_1_1"], LAYOUT)
    assert lots == tuple(f"{block}_{a}_{b}" for a in range(2) for b in range(2))
    corners = [_center(lot_id) for lot_id in lots]
    assert center == pytest.approx(tuple(sum(v) / 4 for v in zip(*corners, strict=True)))
    assert (width, depth) == pytest.approx((2 * SIZE, 2 * SIZE))


def test_a_missing_lot_inside_the_rectangle_is_left_out():
    """A corner the outline cut off is no lot: the building still covers the rest."""
    block = _whole_block()
    lots = tuple(lot for lot in LAYOUT.lots if lot.id != f"{block}_1_0")
    layout = dataclasses.replace(LAYOUT, lots=lots)
    lots, center, _, _ = lot_rectangle([f"{block}_0_0", f"{block}_1_1"], layout)
    assert lots == (f"{block}_0_0", f"{block}_0_1", f"{block}_1_1")
    assert center == pytest.approx(lot_rectangle([f"{block}_0_0", f"{block}_1_1"], LAYOUT)[1])


def test_lots_in_two_blocks_are_refused_naming_the_street():
    """Neighbors across the street between block (i, j) and block (i + 1, j)."""
    by_numbers = {lot_numbers(lot.id): lot.id for lot in LAYOUT.lots}
    (i, j, _, _), left = next(
        (n, id)
        for n, id in by_numbers.items()
        if n[2:] == (1, 0) and (n[0] + 1, n[1], 0, 0) in by_numbers
    )
    right = by_numbers[(i + 1, j, 0, 0)]
    with pytest.raises(
        CityError, match=rf"street between blocks \({i}, {j}\) and \({i + 1}, {j}\)"
    ):
        lot_rectangle([left, right], LAYOUT)


def test_a_lot_not_in_the_city_is_refused():
    with pytest.raises(CityError, match="lot_999_999_0_0"):
        lot_rectangle(["lot_999_999_0_0"], LAYOUT)


def test_a_lot_frame_is_the_rectangles_center_and_the_grid_angle():
    block = _whole_block()
    lot_ids = [f"{block}_0_0", f"{block}_1_1"]
    x, z, angle = lot_frame(lot_ids, LAYOUT)
    assert (x, z) == lot_rectangle(lot_ids, LAYOUT)[1]
    assert angle == LAYOUT.angle
