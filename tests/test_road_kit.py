import math
from collections import Counter
from dataclasses import replace

import pytest
from helpers import block_city, rotate

from citylayout import LayoutError, Params, generate
from citylayout.road_kit import COLORS, kit
from citylayout.roads import RoadParams, pieces

P, R = Params(), RoadParams()
CROSSINGS = ("corner", "tee", "diagonal", "inner_corner", "cross")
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
def test_intersections_have_no_holes(params, roads):
    shapes = kit(params, roads)
    for shape in CROSSINGS:
        # Every open edge is on the outside: at a street's end, or down in the gutter.
        end = max(x for x, _, _ in shapes[shape].points)
        for a, b in _open_edges(shapes[shape]):
            at_end = any(abs(a[k]) == abs(b[k]) == end for k in (0, 2))
            assert at_end or a[1] == b[1] == -roads.curb_height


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


def _covered(cells, params):
    """The blocks and the streets around them, from above: their area and outer edge's length."""
    pitch, half = params.block_size + params.street_width, params.street_width / 2
    lines = sorted(
        {k * pitch + side for c in cells for n in c for k in (n, n + 1) for side in (-half, half)}
    )
    spans = list(zip(lines, lines[1:], strict=False))

    def inside(a, b):
        if not (0 <= a < len(spans) and 0 <= b < len(spans)):
            return False
        x, z = sum(spans[a]) / 2, sum(spans[b]) / 2
        return any(
            i * pitch - half < x < (i + 1) * pitch + half
            and j * pitch - half < z < (j + 1) * pitch + half
            for i, j in cells
        )

    area = edge = 0.0
    for a, (x0, x1) in enumerate(spans):
        for b, (z0, z1) in enumerate(spans):
            if inside(a, b):
                area += (x1 - x0) * (z1 - z0)
                edge += (z1 - z0) * ((not inside(a - 1, b)) + (not inside(a + 1, b)))
                edge += (x1 - x0) * ((not inside(a, b - 1)) + (not inside(a, b + 1)))
    return area, edge


@pytest.mark.parametrize("angle", [0.0, 20.0])
@each_case
def test_a_whole_city_joins_with_no_gap_or_overlap(params, roads, angle):
    cells = [(0, 0), (1, 0), (0, 1), (-1, -1), (3, 0), (4, 0), (3, 1), (4, 1)]
    shapes = kit(params, roads)
    found = pieces(block_city(cells, angle, params), params)
    assert {piece.shape for piece in found} == set(shapes) and len(shapes) == 7
    edges, area = Counter(), 0.0
    for piece in found:
        for _, face in _faces(shapes[piece.shape]):
            area += _normal(face)[1] / 2
            flat = rotate(tuple((x, z) for x, _, z in face), piece.turn)
            placed = [
                (round(x + piece.center[0], 9), round(y, 9), round(z + piece.center[1], 9))
                for (x, z), (_, y, _) in zip(flat, face, strict=True)
            ]
            edges.update(zip(placed, placed[1:] + placed[:1], strict=True))
    assert set(edges.values()) == {1}
    # Two faces run along a shared edge in opposite ways, so an edge without its reverse is open.
    # Only the ring road's outer edge may be, and all of it lies in the gutter.
    lone = [(a, b) for a, b in edges if (b, a) not in edges]
    assert {y for edge in lone for _, y, _ in edge} == {round(-roads.curb_height, 9)}
    expected_area, expected_edge = _covered(cells, params)
    assert sum(math.dist(a, b) for a, b in lone) == pytest.approx(expected_edge)
    assert area == pytest.approx(expected_area)


@each_case
def test_intersections_stay_between_the_gutter_and_the_crown(params, roads):
    shapes = kit(params, roads)
    low = -roads.curb_height
    top = max(y for _, y, _ in shapes["street"].points)
    for shape in CROSSINGS:
        assert max(y for _, y, _ in shapes[shape].points) == pytest.approx(top)
        for part, face in _faces(shapes[shape]):
            heights = [y for _, y, _ in face]
            assert part in ("road", "gutter", "line")
            assert low <= min(heights) and max(heights) <= top + 1e-12
            if part == "gutter":
                assert heights == [low] * len(heights)


def _heights(mesh):
    return {(round(x, 9), round(z, 9)): y for x, y, z in mesh.points}


def test_the_crowns_blend_by_hand():
    # The road is 3 wide each side of its middle: gutter -0.15, top -0.05.
    shapes = {shape: _heights(kit(P, R)[shape]) for shape in CROSSINGS}
    for shape, heights in shapes.items():
        reach = 7.3  # half a street and the 4.3 its lines need
        for x, z in ((reach, 0.0), (0.0, reach)):
            assert heights[x, z] == pytest.approx(-0.05)
        assert ((-reach, 0.0) in heights) == (shape != "corner")
        assert ((0.0, -reach) in heights) == (shape not in ("corner", "tee"))
    # Two through streets, and a tee's one, keep their full crown all the way across.
    for shape in ("cross", "diagonal", "inner_corner", "tee"):
        assert {round(y, 9) for (_, z), y in shapes[shape].items() if z == 0} == {-0.05}
    for shape in ("cross", "diagonal", "inner_corner"):
        assert {round(y, 9) for (x, _), y in shapes[shape].items() if x == 0} == {-0.05}
    # Where no street leaves, the crown has run out before the gutter.
    for z in (-2.7, -3.0):
        assert {y for (_, b), y in shapes["tee"].items() if b == z} == {-0.15}
        assert {y for (_, b), y in shapes["corner"].items() if b == z} == {-0.15}
        assert {y for (a, _), y in shapes["corner"].items() if a == z} == {-0.15}
    # At 1.5 from a street's middle its crown has 1 - (5/9)^2 of its height.
    left = (5 / 9) ** 2
    assert shapes["cross"][1.5, 1.5] == pytest.approx(-0.15 + 0.1 * (1 - left * left))
    # 1.5 toward a tee's closed side is 2/9 of the way across, and the fall is eased at both ends.
    eased = 3 * (2 / 9) ** 2 - 2 * (2 / 9) ** 3
    assert shapes["tee"][0.0, -1.5] == pytest.approx(-0.15 + 0.1 * (1 - left * (1 - eased)))
    # In a corner the crown falls off evenly on both sides of the diagonal.
    corner = shapes["corner"]
    assert all(corner[z, x] == pytest.approx(y) for (x, z), y in corner.items())


def test_gutters_meet_where_two_streets_cross():
    for shape in CROSSINGS:
        parts = [
            part
            for part, face in _faces(kit(P, R)[shape])
            if all(2.7 - 1e-9 <= abs(p[k]) <= 3.0 for p in face for k in (0, 2))
        ]
        assert parts == ["gutter"] * 4


def test_only_a_side_with_no_street_has_a_gutter_across_it():
    for shape in CROSSINGS:
        middle = {"west": set(), "south": set()}
        for part, face in _faces(kit(P, R)[shape]):
            x, z = (sum(p[k] for p in face) / len(face) for k in (0, 2))
            if abs(z) < 2.7 and -3.0 < x < -2.7:
                middle["west"].add(part)
            if abs(x) < 2.7 and -3.0 < z < -2.7:
                middle["south"].add(part)
        assert middle["west"] == {"gutter" if shape == "corner" else "road"}
        assert middle["south"] == {"gutter" if shape in ("corner", "tee") else "road"}


@pytest.mark.parametrize("radius", [0.0, 1.5])
def test_a_rounded_corner_is_filled_only_where_there_is_a_block(radius):
    filled = {"corner": 1, "tee": 2, "diagonal": 2, "inner_corner": 3, "cross": 4}
    for shape, count in filled.items():
        mesh = kit(P, replace(R, corner_radius=radius))[shape]
        beyond = [
            face
            for part, face in _faces(mesh)
            if part == "gutter" and min(min(abs(x), abs(z)) for x, _, z in face) >= 3.0
        ]
        assert len({tuple(p[k] > 0 for k in (0, 2)) for f in beyond for p in f}) == (
            count if radius else 0
        )


# The streets each shape meets at turn 0, as directions (x, z) from its middle.
STREETS = {
    "corner": [(1, 0), (0, 1)],
    "tee": [(1, 0), (0, 1), (-1, 0)],
    **dict.fromkeys(("diagonal", "inner_corner", "cross"), [(1, 0), (0, 1), (-1, 0), (0, -1)]),
}


def _painted(mesh, street, params):
    """The painted rectangles on one street, sorted: (from, to) going outward from the middle of
    the crossing, then (from, to) across, with a driver's right positive when they arrive."""
    out_x, out_z = street
    # A driver arrives heading (-out_x, -out_z). Right is heading x up, in Maya's and USD's
    # right-handed, y-up space: (-hz, hx) in (x, z).
    right_x, right_z = out_z, -out_x
    spans = []
    for part, face in _faces(mesh):
        along = [x * out_x + z * out_z for x, _, z in face]
        across = [x * right_x + z * right_z for x, _, z in face]
        if part == "line" and min(along) >= params.street_width / 2:
            spans.append((min(along), max(along), min(across), max(across)))
    joined = []
    for span in sorted(spans):  # the middle stripe and the stop line are several faces
        if joined and joined[-1][:2] == span[:2] and joined[-1][3] == span[2]:
            joined[-1] = (*joined[-1][:3], span[3])
        else:
            joined.append(span)
    return joined


def test_the_lines_by_hand():
    # The road is 5.4 wide between its gutters: nine stripes of 0.6, every other one painted.
    zebra = [(4.5, 6.5, a, a + 0.6) for a in (-2.7, -1.5, -0.3, 0.9, 2.1)]
    stop = (7.0, 7.3, 0.0, 2.7)  # from the road's middle to the right-hand gutter
    shapes = kit(P, R)
    for shape in CROSSINGS:
        for street in STREETS[shape]:
            found = _painted(shapes[shape], street, P)
            assert len(found) == 6
            for rectangle, expected in zip(found, [*zebra, stop], strict=True):
                assert rectangle == pytest.approx(expected)


@each_case
def test_each_street_has_one_crosswalk_and_one_stop_line(params, roads):
    shapes = kit(params, roads)
    assert "line" not in shapes["block"].parts + shapes["street"].parts
    for shape in CROSSINGS:
        mesh = shapes[shape]
        end = max(x for x, _, _ in mesh.points)
        for street in STREETS[shape]:
            *zebra, stop = _painted(mesh, street, params)
            assert len(zebra) == 5 and len({bar[:2] for bar in zebra}) == 1
            start, stopped = zebra[0][:2]
            assert params.street_width / 2 <= start < stopped < stop[0] < stop[1] == end
            assert -zebra[0][2] == zebra[-1][3] == stop[3] and stop[2] == 0
            # On a short block they shrink together.
            assert (stopped - start) / (stop[1] - stop[0]) == pytest.approx(20 / 3)
        # Eleven faces a street: six for the zebra, five for the stop line, and none elsewhere.
        assert mesh.parts.count("line") == 11 * len(STREETS[shape])


@each_case
def test_the_paint_follows_the_road(params, roads):
    shapes = kit(params, roads)
    road = {abs(z): y for _, y, z in shapes["street"].points}
    for shape in CROSSINGS:
        assert "line" in shapes[shape].parts
        for part, face in _faces(shapes[shape]):
            if part == "line":
                assert all(y == road[min(abs(x), abs(z))] for x, y, z in face)


def test_too_big_settings_give_the_cut_ones_and_bad_ones_are_refused():
    big = replace(R, sidewalk_width=1e6, gutter_width=1e6)
    assert kit(P, big) == kit(P, replace(R, sidewalk_width=5.0, gutter_width=1.5))
    with pytest.raises(LayoutError, match="^curb_height must be"):
        kit(P, replace(R, curb_height=-1.0))


def test_the_part_colors():
    assert set(COLORS) == {"road", "gutter", "line", "curb", "sidewalk", "ground"}
    assert all(len(color) == 3 and all(0 <= v <= 1 for v in color) for color in COLORS.values())
