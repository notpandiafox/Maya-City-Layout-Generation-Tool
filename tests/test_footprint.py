"""Footprints and overlap: which boxes a placement hides (Maya tool spec req 11, USD rule 5).

Shared by the Maya tool and the USD export, so both hide the same boxes for the same records.
"""

import math

import pytest

from citylayout import Box
from citylayout.footprint import asset_extent, box_corners, covered, footprint


def test_a_y_up_asset_keeps_its_axes_scaled_to_scene_units():
    assert asset_extent((-1.0, 0.0, -2.0), (3.0, 10.0, 4.0), "Y", 0.5) == (
        -0.5, 1.5, -1.0, 2.0, 5.0,
    )  # fmt: skip


def test_a_z_up_asset_stands_up_its_y_becoming_minus_z():
    """Stood up by rotateX -90, as Maya shows it: its +Y points to Maya's -Z."""
    assert asset_extent((-1.0, -2.0, 0.0), (3.0, 4.0, 10.0), "Z", 2.0) == (
        -2.0, 6.0, -8.0, 4.0, 20.0,
    )  # fmt: skip


def test_a_footprint_turns_with_rotate_y_the_maya_way():
    """rotateY 90 turns +X toward -Z."""
    corners = footprint((0.0, 4.0, -1.0, 1.0, 9.0), (10.0, 20.0), 90.0)
    assert sum(corners, ()) == pytest.approx((9.0, 20.0, 9.0, 16.0, 11.0, 16.0, 11.0, 20.0))


def test_box_corners_lie_along_the_grid():
    box = Box("lot_0_0_0_0", (5.0, 5.0), 4.0, 2.0, 30.0, 12.0)
    c, s = math.cos(math.radians(30)), math.sin(math.radians(30))
    expected = [
        (5 + u * c - v * s, 5 + u * s + v * c) for u, v in [(-2, -1), (2, -1), (2, 1), (-2, 1)]
    ]
    assert sum(box_corners(box), ()) == pytest.approx(sum(expected, ()))


BOXES = [
    Box("left", (0.0, 0.0), 4.0, 4.0, 0.0, 10.0),
    Box("right", (6.0, 0.0), 4.0, 4.0, 0.0, 10.0),  # 2 apart from left: x 4 to 8
    Box("turned", (0.0, 20.0), 4.0, 4.0, 45.0, 10.0),
]


@pytest.mark.parametrize(
    ("x", "hidden"),
    [
        (-10.0, []),
        (-5.0 + 1e-6, ["left"]),  # its right edge just over left's at x = -2
        (-5.0 - 1e-6, []),  # just short of it
        (-5.0, []),  # touching hides nothing
        (3.0, ["left", "right"]),  # across the gap between them
    ],
)
def test_a_footprint_hides_the_boxes_it_overlaps(x, hidden):
    corners = footprint((-3.0, 3.0, -1.0, 1.0, 5.0), (x, 0.0), 0.0)
    assert covered(corners, BOXES) == hidden


def test_overlap_is_measured_on_turned_shapes_not_their_bounding_boxes():
    """The turned box's corner points along +x to x = 2.83; its bounding box reaches 2.83 at
    every z, its diamond only at z = 20."""
    beside_the_corner = footprint((-0.5, 0.5, -0.5, 0.5, 1.0), (2.6, 21.5), 0.0)
    on_the_corner = footprint((-0.5, 0.5, -0.5, 0.5, 1.0), (2.6, 20.0), 0.0)
    assert covered(beside_the_corner, BOXES) == []
    assert covered(on_the_corner, BOXES) == ["turned"]
