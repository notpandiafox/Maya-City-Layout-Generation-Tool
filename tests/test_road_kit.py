import math
from collections import Counter
from dataclasses import replace

import pytest
from helpers import rotate

from citylayout import Layout, LayoutError, Params, generate
from citylayout.road_kit import COLORS, kit
from citylayout.roads import RoadParams, pieces

P, R = Params(), RoadParams()
ZERO = RoadParams(0.0, 0.0, 0.0, 0.0, 0.0)
CASES = {
    "defaults": (P, R),
    "square corners": (P, replace(R, corner_radius=0.0)),
    "corner as wide as the sidewalk": (P, replace(R, corner_radius=1.0)),
    "corner inside the sidewalk": (P, replace(R, corner_radius=0.5)),
    "sidewalk past the painted lines": (P, replace(R, sidewalk_width=5.0, corner_radius=0.5)),
    "no sidewalk": (P, replace(R, sidewalk_width=0.0)),
    "no gutter": (P, replace(R, gutter_width=0.0)),
    "no curb": (P, replace(R, curb_height=0.0)),
    "flat road": (P, replace(R, crown_height=0.0)),
    "all zero": (P, ZERO),
    "all too big": (replace(P, gap=4.0), RoadParams(1e6, 5.0, 1e6, 1e6, 1e6)),
    "tiny grid": (replace(P, block_size=0.02, street_width=0.006, gap=0.001), R),
    "short block, wide street": (replace(P, block_size=6.0, street_width=20.0), R),
}
each_case = pytest.mark.parametrize(("params", "roads"), CASES.values(), ids=CASES)


def _faces(mesh):
    """(part, corner points) of each face."""
    assert len(mesh.counts) == len(mesh.parts) and sum(mesh.counts) == len(mesh.connects)
    start = 0
    for part, count in zip(mesh.parts, mesh.counts, strict=True):
        yield part, [mesh.points[k] for k in mesh.connects[start : start + count]]
        start += count


def _normal(face):
    """The face's normal, as long as twice its area (Newell's method)."""
    total = [0.0, 0.0, 0.0]
    for a, b in zip(face, face[1:] + face[:1], strict=True):
        for k in range(3):
            u, v = (k + 1) % 3, (k + 2) % 3
            total[k] += (a[u] - b[u]) * (a[v] + b[v])
    return total


def _open_edges(mesh):
    """Edges with one face. Fails if an edge has more, or two faces run along it the same way."""
    edges = Counter()
    for _, face in _faces(mesh):
        edges.update(zip(face, face[1:] + face[:1], strict=True))
    assert set(edges.values()) == {1}
    return [(a, b) for a, b in edges if (b, a) not in edges]


@each_case
def test_no_point_is_above_the_sidewalk(params, roads):
    for mesh in kit(params, roads).values():
        assert mesh.points and max(y for _, y, _ in mesh.points) <= 0


@each_case
def test_faces_have_area_and_face_up_or_toward_the_road(params, roads):
    tiny = 1e-6 * params.block_size * params.street_width / 1000
    for shape, mesh in kit(params, roads).items():
        assert mesh.parts
        assert len(set(mesh.points)) == len(mesh.points)
        for part, face in _faces(mesh):
            assert part in COLORS
            x, y, z = _normal(face)
            if part == "curb":
                middle = [sum(p[k] for p in face) / len(face) for k in (0, 2)]
                assert shape == "block" and y == pytest.approx(0.0, abs=1e-12)
                assert x * middle[0] + z * middle[1] > 0  # away from the block
            else:
                assert y > tiny


@pytest.mark.parametrize("gutter", [0.0, 0.3])
def test_the_street_is_crowned_between_flat_gutters(gutter):
    street = kit(P, replace(R, gutter_width=gutter))["street"]
    height = {round(z, 9): y for _, y, z in street.points}
    edge = 3.0 - gutter
    assert min(height) == -3.0 and max(height) == 3.0
    assert height[0.0] == pytest.approx(-0.05)  # crown_height above the gutter
    for z, y in height.items():
        assert y == pytest.approx(-0.15 + 0.1 * max(0.0, 1 - (z / edge) ** 2))
    across = [height[z] for z in sorted(height)]
    assert across == across[::-1]
    for part, face in _faces(street):
        assert part == ("gutter" if min(abs(p[2]) for p in face) > edge - 1e-9 else "road")
    assert ("gutter" in street.parts) == (gutter > 0)


@each_case
def test_the_street_has_no_holes(params, roads):
    street = kit(params, roads)["street"]
    end, side = (max(p[k] for p in street.points) for k in (0, 2))
    assert side == params.street_width / 2
    assert params.block_size * 0.2 * (1 - 1e-9) <= 2 * end < params.block_size
    for a, b in _open_edges(street):
        assert abs(a[0]) == abs(b[0]) == end or abs(a[2]) == abs(b[2]) == side


@each_case
def test_the_block_is_closed_down_to_the_gutter(params, roads):
    block = kit(params, roads)["block"]
    half = params.block_size / 2
    assert max(p[0] for p in block.points) == max(p[2] for p in block.points) == half
    edges = _open_edges(block)
    assert edges and all(y == -roads.curb_height for edge in edges for _, y, _ in edge)


def test_the_block_by_hand():
    parts = Counter()
    for part, face in _faces(kit(P, replace(R, corner_radius=0.0))["block"]):
        parts[part] += math.hypot(*_normal(face)) / 2
    assert parts == pytest.approx({"ground": 18.0**2, "sidewalk": 20.0**2 - 18.0**2, "curb": 12.0})


def test_the_blocks_side_has_a_point_at_each_line_across_the_street():
    side = {round(10 - z, 9) for x, y, z in kit(P, R)["block"].points if x == 10 and y < 0 < z}
    assert side == {1.5, 3.5, 4.0, 4.3}  # rounding, crosswalk, space, stop line


def test_the_corners_are_round():
    points = kit(P, R)["block"].points
    corner = [p for p in points if p[0] >= 8.5 - 1e-9 and p[2] >= 8.5 - 1e-9]
    outer = [math.hypot(x - 8.5, z - 8.5) for x, y, z in corner if y < 0]
    assert len(outer) >= 7 and outer == pytest.approx([1.5] * len(outer))
    inner = [math.hypot(x - 8.5, z - 8.5) for x, y, z in corner if y == 0]
    assert Counter(round(d, 6) for d in inner) == {1.5: len(outer), 0.5: len(outer)}


@pytest.mark.parametrize("gap", [0.0, 0.01, 0.5, 1.0, 2.0, 4.9])
@pytest.mark.parametrize("radius", [0.0, 0.5, 1.5, 1e6])
def test_no_box_stands_past_the_curb(gap, radius):
    params = replace(P, gap=gap, min_density=1.0)
    layout = generate(((0.0, 0.0), (26.0, 0.0), (26.0, 26.0), (0.0, 26.0)), (), params)
    curbs = [
        f
        for part, f in _faces(kit(params, RoadParams(corner_radius=radius))["block"])
        if part == "curb"
    ]
    assert len(layout.boxes) == 4 and curbs
    for box in layout.boxes:
        for sx, sz in ((1, 1), (-1, 1), (-1, -1), (1, -1)):
            x = box.center[0] + sx * box.width / 2 - 13.0  # from the block's middle
            z = box.center[1] + sz * box.depth / 2 - 13.0
            for face in curbs:
                nx, _, nz = _normal(face)
                assert (x - face[0][0]) * nx + (z - face[0][2]) * nz <= 1e-9


@each_case
def test_a_street_and_its_blocks_have_the_same_points_where_they_touch(params, roads):
    size, pitch = params.block_size, params.block_size + params.street_width
    square = ((0.0, 0.0), (size, 0.0), (size, size), (0.0, size))
    blocks = tuple(
        tuple((x + pitch / 2 - size / 2, z + j * pitch + pitch / 2 - size / 2) for x, z in square)
        for j in (-1, 0)
    )
    shapes, digits = kit(params, roads), 9
    placed = {}
    for piece in pieces(Layout(0.0, blocks, (), ()), params):
        if piece.shape in shapes:
            points = shapes[piece.shape].points
            flat = rotate(tuple((x, z) for x, _, z in points), piece.turn)
            placed[piece.name] = {
                (
                    round(x + piece.center[0], digits),
                    round(y, digits),
                    round(z + piece.center[1], digits),
                )
                for (x, z), (_, y, _) in zip(flat, points, strict=True)
            }
    street = placed["street_x_0_0"]
    ends = min(x for x, _, _ in street), max(x for x, _, _ in street)
    bottom = -round(roads.curb_height, digits)
    for name, side in (("block_0_0", 1), ("block_0_m1", -1)):
        edge = round(side * params.street_width / 2, digits)
        touching = {p for p in street if p[2] == edge}
        assert len(touching) == 2
        assert touching == {
            p for p in placed[name] if p[1:] == (bottom, edge) and ends[0] <= p[0] <= ends[1]
        }


def test_too_big_settings_give_the_cut_ones_and_bad_ones_are_refused():
    big = replace(R, sidewalk_width=1e6, gutter_width=1e6)
    assert kit(P, big) == kit(P, replace(R, sidewalk_width=5.0, gutter_width=1.5))
    with pytest.raises(LayoutError, match="^curb_height must be"):
        kit(P, replace(R, curb_height=-1.0))


def test_the_part_colors():
    assert set(COLORS) == {"road", "gutter", "line", "curb", "sidewalk", "ground"}
    assert all(len(color) == 3 and all(0 <= v <= 1 for v in color) for color in COLORS.values())
