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
