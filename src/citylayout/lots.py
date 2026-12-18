"""The street grid and its lots: which lots lie fully inside the outline."""

import math
from bisect import bisect_right

from citylayout.geometry import tolerance
from citylayout.model import LayoutError

MAX_GRID_CELLS = 100_000  # about 1 s of work: above it, stop instead of freezing Maya


def _x_range_in_band(a, b, z0, z1):
    """The x-range of edge ab's part inside the band z0 <= z <= z1, or None."""
    (ax, az), (bx, bz) = a, b
    if max(az, bz) < z0 or min(az, bz) > z1:
        return None
    if az == bz:
        return (min(ax, bx), max(ax, bx))
    t0, t1 = sorted(((z0 - az) / (bz - az), (z1 - az) / (bz - az)))
    x0, x1 = ax + (bx - ax) * max(t0, 0.0), ax + (bx - ax) * min(t1, 1.0)
    return (min(x0, x1), max(x0, x1))


def _num(k):
    """A grid index as id text: "m" for minus, since USD and Maya names can't hold "-"."""
    return f"m{-k}" if k < 0 else str(k)


def place_lots(outline, angle, params):
    """Blocks holding at least one lot, and (lot id, corners) for every lot fully inside.

    The grid is turned by `angle` degrees, with street center lines through the origin. Corners
    are counter-clockwise in world space. A lot the outline comes within `tolerance` of counts
    as outside, so touching never depends on rounding.
    """
    c, s = math.cos(math.radians(angle)), math.sin(math.radians(angle))
    local = [(x * c + z * s, -x * s + z * c) for x, z in outline]
    edges = list(zip(local, local[1:] + local[:1], strict=True))
    eps = tolerance(outline)
    n = params.lots_per_side
    pitch = params.block_size + params.street_width
    size = params.block_size / n
    half = params.street_width / 2

    def quad(x0, z0, width):
        square = ((x0, z0), (x0 + width, z0), (x0 + width, z0 + width), (x0, z0 + width))
        return tuple((x * c - z * s, x * s + z * c) for x, z in square)

    def block_range(values):
        return range(
            math.floor((min(values) - half) / pitch), math.floor((max(values) - half) / pitch) + 1
        )

    xs, zs = [x for x, _ in local], [z for _, z in local]
    # Counted as floats before any loop, so a huge outline gives inf and still stops here.
    cells = ((max(xs) - min(xs)) / pitch + 2) * ((max(zs) - min(zs)) / pitch + 2) * n * n
    if not cells <= MAX_GRID_CELLS:
        raise LayoutError(
            f"the grid needs about {cells:.0f} lots, over the limit of {MAX_GRID_CELLS}; "
            "raise block_size or shrink the outline"
        )
    columns = block_range(xs)
    lots, blocks = [], {}
    for j in block_range(zs):
        for b in range(n):
            z0 = j * pitch + half + b * size
            z1 = z0 + size
            # Step 1: x-ranges where an edge comes within eps of this row. A lot there is cut.
            blocked = [r for edge in edges if (r := _x_range_in_band(*edge, z0 - eps, z1 + eps))]
            # Step 2: an uncut lot is wholly inside or outside; its center decides (even-odd).
            mid = (z0 + z1) / 2
            crossings = sorted(
                ax + (mid - az) * (bx - ax) / (bz - az)
                for (ax, az), (bx, bz) in edges
                if (az > mid) != (bz > mid)
            )
            for i in columns:
                for a in range(n):
                    x0 = i * pitch + half + a * size
                    x1 = x0 + size
                    if any(lo <= x1 + eps and hi >= x0 - eps for lo, hi in blocked):
                        continue
                    if (len(crossings) - bisect_right(crossings, (x0 + x1) / 2)) % 2 == 0:
                        continue
                    lots.append((f"lot_{_num(i)}_{_num(j)}_{a}_{b}", quad(x0, z0, size)))
                    if (j, i) not in blocks:
                        blocks[(j, i)] = quad(i * pitch + half, j * pitch + half, params.block_size)
    return tuple(blocks[key] for key in sorted(blocks)), tuple(lots)
