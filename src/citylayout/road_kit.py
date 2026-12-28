"""The kit: the mesh of each road shape, around its own middle, with y = 0 at the sidewalk's top."""

import math
from dataclasses import dataclass

from citylayout.roads import check_roads, fit_roads

COLORS = {
    "road": (0.16, 0.16, 0.18),
    "gutter": (0.32, 0.32, 0.33),
    "line": (0.95, 0.95, 0.9),
    "curb": (0.62, 0.62, 0.6),
    "sidewalk": (0.75, 0.73, 0.7),
    "ground": (0.45, 0.55, 0.4),
}
STRIPES = 9  # across the road between the gutters, the middle one split in two
# (cos, sin) over a quarter turn, the ends exact so that corners meet the straight sides. An even
# number of steps puts a point at 45 degrees, where a box's corner comes closest to the curb.
_STEPS = 8
_ARC = (
    (1.0, 0.0),
    *(
        (math.cos(math.pi / 2 * k / _STEPS), math.sin(math.pi / 2 * k / _STEPS))
        for k in range(1, _STEPS)
    ),
    (0.0, 1.0),
)


@dataclass(frozen=True)
class KitMesh:
    """A mesh as (x, y, z) points, face sizes, vertex indices, and the part of each face."""

    points: tuple[tuple[float, float, float], ...]
    counts: tuple[int, ...]
    connects: tuple[int, ...]
    parts: tuple[str, ...]


class _Mesh:
    """Collects faces. Equal points are shared, and a face without area is left out, so a setting
    of 0 needs no case of its own."""

    def __init__(self):
        self.points, self.counts, self.connects, self.parts = {}, [], [], []

    def face(self, part, corners):
        """`corners` run counter-clockwise seen from the side the face points to."""
        ids = [self.points.setdefault(p, len(self.points)) for p in corners]
        ids = [k for k, before in zip(ids, ids[-1:] + ids[:-1], strict=True) if k != before]
        if len(ids) > 2:
            self.counts.append(len(ids))
            self.connects.extend(ids)
            self.parts.append(part)

    def done(self):
        return KitMesh(
            tuple(self.points), tuple(self.counts), tuple(self.connects), tuple(self.parts)
        )


def _section(params, roads):
    """The road's cross-section: (distance from its middle, height above the gutter) points."""
    half = params.street_width / 2
    edge = half - roads.gutter_width
    across = sorted([0.0, *((2 * k - STRIPES) / STRIPES for k in range(STRIPES + 1))])
    crown = [(u * edge, roads.crown_height * (1 - u * u)) for u in across]
    return [(-half, 0.0), *crown, (half, 0.0)]


def _rows(params, roads):
    """Where an intersection has points along a street, measured from the block's corner: the end
    of the rounding, the crosswalk's end, the stop line's start, and its end, where the street
    piece begins. On a short block they shrink to leave a fifth of it as plain street."""
    corner, width = roads.corner_radius, params.street_width
    crosswalk, space, stop_line = width / 3, width / 12, width / 20
    scale = min(1.0, (0.4 * params.block_size - corner) / (crosswalk + space + stop_line))
    rows = [corner]
    for size in (crosswalk, space, stop_line):
        rows.append(rows[-1] + size * scale)
    return rows


def _street(params, roads):
    end = params.block_size / 2 - _rows(params, roads)[-1]
    section = [(z, lift - roads.curb_height) for z, lift in _section(params, roads)]
    mesh = _Mesh()
    for k, ((z0, y0), (z1, y1)) in enumerate(zip(section, section[1:], strict=False)):
        part = "gutter" if k in (0, len(section) - 2) else "road"
        mesh.face(part, [(-end, y0, z0), (-end, y1, z1), (end, y1, z1), (end, y0, z0)])
    return mesh.done()


def _ring(params, roads, inset):
    """(x, z) points around the block, counter-clockwise, `inset` in from its edge. Any inset gives
    the same number of points, so two rings pair up; where one is too small, its points repeat.

    The straight sides have the points of the streets and intersections beside them.
    """
    half = params.block_size / 2
    edge, radius = half - inset, max(roads.corner_radius - inset, 0.0)
    arc = [(edge - radius * (1 - c), edge - radius * (1 - s)) for c, s in _ARC]
    along = [min(half - row, edge) for row in _rows(params, roads)[1:]]
    quarter = [(edge, a) for a in reversed(along)] + arc + [(a, edge) for a in along]
    ring = []
    for _ in range(4):
        ring += quarter
        quarter = [(-z, x) for x, z in quarter]
    return ring


def _block(params, roads):
    outer, inner = _ring(params, roads, 0.0), _ring(params, roads, roads.sidewalk_width)
    low = -roads.curb_height
    mesh = _Mesh()
    sides = zip(outer, outer[1:] + outer[:1], inner, inner[1:] + inner[:1], strict=True)
    for (ax, az), (bx, bz), (cx, cz), (dx, dz) in sides:
        mesh.face("curb", [(ax, 0.0, az), (bx, 0.0, bz), (bx, low, bz), (ax, low, az)])
        mesh.face("sidewalk", [(bx, 0.0, bz), (ax, 0.0, az), (cx, 0.0, cz), (dx, 0.0, dz)])
    mesh.face("ground", [(x, 0.0, z) for x, z in reversed(inner)])
    return mesh.done()


def kit(params, roads):
    """{shape: its mesh}. Raises LayoutError on a bad road setting; a too-big one is cut to fit."""
    check_roads(roads)
    roads = fit_roads(roads, params)
    return {"block": _block(params, roads), "street": _street(params, roads)}
