"""Polygon basics: area, centroid, point in polygon, segment crossing, and the outline check."""

import math

from citylayout.model import LayoutError, parse_point


def signed_area(poly):
    """Shoelace area: positive when the points run counter-clockwise."""
    total = 0.0
    for (x0, z0), (x1, z1) in zip(poly, poly[1:] + poly[:1], strict=True):
        total += x0 * z1 - x1 * z0
    return total / 2


def area_centroid(poly):
    area = signed_area(poly)
    cx = cz = 0.0
    for (x0, z0), (x1, z1) in zip(poly, poly[1:] + poly[:1], strict=True):
        cross = x0 * z1 - x1 * z0
        cx += (x0 + x1) * cross
        cz += (z0 + z1) * cross
    return (cx / (6 * area), cz / (6 * area))


def point_in_polygon(point, poly):
    """Even-odd ray cast along +x."""
    px, pz = point
    inside = False
    for (x0, z0), (x1, z1) in zip(poly, poly[1:] + poly[:1], strict=True):
        if (z0 > pz) != (z1 > pz) and px < x0 + (pz - z0) * (x1 - x0) / (z1 - z0):
            inside = not inside
    return inside


def _orient(a, b, c):
    value = (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])
    return (value > 0) - (value < 0)


def _within_box(a, b, p):
    return min(a[0], b[0]) <= p[0] <= max(a[0], b[0]) and min(a[1], b[1]) <= p[1] <= max(a[1], b[1])


def segments_intersect(a, b, c, d):
    """True when segments ab and cd share any point, touching and overlapping included."""
    o1, o2, o3, o4 = _orient(a, b, c), _orient(a, b, d), _orient(c, d, a), _orient(c, d, b)
    if o1 != o2 and o3 != o4:
        return True
    return (
        (o1 == 0 and _within_box(a, b, c))
        or (o2 == 0 and _within_box(a, b, d))
        or (o3 == 0 and _within_box(c, d, a))
        or (o4 == 0 and _within_box(c, d, b))
    )


def has_self_crossing(poly):
    """Sweep along x: an edge is only tested against earlier edges whose x-range reaches it."""
    n = len(poly)
    edges = [(poly[i], poly[(i + 1) % n]) for i in range(n)]
    order = sorted(range(n), key=lambda i: min(edges[i][0][0], edges[i][1][0]))
    active = []
    for i in order:
        a, b = edges[i]
        left = min(a[0], b[0])
        active = [j for j in active if max(edges[j][0][0], edges[j][1][0]) >= left]
        for j in active:
            if (i - j) % n in (1, n - 1):
                continue  # neighbours share a corner by construction
            if segments_intersect(a, b, *edges[j]):
                return True
        active.append(i)
    return False


def tolerance(points):
    """How close counts as touching: 1e-9 of the largest coordinate, far above float noise."""
    return 1e-9 * max((abs(v) for point in points for v in point), default=0.0)


def _near(p, q, eps):
    return abs(p[0] - q[0]) <= eps and abs(p[1] - q[1]) <= eps


def parse_outline(outline):
    """Validate an outline and return it as a tuple of float points, closing point dropped.

    Points within `tolerance` of the one before, or of the first, count as that point: a sampled
    closed curve's last point lands a hair before or past its start.
    """
    raw = [parse_point(value, "outline point") for value in outline]
    eps = tolerance(raw)
    points = []
    for point in raw:
        if not points or not _near(point, points[-1], eps):
            points.append(point)
    if len(points) > 1 and _near(points[-1], points[0], eps):
        points.pop()
    poly = tuple(points)
    if len(poly) < 3:
        raise LayoutError(f"outline needs at least 3 distinct points, got {len(poly)}")
    if has_self_crossing(poly):  # first: a bow-tie's area is 0
        raise LayoutError("outline crosses itself")
    area = signed_area(poly)
    if area == 0:
        raise LayoutError("outline has no area")
    if not math.isfinite(area):
        raise LayoutError("outline is too large")
    return poly


def _cross(o, a, b):
    return (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0])


def convex_hull(points):
    """Monotone chain hull, counter-clockwise from the lowest-left point, no collinear points."""
    pts = sorted(set(points))
    lower, upper = [], []
    for p in pts:
        while len(lower) >= 2 and _cross(lower[-2], lower[-1], p) <= 0:
            lower.pop()
        lower.append(p)
    for p in reversed(pts):
        while len(upper) >= 2 and _cross(upper[-2], upper[-1], p) <= 0:
            upper.pop()
        upper.append(p)
    return tuple(lower[:-1] + upper[:-1])


def enclosing_rectangles(poly):
    """(area, angle) of the rectangle around the outline lined up with each hull side.

    The angle is in degrees, in [0, 90).
    """
    hull = convex_hull(poly)
    rectangles = []
    for (x0, z0), (x1, z1) in zip(hull, hull[1:] + hull[:1], strict=True):
        length = math.sqrt((x1 - x0) * (x1 - x0) + (z1 - z0) * (z1 - z0))
        ux, uz = (x1 - x0) / length, (z1 - z0) / length
        along = [x * ux + z * uz for x, z in hull]
        across = [z * ux - x * uz for x, z in hull]
        area = (max(along) - min(along)) * (max(across) - min(across))
        rectangles.append((area, wrap_angle(math.degrees(math.atan2(uz, ux)))))
    return tuple(rectangles)


def wrap_angle(degrees):
    """An angle in degrees as a grid angle in [0, 90). Blocks are square, so 90 is 0."""
    angle = degrees % 90
    return 0.0 if 90 - angle < 1e-9 else angle  # 89.999999999 is 0 turned by float noise


def grid_angle(poly):
    """The smallest enclosing rectangle's angle. On a tie, the smallest angle wins."""
    rectangles = enclosing_rectangles(poly)
    smallest = min(area for area, _ in rectangles)
    return min(angle for area, angle in rectangles if area <= smallest * (1 + 1e-9))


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
