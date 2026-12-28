"""R6: streets.usda, the road kit and its pieces (USD spec rule 7, road meshes spec rules 19-22)."""

import dataclasses
import math

import pytest
from pxr import Gf, Sdf, Usd, UsdGeom
from test_layout import LAYOUT, OUTLINE, PARAMS

from citylayout import Layout, LayoutError, Params, generate
from citylayout.road_kit import COLORS, kit
from citylayout.roads import RoadParams, pieces
from cityusd import write_city, write_layout

ROADS = RoadParams(
    sidewalk_width=1.25, curb_height=0.25, corner_radius=1.0, gutter_width=0.5, crown_height=0.125
)
GROUPS = {"block": "Blocks", "street": "Roads"}  # every other shape is an intersection
EMPTY = Layout(0.0, (), (), ())


def _open(folder):
    stage = Usd.Stage.Open(str(folder / "city.usda"))
    assert stage.GetCompositionErrors() == []
    return stage


def _names(stage, path):
    """A prim's children, the abstract kit shapes included."""
    return [prim.GetName() for prim in stage.GetPrimAtPath(path).GetAllChildren()]


def _shapes(stage):
    """{shape: its mesh} of the kit."""
    return {
        name: UsdGeom.Mesh(stage.GetPrimAtPath(f"/City/Streets/Kit/{name}/Mesh"))
        for name in _names(stage, "/City/Streets/Kit")
    }


def _assert_shows(stage, layout, params, roads):
    """The composed stage shows exactly the layout's pieces, each with its shape's points."""
    shapes, xforms = kit(params, roads), UsdGeom.XformCache()
    expected = {}
    for piece in pieces(layout, params):
        group = GROUPS.get(piece.shape, "Intersections")
        expected[f"/City/Streets/{group}/{piece.name}/Mesh"] = piece
    shown = {}
    for prim in Usd.PrimRange(stage.GetPrimAtPath("/City/Streets"), Usd.TraverseInstanceProxies()):
        if prim.IsA(UsdGeom.Mesh):
            shown[str(prim.GetPath())] = prim
    assert shown.keys() == expected.keys()
    for path, piece in expected.items():
        to_world = xforms.GetLocalToWorldTransform(shown[path])
        turn = math.radians(piece.turn)
        for local, (x, y, z) in zip(
            UsdGeom.Mesh(shown[path]).GetPointsAttr().Get(), shapes[piece.shape].points, strict=True
        ):
            assert tuple(to_world.Transform(local)) == pytest.approx(
                (
                    x * math.cos(turn) - z * math.sin(turn) + piece.center[0],
                    y,
                    x * math.sin(turn) + z * math.cos(turn) + piece.center[1],
                ),
                abs=1e-4,
            )


def test_the_city_shows_every_piece_in_its_place(tmp_path):
    write_city(tmp_path, LAYOUT, PARAMS, roads=ROADS)
    assert len(pieces(LAYOUT, PARAMS)) > 50 and LAYOUT.angle > 1
    _assert_shows(_open(tmp_path), LAYOUT, PARAMS, ROADS)


def test_the_flat_ground_is_gone(tmp_path):
    write_city(tmp_path, LAYOUT, PARAMS)
    stage = _open(tmp_path)
    assert _names(stage, "/City/Streets") == ["Kit", "Blocks", "Roads", "Intersections"]


def test_each_shape_in_use_is_stored_once_and_drawn_only_by_its_pieces(tmp_path):
    layout = generate([(0, 0), (26, 0), (26, 26), (0, 26)], ())  # one block
    write_city(tmp_path, layout)
    stage = _open(tmp_path)
    assert _names(stage, "/City/Streets/Kit") == ["block", "street", "corner"]
    for shape in ("block", "street", "corner"):
        assert stage.GetPrimAtPath(f"/City/Streets/Kit/{shape}").IsAbstract()
    for piece in pieces(layout, Params()):
        group = GROUPS.get(piece.shape, "Intersections")
        prim = stage.GetPrimAtPath(f"/City/Streets/{group}/{piece.name}")
        assert prim.IsA(UsdGeom.Xform) and prim.IsInstance()
    assert len(stage.GetPrototypes()) == 3


def test_the_kit_meshes_are_the_kits(tmp_path):
    write_city(tmp_path, LAYOUT, PARAMS, roads=ROADS)
    stage = _open(tmp_path)
    shapes = kit(PARAMS, ROADS)
    found = _shapes(stage)
    assert found.keys() == {piece.shape for piece in pieces(LAYOUT, PARAMS)}
    for shape, mesh in found.items():
        assert tuple(mesh.GetFaceVertexCountsAttr().Get()) == shapes[shape].counts
        assert tuple(mesh.GetFaceVertexIndicesAttr().Get()) == shapes[shape].connects
        assert mesh.GetOrientationAttr().Get() == UsdGeom.Tokens.rightHanded
        assert mesh.GetSubdivisionSchemeAttr().Get() == UsdGeom.Tokens.none
        points = shapes[shape].points
        low, high = mesh.GetExtentAttr().Get()
        assert tuple(low) == pytest.approx([min(p[k] for p in points) for k in range(3)])
        assert tuple(high) == pytest.approx([max(p[k] for p in points) for k in range(3)])


def test_normals_keep_the_curbs_edges_sharp_and_the_road_smooth(tmp_path):
    write_city(tmp_path, LAYOUT, PARAMS)
    stage = _open(tmp_path)
    shapes = kit(PARAMS, RoadParams())
    for shape, mesh in _shapes(stage).items():
        assert mesh.GetNormalsInterpolation() == UsdGeom.Tokens.faceVarying
        normals = mesh.GetNormalsAttr().Get()
        source, start, at_point = shapes[shape], 0, {}
        assert len(normals) == len(source.connects)
        for part, count in zip(source.parts, source.counts, strict=True):
            corners = source.connects[start : start + count]
            a, b, c = (Gf.Vec3d(*source.points[k]) for k in corners[:3])
            flat = Gf.Cross(b - a, c - b).GetNormalized()
            for k, normal in zip(corners, normals[start : start + count], strict=True):
                assert normal.GetLength() == pytest.approx(1)
                if part != "ground":  # its first corners are in a straight line
                    assert Gf.Dot(Gf.Vec3d(normal), flat) > 0.98
                if part == "curb":
                    assert normal[1] == pytest.approx(0)
                if part in ("sidewalk", "ground"):
                    assert tuple(normal) == pytest.approx((0, 1, 0))
                at_point.setdefault((part == "curb", k), set()).add(tuple(normal))
            start += count
        assert all(len(found) == 1 for found in at_point.values())  # no edge shows within either


def test_every_face_has_its_parts_color_and_is_in_one_subset(tmp_path):
    write_city(tmp_path, LAYOUT, PARAMS)
    stage = _open(tmp_path)
    shapes = kit(PARAMS, RoadParams())
    drawn = {piece.shape: piece.name for piece in pieces(LAYOUT, PARAMS)}
    assert len(drawn) >= 5
    for shape, name in drawn.items():
        group = GROUPS.get(shape, "Intersections")
        mesh = UsdGeom.Mesh(stage.GetPrimAtPath(f"/City/Streets/{group}/{name}/Mesh"))
        parts = shapes[shape].parts
        color = mesh.GetDisplayColorPrimvar()
        assert color.GetInterpolation() == UsdGeom.Tokens.uniform
        expected = [COLORS[part] for part in parts]
        for shown, wanted in zip(color.ComputeFlattened(), expected, strict=True):
            assert tuple(shown) == pytest.approx(wanted)
        # The family that UsdShade binds materials to.
        subsets = UsdGeom.Subset.GetGeomSubsets(mesh, UsdGeom.Tokens.face, "materialBind")
        assert {subset.GetPrim().GetName() for subset in subsets} == set(parts)
        for subset in subsets:
            name = subset.GetPrim().GetName()
            faces = [k for k, part in enumerate(parts) if part == name]
            assert list(subset.GetIndicesAttr().Get()) == faces
        valid, why = UsdGeom.Subset.ValidateFamily(mesh, UsdGeom.Tokens.face, "materialBind")
        assert valid, why
        family = UsdGeom.Subset.GetFamilyType(mesh, "materialBind")
        assert family == UsdGeom.Tokens.partition


def test_an_override_on_a_kit_shape_reaches_its_pieces_and_no_other(tmp_path):
    write_city(tmp_path, LAYOUT, PARAMS)
    stage = _open(tmp_path)
    over = stage.OverridePrim("/City/Streets/Kit/street/Mesh")
    over.CreateAttribute("test:mark", Sdf.ValueTypeNames.Bool).Set(True)
    marked = {
        str(prim.GetParent().GetPath())
        for prim in Usd.PrimRange(
            stage.GetPrimAtPath("/City/Streets"), Usd.TraverseInstanceProxies()
        )
        if prim.HasAttribute("test:mark")
    }
    streets = [p.name for p in pieces(LAYOUT, PARAMS) if p.shape == "street"]
    assert marked == {f"/City/Streets/Roads/{name}" for name in streets}


def test_the_road_settings_are_on_the_streets(tmp_path):
    write_city(tmp_path, LAYOUT, PARAMS, roads=ROADS)
    stage = _open(tmp_path)  # held: a prim is no use once its stage is gone
    streets = stage.GetPrimAtPath("/City/Streets")
    assert streets.GetCustomDataByKey("city:roads") == dataclasses.asdict(ROADS)


def test_a_road_setting_changes_only_streets_usda(tmp_path):
    write_city(tmp_path / "a", LAYOUT, PARAMS)
    write_city(tmp_path / "b", LAYOUT, PARAMS, roads=ROADS)
    changed = {
        file.name
        for file in (tmp_path / "a").iterdir()
        if file.read_bytes() != (tmp_path / "b" / file.name).read_bytes()
    }
    assert changed == {"streets.usda"}


def test_a_regenerate_redraws_the_streets(tmp_path):
    write_city(tmp_path, LAYOUT, PARAMS)
    bigger = Params(block_size=30.0, lots_per_side=3, gap=0.5, seed=3)
    regenerated = generate(OUTLINE, (), bigger)
    write_layout(tmp_path, regenerated, bigger, roads=ROADS)
    assert len(regenerated.blocks) != len(LAYOUT.blocks)
    _assert_shows(_open(tmp_path), regenerated, bigger, ROADS)


def test_a_bad_road_setting_writes_nothing(tmp_path):
    with pytest.raises(LayoutError, match="^curb_height must be"):
        write_city(tmp_path / "usd", LAYOUT, PARAMS, roads=RoadParams(curb_height=-1.0))
    assert not (tmp_path / "usd").exists()


def test_a_city_with_no_blocks_has_no_pieces_and_no_kit(tmp_path):
    write_city(tmp_path, EMPTY)
    stage = _open(tmp_path)
    assert _names(stage, "/City/Streets") == ["Kit", "Blocks", "Roads", "Intersections"]
    for group in ("Kit", "Blocks", "Roads", "Intersections"):
        assert _names(stage, f"/City/Streets/{group}") == []


def test_writing_twice_gives_the_same_bytes(tmp_path):
    for folder in ("a", "b"):
        write_city(tmp_path / folder, LAYOUT, PARAMS)
    a, b = (tmp_path / folder / "streets.usda" for folder in ("a", "b"))
    assert a.read_bytes() == b.read_bytes()
