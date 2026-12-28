"""The kit: the mesh of each road shape, around its own middle, with y = 0 at the sidewalk's top."""

import math
from dataclasses import dataclass

from citylayout.roads import _SHAPES, check_roads, fit_roads

COLORS = {
    "road": (0.16, 0.16, 0.18),
    "gutter": (0.32, 0.32, 0.33),
    "line": (0.95, 0.95, 0.9),
    "curb": (0.62, 0.62, 0.6),
    "sidewalk": (0.75, 0.73, 0.7),
    "ground": (0.45, 0.55, 0.4),
}
STRIPES = 9  # across the road between the gutters, the middle one split in two
_GUTTERS = (0, STRIPES + 2)  # the first and last strips of the cross-section
# The painted strips of the cross-section, for each stretch between two _rows() going outward: the
# rounding, the crosswalk (every other stripe), the space and the stop line. That one covers the
# half where traffic arrives: coming in along -x with y up, a driver's right is -z.
_LINES = ((), (1, 3, 5, 6, 8, 10), (), (1, 2, 3, 4, 5))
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
    """The road's cross-section: (distance from its middle, share of the crown's height) points."""
    half = params.street_width / 2
    edge = half - roads.gutter_width
    across = sorted([0.0, *((2 * k - STRIPES) / STRIPES for k in range(STRIPES + 1))])
    return [(-half, 0.0), *((u * edge, 1 - u * u) for u in across), (half, 0.0)]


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


def _sheet(mesh, xs, zs, height, part, turn=0):
    """A grid of faces over xs and zs, turned by quarter turns. `part(i, j)` names each face."""

    def point(x, z):
        y = height(x, z)
        for _ in range(turn):
            x, z = -z, x
        return (x, y, z)

    for i, (x0, x1) in enumerate(zip(xs, xs[1:], strict=False)):
        for j, (z0, z1) in enumerate(zip(zs, zs[1:], strict=False)):
            mesh.face(part(i, j), [point(x0, z0), point(x0, z1), point(x1, z1), point(x1, z0)])


def _street(params, roads):
    end = params.block_size / 2 - _rows(params, roads)[-1]
    section = _section(params, roads)
    mesh = _Mesh()
    _lane(mesh, [-end, end], section, roads)
    return mesh.done()


def _lane(mesh, xs, section, roads, turn=0, lines=((),)):
    """A stretch of street along x, with points across it at each of xs. `lines` holds the painted
    strips between each two of them."""
    share = dict(section)

    def height(_, z):
        return roads.crown_height * share[z] - roads.curb_height

    def part(i, j):
        return "gutter" if j in _GUTTERS else "line" if j in lines[i] else "road"

    _sheet(mesh, xs, [z for z, _ in section], height, part, turn)


def _intersection(held, params, roads):
    """The shape with a block at each of the `held` positions (see roads._AROUND)."""
    section = _section(params, roads)
    share = dict(section)
    across, half = [z for z, _ in section], params.street_width / 2
    edge = half - roads.gutter_width
    streets = {(k + side) % 4 for k in held for side in (0, 1)}  # +x, +z, -x, -z

    def fade(t, side):
        """1 across the middle, or an even fall to 0 toward a side with no street."""
        if side in streets:
            return 1.0
        u = min(max((t / edge + 1) / 2, 0.0), 1.0)
        return u * u * (3 - 2 * u)

    def height(x, z):
        a, b = share[z] * fade(x, 2), share[x] * fade(z, 3)
        return roads.crown_height * (a + b - a * b) - roads.curb_height

    def part(i, j):
        closed = (i == 0 and 2 not in streets) or (j == 0 and 3 not in streets)
        return "gutter" if closed or (i in _GUTTERS and j in _GUTTERS) else "road"

    mesh = _Mesh()
    _sheet(mesh, across, across, height, part)  # every shape has the +x and +z streets
    for turn in sorted(streets):
        _lane(
            mesh,
            [half, *(half + row for row in _rows(params, roads))],
            section,
            roads,
            turn,
            _LINES,
        )
    radius, low = roads.corner_radius, -roads.curb_height
    for turn in held:
        corner = [
            (half, half),
            *((half + radius * (1 - c), half + radius * (1 - s)) for c, s in _ARC),
        ]
        for _ in range(turn):
            corner = [(-z, x) for x, z in corner]
        middle, *curve = [(x, low, z) for x, z in corner]
        for a, b in zip(curve, curve[1:], strict=False):
            mesh.face("gutter", [middle, a, b])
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
    crossings = {shape: _intersection(held, params, roads) for shape, held in _SHAPES.items()}
    return {"block": _block(params, roads), "street": _street(params, roads), **crossings}
