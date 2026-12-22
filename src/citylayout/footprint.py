"""Placement footprints and the boxes they hide, shared by the Maya tool and the USD export so
both hide the same boxes for the same placement records (Maya tool spec req 11, USD rule 5).

A placement stands at translate (x, z), turned by its rotateY, which turns +X toward -Z as Maya's
does. Its asset's extent is (x0, x1, z0, z1, height) along the placement's own axes, in scene
units.
"""

import math


def asset_extent(low, high, up_axis, size):
    """An asset's extent from its USD bounding box corners `low` and `high` (in stage units, its
    up axis "Y" or "Z"), times `size`: one stage unit in scene units. A Z-up asset stands up by
    rotateX -90, so its +Y points to -Z."""
    (x0, y0, z0), (x1, y1, z1) = low, high
    if up_axis == "Z":
        y0, y1, z0, z1 = z0, z1, -y1, -y0
    return tuple(value * size for value in (x0, x1, z0, z1, y1 - y0))


def footprint(extent, translate, rotate_y):
    """The four ground corners (x, z) of an asset with `extent`, standing at `translate`."""
    x0, x1, z0, z1 = extent[:4]
    c, s = math.cos(math.radians(rotate_y)), math.sin(math.radians(rotate_y))
    tx, tz = translate
    return [
        (tx + x * c + z * s, tz - x * s + z * c)
        for x, z in ((x0, z0), (x1, z0), (x1, z1), (x0, z1))
    ]


def box_corners(box):
    """A box's four ground corners (x, z), its width along the grid's x."""
    w, d = box.width / 2, box.depth / 2
    c, s = math.cos(math.radians(box.angle)), math.sin(math.radians(box.angle))
    x, z = box.center
    return [(x + u * c - v * s, z + u * s + v * c) for u, v in ((-w, -d), (w, -d), (w, d), (-w, d))]


def _apart(a, b):
    """Whether one of the two convex shapes' edges separates them. Touching counts as apart."""
    for shape in (a, b):
        for (x0, z0), (x1, z1) in zip(shape, shape[1:] + shape[:1], strict=True):
            nx, nz = z1 - z0, x0 - x1  # the edge's normal
            on_a = [nx * x + nz * z for x, z in a]
            on_b = [nx * x + nz * z for x, z in b]
            if max(on_a) <= min(on_b) or max(on_b) <= min(on_a):
                return True
    return False


def covered(corners, boxes):
    """Sorted lot ids of the boxes a footprint's `corners` overlap by more than touching."""
    xs, zs = [x for x, _ in corners], [z for _, z in corners]
    hits = []
    for box in boxes:
        reach = (box.width + box.depth) / 2  # at least half its diagonal
        (x, z) = box.center
        if min(xs) - reach < x < max(xs) + reach and min(zs) - reach < z < max(zs) + reach:
            if not _apart(corners, box_corners(box)):
                hits.append(box.lot_id)
    return sorted(hits)
