"""Small helpers shared by the tests."""

import json
import math

from citylayout import Layout, PaintedMap, Params
from citylayout.geometry import point_in_polygon, segments_intersect


def rotate(poly, degrees):
    c, s = math.cos(math.radians(degrees)), math.sin(math.radians(degrees))
    return tuple((x * c - z * s, x * s + z * c) for x, z in poly)


DEFAULTS = Params()


def block_city(cells, angle=0.0, params=DEFAULTS):
    """A layout with a block at each grid position (i, j), and nothing else."""
    size, pitch = params.block_size, params.block_size + params.street_width
    blocks = []
    for i, j in cells:
        x, z = i * pitch + params.street_width / 2, j * pitch + params.street_width / 2
        square = ((x, z), (x + size, z), (x + size, z + size), (x, z + size))
        blocks.append(rotate(square, angle))
    return Layout(angle, tuple(blocks), (), ())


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


def golden_city():
    """generate()'s arguments for tests/golden/layout.json's city: a wobbly outline across the
    origin turned 20 degrees, two centers, a map and a seed. The C++ core must match it."""
    angles = [2 * math.pi * k / 40 for k in range(40)]
    outline = [
        (
            (180 + 25 * math.sin(3 * t)) * math.cos(t) + 15,
            (120 + 25 * math.sin(3 * t)) * math.sin(t),
        )
        for t in angles
    ]
    values = tuple(tuple(((5 * r + c) % 7 - 3) / 3 for c in range(5)) for r in range(5))
    painted = PaintedMap((-150.0, -150.0), 60.0, values)
    turned = rotate(outline, 20)
    return turned, ((20.0, 10.0), (-90.0, -30.0)), Params(seed=7), painted


def as_data(layout):
    """A layout as JSON data, the golden file's shape."""
    return json.loads(
        json.dumps(
            {
                "angle": layout.angle,
                "blocks": layout.blocks,
                "lots": [[lot.id, lot.corners, lot.influence] for lot in layout.lots],
                "boxes": [
                    [b.lot_id, b.center, b.width, b.depth, b.angle, b.height] for b in layout.boxes
                ],
            }
        )
    )
