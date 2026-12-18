"""citymaya.rules: the Maya side's pure rules, tested without Maya."""

import math

import pytest
from helpers import rotate

from citylayout import Box, generate
from citymaya.rules import (
    box_transform,
    ground_faces,
    paint_grid,
    paint_plane,
    paint_value,
    sample_params,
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


def _assert_faces_point_up(points, counts, connects):
    assert all(y == 0.0 for _, y, _ in points)
    start = 0
    for count in counts:
        face = [points[i] for i in connects[start : start + count]]
        start += count
        # y of the face normal, right-handed: the sum of z_i * x_next - x_i * z_next.
        normal_y = sum(
            z0 * x1 - x0 * z1
            for (x0, _, z0), (x1, _, z1) in zip(face, face[1:] + face[:1], strict=True)
        )
        assert normal_y > 0


def test_ground_faces_point_up():
    blocks = generate(rotate(((-200, -80), (200, -80), (200, 80), (-200, 80)), 25), ()).blocks
    points, counts, connects = ground_faces(blocks)
    assert counts == [4] * len(blocks)
    assert sorted(connects) == list(range(len(points)))
    _assert_faces_point_up(points, counts, connects)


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
    _assert_faces_point_up(points, counts, connects)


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
