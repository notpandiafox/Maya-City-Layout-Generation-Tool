"""citymaya.rules: the Maya side's pure rules, tested without Maya."""

import math

import pytest
from helpers import assert_faces_point_up

from citylayout import Box
from citylayout.footprint import box_corners, footprint
from citymaya.rules import (
    CityError,
    asset_conversion,
    box_transform,
    combine_map,
    fit_warnings,
    leaves,
    lost_lots,
    paint_grid,
    paint_plane,
    paint_value,
    road_fit_warnings,
    sample_image,
    sample_params,
    world_yaw,
)


def _maya_rotate_y(point, degrees):
    """Maya's rotateY, from its documented matrix: +X turns toward -Z."""
    x, y, z = point
    c, s = math.cos(math.radians(degrees)), math.sin(math.radians(degrees))
    return (x * c + z * s, y, -x * s + z * c)


def test_a_turned_box_lands_on_the_generators_footprint():
    box = Box("lot_0_0_0_0", (40.0, -10.0), 8.0, 6.0, 30.0, 12.0)
    translate, rotate_xyz, scale = box_transform(box)
    assert scale == (8.0, 12.0, 6.0)
    assert translate == (40.0, 6.0, -10.0)  # a unit cube centered at the origin sits on y = 0
    c, s = math.cos(math.radians(30)), math.sin(math.radians(30))
    for hx, hz in ((4.0, 3.0), (-4.0, 3.0), (4.0, -3.0)):
        # The generator turns a footprint corner (hx, hz) by its angle, +X toward +Z.
        expected = (40.0 + hx * c - hz * s, -10.0 + hx * s + hz * c)
        x, _, z = _maya_rotate_y((hx, 0.0, hz), rotate_xyz[1])
        assert (x + translate[0], z + translate[2]) == pytest.approx(expected)


def test_the_paint_grid_covers_the_outline_with_a_vertex_every_quarter_block():
    outline = ((-30.0, -12.0), (41.0, -12.0), (41.0, 25.0), (-30.0, 25.0))
    origin, cell, columns, rows = paint_grid(outline, 20.0)
    assert (origin, cell) == ((-30.0, -12.0), 5.0)
    assert origin[0] + (columns - 1) * cell >= 41.0 > origin[0] + (columns - 2) * cell
    assert origin[1] + (rows - 1) * cell >= 25.0 > origin[1] + (rows - 2) * cell


def test_the_paint_plane_lays_vertices_row_by_row_along_z_and_faces_up():
    points, counts, connects = paint_plane((10.0, -4.0), 2.0, 3, 2)
    assert points == [
        (10.0, 0.0, -4.0), (12.0, 0.0, -4.0), (14.0, 0.0, -4.0),
        (10.0, 0.0, -2.0), (12.0, 0.0, -2.0), (14.0, 0.0, -2.0),
    ]  # fmt: skip
    assert counts == [4, 4]
    assert_faces_point_up(points, counts, connects)


@pytest.mark.parametrize(
    ("color", "value"),
    [
        ((0.5, 0.5, 0.5), 0.0),
        ((1.0, 1.0, 1.0), 1.0),
        ((0.0, 0.0, 0.0), -1.0),
        ((0.75, 0.75, 0.75), 0.5),
        ((1.0, 0.5, 0.0), 0.0),  # brightness: the mean of red, green and blue
        ((2.0, 2.0, 2.0), 1.0),  # brighter than white is clamped
        (None, 0.0),  # unpainted
    ],
)
def test_a_painted_color_becomes_a_map_value(color, value):
    assert paint_value(color) == pytest.approx(value)


def test_sampling_a_closed_curve_never_repeats_its_start():
    params = sample_params(2.0, 10.0)
    assert len(params) == 200
    assert params[0] == 2.0 and params[-1] < 10.0
    assert params[1] - params[0] == pytest.approx((10.0 - 2.0) / 200)


def _rgba(rows_top_first):
    """RGBA bytes as Maya's MImage gives them: bottom row first."""
    return bytes(
        v for row in reversed(rows_top_first) for grey in row for v in (grey,) * 3 + (255,)
    )


def test_an_image_lands_top_toward_minus_z_and_left_toward_minus_x():
    W, B, G = 255, 0, 128
    pixels = _rgba([[W, G, B], [G, G, G], [B, G, W]])  # 3 x 3, top row first
    values = sample_image(pixels, 3, 3, columns=5, rows=3)
    rows = [values[i : i + 5] for i in range(0, 15, 5)]
    assert rows[0][0] == 1.0 and rows[0][-1] == -1.0  # top: -Z, left to right along +X
    assert rows[-1][0] == -1.0 and rows[-1][-1] == 1.0  # bottom: +Z
    assert rows[1] == pytest.approx([128 / 127.5 - 1] * 5)  # the grey middle row
    assert rows[0][2] == pytest.approx(128 / 127.5 - 1)  # the middle column, nearest pixel


def test_a_one_pixel_image_covers_the_whole_grid():
    assert sample_image(_rgba([[255]]), 1, 1, columns=3, rows=2) == [1.0] * 6


@pytest.mark.parametrize(
    ("paint", "image", "values"),
    [
        ([], [], []),  # no map at all
        ([0.5, -1.0], [], [0.5, -1.0]),
        ([], [0.25, 0.0], [0.25, 0.0]),
        ([0.5, -1.0, 0.75], [0.75, 0.5, -1.0], [1.0, -0.5, -0.25]),  # they add, clamped
        ([-0.75], [-0.5], [-1.0]),
    ],
)
def test_paint_and_image_add_clamped_to_plus_minus_one(paint, image, values):
    assert combine_map(paint, image) == pytest.approx(values)


@pytest.mark.parametrize(
    ("meters_per_unit", "up_axis", "conversion"),
    [
        (0.01, "Y", (1.0, 0.0)),  # mayaUSD shows a stage unit as a Maya centimeter
        (1.0, "Y", (100.0, 0.0)),
        (0.01, "Z", (1.0, -90.0)),  # -90 about X stands +Z up on +Y
        (0.3048, "Z", (30.48, -90.0)),
    ],
)
def test_an_asset_is_converted_from_its_units_and_up_axis(meters_per_unit, up_axis, conversion):
    assert asset_conversion(meters_per_unit, up_axis) == pytest.approx(conversion)


def test_lost_lots_names_each_placement_with_only_its_missing_lots():
    placed = [("a", ["l1"]), ("b", ["l2", "l3", "l4"]), ("free", [])]
    assert lost_lots(placed, {"l1", "l3"}) == [("b", ["l2", "l4"])]
    assert lost_lots(placed, {"l1", "l2", "l3", "l4"}) == []


@pytest.mark.parametrize(
    ("size", "off"),
    [
        ((12.49, 7.51, 20.0), []),  # 24.9% over and under: inside fit_tolerance 25%
        ((12.51, 8.0, 20.0), ["width"]),
        ((10.0, 7.49, 20.0), ["depth"]),
        ((10.0, 8.0, 25.1), ["height"]),
        ((5.0, 16.0, 40.0), ["width", "depth", "height"]),
    ],
)
def test_fit_warns_just_over_fit_tolerance_and_not_just_under(size, off):
    warnings = fit_warnings("hall", size, (10.0, 10.0, 20.0), 0.25, ("the box",) * 3)
    assert [w.split()[1] for w in warnings] == off
    assert all(w.startswith("hall's ") and "the box's" in w and "25%" in w for w in warnings)


SQUARE = [(0.0, 0.0), (10.0, 0.0), (10.0, 10.0), (0.0, 10.0)]


def _rect(x0, x1, z0, z1):
    return [(x0, z0), (x1, z0), (x1, z1), (x0, z1)]


@pytest.mark.parametrize(
    ("corners", "out"),
    [
        (_rect(2.0, 9.999, 2.0, 8.0), False),
        (_rect(2.0, 10.001, 2.0, 8.0), True),
        (_rect(-5.0, -1.0, 2.0, 8.0), True),
        (_rect(-1.0, 11.0, -1.0, 11.0), True),  # all around it
        (_rect(4.0, 10.0, 2.0, 8.0), False),  # flush with its edge
        (_rect(-1.0, 11.0, 4.0, 6.0), True),  # through it, both ends out
        (_rect(-5.0, 15.0, 0.0, 10.0), True),  # flush on two sides, both ends out
        (_rect(-5.0, 10.0, 0.0, 10.0), True),  # flush on three sides, one end out
        (_rect(0.0, 10.0, 0.0, 10.0), False),  # flush on all sides
    ],
)
def test_a_footprint_leaves_a_polygon_just_over_its_edge(corners, out):
    assert leaves(corners, SQUARE) is out


def test_a_footprint_leaves_a_polygon_lying_wholly_inside_it():
    assert leaves(_rect(-1.0, 11.0, -1.0, 11.0), [(4, 4), (6, 4), (5, 6)]) is True


def test_a_footprint_leaves_between_polygon_corners_its_sides_touch():
    corners = [(0, 0), (10, 0), (10, 4), (10, 6), (10, 10), (0, 10), (0, 6), (0, 4)]
    assert leaves(_rect(-1.0, 11.0, 4.0, 6.0), corners) is True


@pytest.mark.parametrize("over", [0.0, 0.001])
def test_a_turned_footprint_flush_with_a_turned_block_is_inside_it(over):
    """Its corners land on the block's only to within rounding."""
    for degrees in range(0, 90):
        extent = (-10.0, 10.0 + over, -10.0, 10.0, 5.0)
        block = box_corners(Box("lot", (4321.1, -987.3), 20.0, 20.0, float(degrees), 5.0))
        assert leaves(footprint(extent, (4321.1, -987.3), -degrees), block) is (over > 0), degrees


def test_a_footprint_leaves_a_polygon_a_thin_slit_cuts_through():
    """No corner is outside and no polygon corner is inside, but its edges cross the slit."""
    slit = [(0, 0), (10, 0), (10, 10), (5.01, 10), (5.01, -5), (4.99, -5), (4.99, 10), (0, 10)]
    assert leaves(_rect(1.0, 9.0, 4.0, 6.0), slit) is True


def _turned(degrees):
    """The world matrix, row by row, of a node at rotateY = degrees and a far translate."""
    rows = [_maya_rotate_y(axis, degrees) for axis in ((1, 0, 0), (0, 1, 0), (0, 0, 1))]
    return [v for row in rows for v in (*row, 0.0)] + [5e4, 12.0, -3e4, 1.0]


@pytest.mark.parametrize("degrees", [0, 33, 90, 179, -90, -145.5])
def test_a_ground_turn_is_read_back_from_the_world_matrix(degrees):
    assert world_yaw("hall1", _turned(degrees)) == pytest.approx(degrees)


@pytest.mark.parametrize(
    ("index", "change"),
    [(0, 0.001), (1, 0.001), (2, 0.001), (4, 0.001), (5, 0.001), (6, 0.001), (8, 0.001),
     (9, 0.001), (10, 0.001), (5, -2.0)],
)  # fmt: skip
def test_any_tilt_scale_or_shear_is_refused_by_name(index, change):
    matrix = _turned(33)
    matrix[index] += change
    with pytest.raises(CityError, match="hall1 is tilted, scaled or sheared"):
        world_yaw("hall1", matrix)


@pytest.mark.parametrize("size", [(20.0, 6.0), (20.19, 5.95), (19.81, 6.05)])
def test_a_road_asset_within_1_percent_of_its_shape_fits(size):
    assert road_fit_warnings("street", "road.usd", size, (20.0, 6.0)) == []


@pytest.mark.parametrize("size", [(20.21, 6.0), (19.79, 6.0), (20.0, 6.07), (20.0, 5.93), (0, 0)])
def test_a_road_asset_over_1_percent_off_in_length_or_width_warns(size):
    (warning,) = road_fit_warnings("street", "road.usd", size, (20.0, 6.0))
    assert warning.startswith(
        f"road.usd is {size[0]:.2f} x {size[1]:.2f}, but the generated street"
    )
    assert "street is 20.00 x 6.00" in warning
