"""How strongly each lot is pulled toward the city center: falloff and the painted map."""


def _lerp(a, b, t):
    return a + (b - a) * t


def sample_map(painted_map, point):
    """Bilinear value of the map at a world point, 0 outside its grid."""
    rows = painted_map.values
    if not rows:
        return 0.0
    u = (point[0] - painted_map.origin[0]) / painted_map.cell_size
    v = (point[1] - painted_map.origin[1]) / painted_map.cell_size
    if not (0 <= u <= len(rows[0]) - 1 and 0 <= v <= len(rows) - 1):
        return 0.0
    c0, r0 = int(u), int(v)
    c1, r1 = min(c0 + 1, len(rows[0]) - 1), min(r0 + 1, len(rows) - 1)
    top = _lerp(rows[r0][c0], rows[r0][c1], u - c0)
    bottom = _lerp(rows[r1][c0], rows[r1][c1], u - c0)
    return _lerp(top, bottom, v - r0)
