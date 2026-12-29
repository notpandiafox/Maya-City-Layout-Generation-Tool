"""The road settings, and where each block, street and intersection piece goes."""

import math
from dataclasses import dataclass, fields, replace

from citylayout.lots import _num
from citylayout.model import LayoutError, Point


@dataclass(frozen=True)
class RoadParams:
    sidewalk_width: float = 1.0
    curb_height: float = 0.15
    corner_radius: float = 1.5
    gutter_width: float = 0.3
    crown_height: float = 0.1


@dataclass(frozen=True)
class Piece:
    """One copy of a kit shape. `turn` is in degrees from +x toward +z, like the grid's angle."""

    name: str
    shape: str
    center: Point
    turn: float


def check_roads(roads):
    """Raise LayoutError naming the first setting that is negative or not finite."""
    for field in fields(roads):
        value = getattr(roads, field.name)
        if not 0 <= value < math.inf:  # also rejects nan
            raise LayoutError(f"{field.name} must be a finite number, at least 0, got {value}")


def fit_roads(roads, params):
    """The settings cut to what fits the grid, so a big value never stops a city."""
    return replace(
        roads,
        sidewalk_width=min(roads.sidewalk_width, params.block_size / 4),
        gutter_width=min(roads.gutter_width, params.street_width / 4),
        crown_height=min(roads.crown_height, roads.curb_height),
        # Past 3.4 gaps (2 + sqrt 2, rounded down), a box's corner would hang over the road.
        corner_radius=min(roads.corner_radius, params.block_size / 4, 3.4 * params.gap),
    )


# The four block positions around an intersection, a quarter turn apart, as grid steps from it.
_AROUND = ((0, 0), (-1, 0), (-1, -1), (0, -1))
# Which of them hold a block, for each shape at turn 0.
SHAPES = {
    "corner": (0,),
    "tee": (0, 1),
    "diagonal": (0, 2),
    "inner_corner": (0, 1, 2),
    "cross": (0, 1, 2, 3),
}
KIT_SHAPES = ("block", "street", *SHAPES)  # every shape a piece can have
# Every set of held positions: its shape and quarter turns, the fewest that give it.
_CROSSINGS = {
    frozenset((k + quarter) % 4 for k in held): (shape, quarter)
    for shape, held in SHAPES.items()
    for quarter in (3, 2, 1, 0)
}


def pieces(layout, params):
    """Every road piece of a layout, named by grid position. Streets run along x at turn 0.

    An intersection has the grid position of the block on its +x +z side; so does the street
    before a block, in x or in z.
    """
    pitch = params.block_size + params.street_width
    c, s = math.cos(math.radians(layout.angle)), math.sin(math.radians(layout.angle))
    blocks = set()
    for (x0, z0), _, (x1, z1), _ in layout.blocks:
        x, z = (x0 + x1) / 2, (z0 + z1) / 2
        blocks.add((round((x * c + z * s) / pitch - 0.5), round((z * c - x * s) / pitch - 0.5)))

    def piece(kind, shape, cell, offset, quarter):
        x, z = (cell[0] + offset[0]) * pitch, (cell[1] + offset[1]) * pitch
        center = (x * c - z * s, x * s + z * c)
        name = f"{kind}_{_num(cell[0])}_{_num(cell[1])}"
        return Piece(name, shape, center, layout.angle + 90 * quarter)

    along_x = {(i, j + step) for i, j in blocks for step in (0, 1)}
    along_z = {(i + step, j) for i, j in blocks for step in (0, 1)}
    crossings = {(i + step, j) for i, j in along_x for step in (0, 1)}
    found = [piece("block", "block", cell, (0.5, 0.5), 0) for cell in sorted(blocks)]
    found += [piece("street_x", "street", cell, (0.5, 0), 0) for cell in sorted(along_x)]
    found += [piece("street_z", "street", cell, (0, 0.5), 1) for cell in sorted(along_z)]
    for i, j in sorted(crossings):
        held = frozenset(k for k, (di, dj) in enumerate(_AROUND) if (i + di, j + dj) in blocks)
        shape, quarter = _CROSSINGS[held]
        found.append(piece("intersection", shape, (i, j), (0, 0), quarter))
    return tuple(found)
