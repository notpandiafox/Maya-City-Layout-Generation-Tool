"""The spec's lot rule done the slow, obvious way. Only used by tests to check the band sweep.

A lot is kept when the lot grown by the tolerance on every side has all four corners inside the
outline and no outline edge touches any of its four sides. Everything happens in the grid frame,
where streets run along the axes.
"""

import math

from citylayout.geometry import point_in_polygon, segments_intersect, tolerance


def simple_lot_ids(outline, angle, params):
    c, s = math.cos(math.radians(angle)), math.sin(math.radians(angle))
    local = [(x * c + z * s, -x * s + z * c) for x, z in outline]
    edges = list(zip(local, local[1:] + local[:1], strict=True))
    pitch = params.block_size + params.street_width
    eps = tolerance(outline)
    lot = params.block_size / params.lots_per_side
    lo_i = math.floor(min(x for x, _ in local) / pitch) - 1
    hi_i = math.ceil(max(x for x, _ in local) / pitch) + 1
    lo_j = math.floor(min(z for _, z in local) / pitch) - 1
    hi_j = math.ceil(max(z for _, z in local) / pitch) + 1
    kept = set()
    for i in range(lo_i, hi_i + 1):
        for j in range(lo_j, hi_j + 1):
            for a in range(params.lots_per_side):
                for b in range(params.lots_per_side):
                    x0 = i * pitch + params.street_width / 2 + a * lot
                    z0 = j * pitch + params.street_width / 2 + b * lot
                    lo_x, lo_z, hi_x, hi_z = x0 - eps, z0 - eps, x0 + lot + eps, z0 + lot + eps
                    corners = [(lo_x, lo_z), (hi_x, lo_z), (hi_x, hi_z), (lo_x, hi_z)]
                    sides = list(zip(corners, corners[1:] + corners[:1], strict=True))
                    if all(point_in_polygon(p, local) for p in corners) and not any(
                        segments_intersect(*side, *edge) for side in sides for edge in edges
                    ):
                        kept.add(f"lot_{i}_{j}_{a}_{b}".replace("-", "m"))
    return kept
