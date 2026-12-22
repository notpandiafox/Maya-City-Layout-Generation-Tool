"""U8: boxes under free and locked placements are hidden, worked out from the records (USD spec
rule 5), so an export and a regenerate hide the same boxes."""

from test_placements import (
    ASSETS,
    BIGGER,
    CM_ZUP,
    LAYOUT,
    LOT,
    OUTLINE,
    PARAMS,
    _center,
    _mean,
    _placement,
)
from test_read import PAIR, _invisible

from citylayout import generate
from cityusd import read_placements, write_city, write_layout
from cityusd.layout import box_id

# The towers are 10 m by 20 m, turned square to the grid; each box is 8 m with 2 m between.
X, Z = _mean(LAYOUT, PAIR)
FREE = _placement(name="free", lot_ids=(), translate=(X, 0.0, Z), rotate_y=-LAYOUT.angle)
X, Z = _center(LAYOUT, LOT)
LOCKED = _placement(  # in centimeters and Z-up: the footprint is in the city's meters
    name="locked", locked=True, asset=str(CM_ZUP), translate=(X, 0.0, Z), rotate_y=-LAYOUT.angle
)


def _ids(*lot_ids):
    return sorted(box_id(lot_id) for lot_id in lot_ids)


def test_a_free_placement_over_two_boxes_hides_exactly_those_two(tmp_path):
    write_city(tmp_path, LAYOUT, PARAMS, (FREE,))
    assert _invisible(tmp_path) == _ids(*PAIR)


def test_a_regenerate_hides_what_the_export_hid(tmp_path):
    write_city(tmp_path, LAYOUT, PARAMS, (FREE, LOCKED))
    before = _invisible(tmp_path)
    write_layout(tmp_path, LAYOUT, PARAMS, read_placements(tmp_path))
    assert _invisible(tmp_path) == before == _ids(*PAIR)


def test_a_locked_placement_hides_what_it_overlaps_once_its_lot_moved(tmp_path):
    write_city(tmp_path, LAYOUT, PARAMS, (LOCKED,))
    assert _invisible(tmp_path) == _ids(LOT)
    # With bigger blocks the lots shift under the tower, which stays where it was.
    write_layout(tmp_path, generate(OUTLINE, ((0.0, 0.0),), BIGGER), BIGGER, (LOCKED,))
    assert _invisible(tmp_path) == _ids("lot_1_0_0_1", LOT)


def test_an_asset_with_nothing_to_bound_hides_nothing(tmp_path):
    marker = _placement(name="marker", lot_ids=(), asset=str(ASSETS / "marker.usda"))
    write_city(tmp_path, LAYOUT, PARAMS, (marker,))
    assert _invisible(tmp_path) == []


def test_only_what_the_reference_brings_in_hides_boxes(tmp_path):
    # Bounding the whole file would count Ground (200 m) and Tower's dropped 500 m offset.
    asset = str(ASSETS / "offset_with_ground.usda")
    tower = _placement(
        name="tower", lot_ids=(), asset=asset, translate=LOCKED.translate, rotate_y=0
    )
    write_city(tmp_path, LAYOUT, PARAMS, (tower,))
    assert _invisible(tmp_path) == _ids(LOT)
