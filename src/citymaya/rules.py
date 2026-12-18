"""The Maya side's pure rules. No maya imports, so CI tests them."""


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
