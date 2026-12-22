"""Small helpers shared by the tests."""

import math

from citylayout.geometry import point_in_polygon, segments_intersect


def rotate(poly, degrees):
    c, s = math.cos(math.radians(degrees)), math.sin(math.radians(degrees))
    return tuple((x * c - z * s, x * s + z * c) for x, z in poly)


def fully_inside(corners, outline):
    sides = list(zip(corners, corners[1:] + corners[:1], strict=True))
    edges = list(zip(outline, outline[1:] + outline[:1], strict=True))
    return all(point_in_polygon(p, outline) for p in corners) and not any(
        segments_intersect(*side, *edge) for side in sides for edge in edges
    )


def assert_faces_point_up(points, counts, connects):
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
