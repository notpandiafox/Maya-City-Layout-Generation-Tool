"""citymaya.rules: the Maya side's pure rules, tested without Maya."""

import math

import pytest
from helpers import rotate

from citylayout import Box, generate
from citymaya.rules import box_transform, ground_faces, sample_params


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


def test_ground_faces_point_up():
    blocks = generate(rotate(((-200, -80), (200, -80), (200, 80), (-200, 80)), 25), ()).blocks
    points, counts, connects = ground_faces(blocks)
    assert counts == [4] * len(blocks)
    assert sorted(connects) == list(range(len(points)))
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


def test_sampling_a_closed_curve_never_repeats_its_start():
    params = sample_params(2.0, 10.0)
    assert len(params) == 200
    assert params[0] == 2.0 and params[-1] < 10.0
    assert params[1] - params[0] == pytest.approx((10.0 - 2.0) / 200)
