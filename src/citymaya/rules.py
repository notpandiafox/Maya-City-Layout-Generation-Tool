"""The Maya side's pure rules. No maya imports, so CI tests them."""

import math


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


def ground_faces(blocks):
    """Points (x, 0, z), face sizes and vertex indices for one face per block, facing up.

    Block corners run counter-clockwise in (x, z), which is clockwise seen from above, so each
    face takes them in reverse.
    """
    points, counts, connects = [], [], []
    for block in blocks:
        start = len(points)
        points.extend((x, 0.0, z) for x, z in reversed(block))
        counts.append(len(block))
        connects.extend(range(start, start + len(block)))
    return points, counts, connects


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
