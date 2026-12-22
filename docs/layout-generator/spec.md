# Spec: layout generator

> Derived from [docs/intent.md](../intent.md). Covers the pure Python
> generator only: outline, centers and painted map in; blocks, lots and boxes
> out. Reading the Maya scene, live update, placing assets, USD and the C++
> node each get their own spec. **Draft 1, approved: the suggested defaults are confirmed.**

## Overview

`generate()` is a pure Python function. It takes the city outline, the
center points and an optional painted map, and returns the city layout:
blocks, lots, and one recommended placeholder box per built lot. It imports
nothing from Maya, so it runs and is tested in plain Python. Later the C++
node computes the same layout inside Maya, and this generator is the
reference its tests compare against.

## Definitions

- **Ground plane:** Maya is Y-up, so the city lies on X/Z. A **point** is
  `(x, z)` in scene units.
- **Outline:** a closed polygon, the points in order, the last joining the
  first. The Maya tool makes it by sampling the drawn curve.
- **Center:** a point that pulls height and density toward it.
- **Painted map:** a grid of values from -1 to 1 laid on the ground. Positive
  raises height and density, negative lowers them. The Maya tool fills it from
  vertex colors or a texture. Outside the grid the value is 0.
- **Grid frame:** the street grid's direction. Its angle is the direction of
  the sides of the smallest rectangle that encloses the outline, taken modulo
  90°, so it's in `[0°, 90°)`. Blocks are square, so either side gives the same
  grid. Grid lines pass through the world origin, so a grid line doesn't move
  when the curve grows. A caller can pass the angle instead (`angle=`): the Maya
  tool stores it when the city is created, so curve edits don't turn the grid.
- **Block:** one square of the grid with streets around it.
- **Lot:** a block split into `lots_per_side × lots_per_side` squares. A lot
  exists only if it lies entirely inside the outline.
- **Lot id:** a name built from the lot's grid position, such as
  `lot_12_m3_0_1` (`m` for minus). It stays the same between runs, so placed
  assets and USD prims can refer to it. It holds only letters, digits and `_`,
  so it is a valid USD prim name and Maya node name.
- **Influence:** a number from 0 to 1 for each lot. It's high near a center
  or where the map is painted up.
- **Box:** the placeholder on a lot. It's a recommendation, not a building.

## Functional requirements

### Lots
1. Lay the grid frame over the outline. The pitch is `block_size + street_width`.
2. Split every block into lots.
3. Keep a lot only if all four corners are inside the outline and the outline
   stays more than a tolerance away from it: `1e-9 ×` the outline's largest
   coordinate. A lot the outline touches counts as outside. The tolerance makes
   "touching" independent of rounding, so turning the outline, drawing it the
   other way round, or the C++ node's own rounding can't change which lots exist.

### Influence
For a lot centered at `p`:
- `falloff = 1 - smoothstep(d / falloff_radius)`, where `d` is the distance
  from `p` to the nearest center. It's 1 at a center and 0 at the radius and
  beyond.
- `influence = clamp(falloff + map(p), 0, 1)`.
- With no centers, the outline's area centroid is the only center.

### Boxes
- Each lot gets its own random numbers from a hash of `(seed, lot id)`. No
  random numbers are shared between lots.
- A lot gets a box with probability
  `min_density + (1 - min_density) * influence`. Otherwise it stays empty, and
  the artist can still place an asset there.
- Height: `lerp(min_height, max_height, influence)`, times
  `1 + height_jitter * u` with `u` between -1 and 1, clamped to
  `[min_height, max_height]`.
- Footprint: the lot shrunk by `gap` on every side, turned to the grid angle.

### Bad input
`generate()` raises `LayoutError` with a message saying what's wrong when:
- the outline has fewer than 3 points, crosses itself, or has no area
  (points closer than the tolerance count as one point, so the closing
  point may repeat the first one or land a hair before or past it),
- a parameter is out of range (sizes and radius must be above 0,
  `lots_per_side` at least 1, `gap` smaller than half a lot,
  `min_height ≤ max_height`, `min_density` and `height_jitter` between 0 and 1),
- a map value is outside -1 to 1,
- a given `angle` is not a finite number,
- the outline is so large its area overflows, or the grid over it would need
  more than 100,000 lot cells (about 1 s of work; above it the artist raises
  `block_size` instead of waiting on a frozen Maya).

Centers outside the outline are allowed. An outline too small for any lot
returns an empty layout, not an error. The Maya tool tells the artist.

## Interfaces

```python
Point = tuple[float, float]

@dataclass(frozen=True)
class Params:                     # suggested defaults, in scene units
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
    origin: Point                 # world position of values[0][0]
    cell_size: float
    values: tuple[tuple[float, ...], ...]   # rows along z, read with bilinear interpolation

@dataclass(frozen=True)
class Lot:
    id: str
    corners: tuple[Point, Point, Point, Point]
    influence: float

@dataclass(frozen=True)
class Box:
    lot_id: str
    center: Point
    width: float
    depth: float
    angle: float                  # degrees, the grid angle
    height: float

@dataclass(frozen=True)
class Layout:
    angle: float
    blocks: tuple[tuple[Point, Point, Point, Point], ...]
    lots: tuple[Lot, ...]         # every lot inside the outline, built or empty
    boxes: tuple[Box, ...]

class LayoutError(ValueError): ...

def generate(outline: Sequence[Point], centers: Sequence[Point],
             params: Params = Params(), painted_map: PaintedMap | None = None,
             angle: float | None = None) -> Layout
# angle: None picks the smallest enclosing rectangle's angle. A number is used
# instead, wrapped into [0, 90) the same way.
```

## Non-functional requirements

- **Pure:** standard library only, no Maya import. Runs in Maya 2027's Python
  3.13 and in plain Python 3.13+.
- **Deterministic:** the same inputs always give an identical `Layout`.
- **Stable:** a lot's box depends only on its own id, the seed and its
  influence. Changing a center or the map changes only the lots whose
  influence changed.
- **Speed (suggested default):** a city of 500 lots generates in under 50 ms
  in `mayapy`. That leaves room for Maya to redraw about 10 times a second
  during live update, which is how this spec turns "smooth and natural" into
  a number.

## What the C++ node copies

The C++ node must give the same lots and boxes as this generator.
`tests/golden/layout.json` is the shared check: one fixed city, with the same
lot ids and box ids in the same order, and every number within `1e-9`. To get
there the node copies the arithmetic, not just the formulas:

- Plain `+ - * /` and `sqrt`, in the order the Python code writes them. No
  `std::hypot` and no compensated sums: Python's `sum`, `math.dist` and
  `math.hypot` round differently, so the generator doesn't use them (a test
  checks this).
- Degrees to radians as `x * (pi / 180)`, radians to degrees as
  `x * (180 / pi)`.
- The grid angle wrapped into `[0, 90)` the way Python's `%` does it:
  `r = fmod(a, 90.0); if (r < 0) r += 90.0; else if (r == 0) r = 0.0;`.
  Plain `fmod` keeps negative angles negative, and gives `-0.0` for `-90`
  where Python gives `0.0`.
- Floating-point contraction off (`-ffp-contract=off`, no `/fp:fast`), so
  `a * b + c` isn't fused into one rounding.
- The random numbers exactly as `rng.py` makes them: FNV-1a 64 of the UTF-8
  text `"{seed}:{lot id}"` seeds SplitMix64, and each draw is
  `(x >> 11) * 2^-53`. Draw 1 decides the box, draw 2 is the height jitter.

`cos`, `sin` and `atan2` come from the platform's math library and can differ
in the last digit. The tolerance in Lots rule 3 keeps that from changing which
lots exist.

## Acceptance criteria

- Every box footprint lies inside the outline, for a square, an L-shaped
  (concave) outline and a rotated rectangle.
- Every box lies inside its block: no box sits on a street, and no two boxes
  overlap.
- Every height is within `[min_height, max_height]`.
- With `height_jitter = 0` and `min_density = 1`, height never goes up as the
  distance to the nearest center grows.
- With `min_density = 0` and no map, no box is beyond `falloff_radius` of a
  center.
- A lot painted +1 gets `max_height` (with jitter 0). A lot at a center
  painted -1 gets `min_height`.
- **Stability:** moving one center changes no box whose distance to that
  center, old and new position, is more than `falloff_radius`.
- **Grid direction:** rotating the outline and centers around the world origin
  rotates the whole layout the same way.
- Lot ids are unique, and the same between runs.
- Passing the angle `generate()` chose gives the same layout. With a fixed
  angle, editing the outline away from a lot leaves its id and corners as
  they were.
- The same inputs twice give equal layouts. A different seed gives a different one.
- No centers gives the same layout as one center at the area centroid.
- Each bad input in "Bad input" raises `LayoutError`.
- Importing the generator doesn't import any `maya` module.
- The speed target is met on a 500-lot city, measured in `mayapy`.

## Resolved open questions

| Question | Decision |
|---|---|
| What the curve means | Closed outline. The city fills the inside |
| Streets | Straight grid, lined up with the outline. Bending streets later |
| Far boxes when a center moves | Stay exactly the same (per-lot randomness) |
| Painted map with centers | Both count: the map adds to the centers' falloff |
| Speed | "Smooth and natural", measured as the 50 ms target above |
| Who checks the C++ node | This generator is its reference |

## Out of scope

Reading the Maya scene, live update, placing assets, locks and warnings, USD
export, road meshes, bending streets and the C++ node. Each comes in its own
spec.

## Flagged concerns

- **The grid can turn.** A small curve edit can change which rectangle is the
  smallest enclosing one (for example on a nearly round outline), which turns
  the whole grid and changes every lot. Passing a stored `angle` avoids it.
- **Empty band at the edge.** Lots must lie fully inside, so a strip along the
  curve stays empty. Smaller edge lots could fill it later.
- **Absolute sizes.** The suggested defaults assume an outline a few hundred
  units across. A tiny curve gives an empty layout until the artist lowers
  `block_size`.
