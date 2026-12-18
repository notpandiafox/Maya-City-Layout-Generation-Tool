"""The generator's data: its parameters, inputs and the layout it returns."""

import math
from dataclasses import dataclass

Point = tuple[float, float]
Quad = tuple[Point, Point, Point, Point]


class LayoutError(ValueError):
    """Bad input to generate(). The message says what is wrong."""


@dataclass(frozen=True)
class Params:
    block_size: float = 20.0
    street_width: float = 6.0
    lots_per_side: int = 2
    gap: float = 1.0
    min_height: float = 3.0
    max_height: float = 60.0
    falloff_radius: float = 80.0
    min_density: float = 0.35
    height_jitter: float = 0.2
    seed: int = 0


@dataclass(frozen=True)
class PaintedMap:
    origin: Point
    cell_size: float
    values: tuple[tuple[float, ...], ...]


@dataclass(frozen=True)
class Lot:
    id: str
    corners: Quad
    influence: float


@dataclass(frozen=True)
class Box:
    lot_id: str
    center: Point
    width: float
    depth: float
    angle: float
    height: float


@dataclass(frozen=True)
class Layout:
    angle: float
    blocks: tuple[Quad, ...]
    lots: tuple[Lot, ...]
    boxes: tuple[Box, ...]


def parse_point(value, what):
    """(x, z) as floats; LayoutError naming `what` if it isn't a finite pair."""
    try:
        x, z = value
        point = (float(x), float(z))
    except (TypeError, ValueError):
        raise LayoutError(f"{what} {value!r} must be a pair (x, z) of numbers") from None
    if not (math.isfinite(point[0]) and math.isfinite(point[1])):
        raise LayoutError(f"{what} {point} is not finite")
    return point


def check_params(params):
    """Raise LayoutError naming the first parameter that is out of range."""

    def bad(name, rule):
        raise LayoutError(f"{name} must be {rule}, got {getattr(params, name)}")

    for name in ("block_size", "street_width", "falloff_radius", "min_height"):
        if not 0 < getattr(params, name) < math.inf:  # also rejects nan
            bad(name, "a finite number above 0")
    if not params.min_height <= params.max_height < math.inf:
        bad("max_height", f"finite and at least min_height ({params.min_height})")
    if not isinstance(params.lots_per_side, int) or params.lots_per_side < 1:
        bad("lots_per_side", "a whole number, at least 1")
    half_lot = params.block_size / params.lots_per_side / 2
    if not 0 <= params.gap < half_lot:
        bad("gap", f"at least 0 and under half a lot ({half_lot})")
    for name in ("min_density", "height_jitter"):
        if not 0 <= getattr(params, name) <= 1:
            bad(name, "between 0 and 1")
    if not isinstance(params.seed, int):  # 0 and 0.0 would hash to different cities
        bad("seed", "a whole number")


def parse_angle(value):
    """A given grid angle as a float; LayoutError if it isn't a finite number."""
    try:
        angle = float(value)
    except (TypeError, ValueError):
        raise LayoutError(f"angle {value!r} must be a number") from None
    if not math.isfinite(angle):
        raise LayoutError(f"angle {angle} is not finite")
    return angle


def check_map(painted_map):
    """Raise LayoutError for a bad origin or cell size, ragged rows, or a value outside -1 to 1."""
    parse_point(painted_map.origin, "map origin")
    if not 0 < painted_map.cell_size < math.inf:
        raise LayoutError(f"cell_size must be a finite number above 0, got {painted_map.cell_size}")
    rows = painted_map.values
    for r, row in enumerate(rows):
        if len(row) != len(rows[0]):
            raise LayoutError(f"map row {r} has {len(row)} values, row 0 has {len(rows[0])}")
        for c, value in enumerate(row):
            if not -1 <= value <= 1:
                raise LayoutError(f"map value {value} at row {r}, column {c} is outside -1 to 1")
