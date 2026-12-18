"""The generator's data: its parameters, inputs and the layout it returns."""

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
