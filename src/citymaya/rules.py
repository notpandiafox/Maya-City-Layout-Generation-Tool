"""The Maya side's pure rules. No maya imports, so CI tests them."""

import math
import re

from citylayout.geometry import point_in_polygon


class CityError(Exception):
    """An action the tool refuses. The message says why, for the artist."""


def sample_params(start, end, count=200):
    """`count` curve parameters spread over [start, end): a closed curve's start isn't repeated."""
    return [start + (end - start) * k / count for k in range(count)]


def box_transform(box):
    """Translate, rotate and scale that put a unit cube, centered at the origin, on a box.

    Maya's +rotateY turns +X toward -Z, the generator's angle +X toward +Z: rotateY is -angle.
    """
    x, z = box.center
    return (x, box.height / 2, z), (0.0, -box.angle, 0.0), (box.width, box.height, box.depth)


def paint_grid(outline, block_size):
    """The paint ground's grid over the outline's bounding box: origin, cell, columns, rows.

    A vertex every block_size / 4, the first at the box's lowest x and z.
    """
    xs, zs = [x for x, _ in outline], [z for _, z in outline]
    cell = block_size / 4
    columns = math.ceil((max(xs) - min(xs)) / cell) + 1
    rows = math.ceil((max(zs) - min(zs)) / cell) + 1
    return (min(xs), min(zs)), cell, columns, rows


def paint_plane(origin, cell, columns, rows):
    """Points (x, 0, z), face sizes and vertex indices of the paint ground, facing up.

    Vertex r * columns + c is at origin + (c, r) * cell: rows run along z, like PaintedMap's.
    """
    x0, z0 = origin
    points = [(x0 + c * cell, 0.0, z0 + r * cell) for r in range(rows) for c in range(columns)]
    counts, connects = [], []
    for r in range(rows - 1):
        for c in range(columns - 1):
            v = r * columns + c
            counts.append(4)
            connects += [v, v + columns, v + columns + 1, v + 1]  # clockwise in (x, z): up
    return points, counts, connects


def paint_value(color):
    """A painted vertex's map value: mid grey 0, white +1, black -1, unpainted (None) 0.

    Brightness is the mean of red, green and blue; brighter than white counts as white.
    """
    if color is None:
        return 0.0
    return max(-1.0, min(1.0, (color[0] + color[1] + color[2]) / 1.5 - 1.0))


def sample_image(pixels, width, height, columns, rows):
    """Map values of an image laid over a map grid, row by row along z like PaintedMap's.

    `pixels` are RGBA bytes as Maya's MImage gives them, bottom row first. The image's top is
    -Z and its left -X; each grid vertex takes the nearest pixel.
    """
    values = []
    for r in range(rows):
        down = round(r * (height - 1) / max(rows - 1, 1))  # pixel rows from the top
        for c in range(columns):
            i = 4 * ((height - 1 - down) * width + round(c * (width - 1) / max(columns - 1, 1)))
            values.append(paint_value((pixels[i] / 255, pixels[i + 1] / 255, pixels[i + 2] / 255)))
    return values


def combine_map(paint, image):
    """Paint plus image, vertex by vertex, clamped to [-1, 1]. Either may be empty (absent)."""
    if not paint or not image:
        return list(paint or image)
    return [max(-1.0, min(1.0, p + i)) for p, i in zip(paint, image, strict=True)]


def asset_conversion(meters_per_unit, up_axis):
    """The scale and X turn that show a USD asset at true size, standing on Y, in Maya.

    mayaUSD shows a stage unit as a Maya centimeter whatever the asset says, so the scale is
    the asset's meters per unit over a centimeter's. A Z-up asset turns -90 about X.
    """
    return meters_per_unit / 0.01, -90.0 if up_axis == "Z" else 0.0


_LOT_ID = re.compile(r"lot_(m?\d+)_(m?\d+)_(\d+)_(\d+)")


def lot_numbers(lot_id):
    """(block i, block j, lot a, lot b) from a generator lot id, lot_<i>_<j>_<a>_<b>, where an
    "m" stands for a minus."""
    match = _LOT_ID.fullmatch(lot_id)
    if not match:
        raise CityError(f"{lot_id} isn't a lot id (lot_<i>_<j>_<a>_<b>)")
    return tuple(-int(n[1:]) if n[0] == "m" else int(n) for n in match.groups())


def lot_rectangle(lot_ids, layout):
    """The smallest rectangle of lots holding `lot_ids`, for one building across them.

    Returns its lots in the layout (sorted; lots inside it with no box count, lots the outline
    cut off don't), its center (x, z), and its width and depth along the grid. Refuses a lot not
    in the layout, and lots in two blocks, naming the street between them.
    """
    by_id = {lot.id: lot for lot in layout.lots}
    for lot_id in lot_ids:
        if lot_id not in by_id:
            raise CityError(f"{lot_id} isn't a lot of the city now")
    numbers = {lot_id: lot_numbers(lot_id) for lot_id in by_id}
    blocks = sorted({numbers[lot_id][:2] for lot_id in lot_ids})
    if len(blocks) > 1:
        raise CityError(
            f"one building stays in one block, but these lots are across the street between "
            f"blocks {blocks[0]} and {blocks[1]}: use Place for a building across a street"
        )
    picked = [numbers[lot_id][2:] for lot_id in lot_ids]
    (a0, a1), (b0, b1) = ((min(v), max(v)) for v in zip(*picked, strict=True))
    lots = sorted(
        lot_id
        for lot_id, (i, j, a, b) in numbers.items()
        if (i, j) == blocks[0] and a0 <= a <= a1 and b0 <= b <= b1
    )
    return (tuple(lots), *_span([by_id[lot_id] for lot_id in lots], layout.angle))


def _span(lots, angle):
    """The center (x, z) of the rectangle `lots` fill on a grid turned by `angle`, and its width
    and depth along the grid."""
    c, s = math.cos(math.radians(angle)), math.sin(math.radians(angle))
    corners = [corner for lot in lots for corner in lot.corners]
    along = [x * c + z * s for x, z in corners]  # the grid's own x and z
    across = [z * c - x * s for x, z in corners]
    u, v = (min(along) + max(along)) / 2, (min(across) + max(across)) / 2
    return (u * c - v * s, u * s + v * c), max(along) - min(along), max(across) - min(across)


def lot_frame(lot_ids, layout):
    """The frame a placement on `lot_ids` stands on: its lot rectangle's center, and the grid
    angle, as (x, z, angle)."""
    lots = [lot for lot in layout.lots if lot.id in lot_ids]
    return (*_span(lots, layout.angle)[0], layout.angle)


def world_yaw(name, matrix):
    """The rotateY of a node from its world matrix, 16 values row by row. Refuses any tilt, scale
    or shear left over, whatever it came from: a footprint can't show it (spec req 13)."""
    turn = math.degrees(math.atan2(-matrix[2], matrix[0]))
    c, s = math.cos(math.radians(turn)), math.sin(math.radians(turn))
    axes = (*matrix[0:3], *matrix[4:7], *matrix[8:11])
    upright = (c, 0.0, -s, 0.0, 1.0, 0.0, s, 0.0, c)
    if any(abs(a - u) > 1e-5 for a, u in zip(axes, upright, strict=True)):  # 1 mm in 100 m
        raise CityError(
            f"{name} is tilted, scaled or sheared (by itself, a parent, its rotate axis or its "
            "offset matrix), and assets only move and turn on the ground: undo that edit"
        )
    return turn


def lost_lots(placed, lot_ids):
    """(name, its lots not in `lot_ids`) for each (name, lots) in `placed` missing any (spec
    req 16)."""
    lost = [(name, [i for i in lots if i not in lot_ids]) for name, lots in placed]
    return [(name, missing) for name, missing in lost if missing]


def fit_warnings(name, size, target, tolerance, against):
    """A warning for each of width, depth and height in `size` that differs from `target`'s by
    more than `tolerance` of it; `against` names what each target is (spec req 14)."""
    warnings = []
    for dimension, value, wanted, what in zip(
        ("width", "depth", "height"), size, target, against, strict=True
    ):
        off = abs(value - wanted) / wanted
        if off > tolerance:
            warnings.append(
                f"{name}'s {dimension} {value:.2f} is {off:.0%} off {what}'s {wanted:.2f} "
                f"(fit_tolerance {tolerance:.0%})"
            )
    return warnings


def road_fit_warnings(shape, name, size, wanted):
    """A warning when a road shape's asset is over 1% off the generated shape's (length, width)."""
    if all(abs(a - b) <= 0.01 * b for a, b in zip(size, wanted, strict=True)):
        return []
    return [
        f"{name} is {size[0]:.2f} x {size[1]:.2f}, but the generated {shape} is {wanted[0]:.2f} x "
        f"{wanted[1]:.2f}: it leaves a gap or an overlap"
    ]


def _side(o, u, v):
    """Which side of the line o to u the point v is: positive left, negative right, 0 on it."""
    return (u[0] - o[0]) * (v[1] - o[1]) - (u[1] - o[1]) * (v[0] - o[0])


def _crosses(a, b, p, q):
    """Whether segments ab and pq cross, each one's ends strictly either side of the other."""
    return _side(a, b, p) * _side(a, b, q) < 0 and _side(p, q, a) * _side(p, q, b) < 0


def _strictly_inside(point, corners):
    turns = [_side(a, b, point) for a, b in zip(corners, corners[1:] + corners[:1], strict=True)]
    return all(t > 0 for t in turns) or all(t < 0 for t in turns)


def leaves(corners, polygon):
    """Whether a convex footprint reaches outside `polygon` (spec req 15). Flush with its edge is
    inside.

    The footprint is drawn in by a millionth first, so rounding can't push a flush corner out. A
    polygon can also cut in between the footprint's corners, so its edges are checked too.
    """
    x, z = sum(x for x, _ in corners) / 4, sum(z for _, z in corners) / 4
    corners = [(a + (x - a) * 1e-6, b + (z - b) * 1e-6) for a, b in corners]
    xs, zs = [x for x, _ in corners], [z for _, z in corners]
    sides = list(zip(corners, corners[1:] + corners[:1], strict=True))
    for p, q in zip(polygon, list(polygon[1:]) + [polygon[0]], strict=True):
        if max(p[0], q[0]) < min(xs) or min(p[0], q[0]) > max(xs):
            continue  # a polygon edge clear of the footprint's box can't meet it
        if max(p[1], q[1]) < min(zs) or min(p[1], q[1]) > max(zs):
            continue
        if _strictly_inside(p, corners) or any(_crosses(a, b, p, q) for a, b in sides):
            return True
    return not all(point_in_polygon(c, polygon) for c in corners)
