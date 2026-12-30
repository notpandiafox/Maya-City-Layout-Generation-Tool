"""R9: an artist's asset in place of a road shape (road meshes spec rules 24, 25, 30)."""

import math
import os
from pathlib import Path

import pytest
from pxr import Gf, Sdf, Usd, UsdGeom
from test_layout import LAYOUT, PARAMS
from test_placements import ASSETS, CM_ZUP, M_YUP, _placement
from test_streets import GROUPS, _open

from citylayout import generate
from citylayout.roads import pieces
from cityusd import read_placements, write_city, write_layout

ONE_BLOCK = generate([(0, 0), (26, 0), (26, 26), (0, 26)], (), PARAMS)  # no cross in it
FILES = ("layout.usda", "streets.usda", "placements.usda", "city.usda")


def _drawn(stage):
    """{piece path: the geometry drawn under it, as paths from the piece}."""
    found = {}
    streets = stage.GetPrimAtPath("/City/Streets")
    for prim in Usd.PrimRange(streets, Usd.TraverseInstanceProxies()):
        if prim.IsA(UsdGeom.Gprim) and not prim.IsInstance():  # USD draws no such geometry
            piece, inside = str(prim.GetPath()).split("/")[:5], str(prim.GetPath()).split("/")[5:]
            found.setdefault("/".join(piece), []).append("/".join(inside))
    return found


def _paths(layout, params=PARAMS):
    return {
        f"/City/Streets/{GROUPS.get(piece.shape, 'Intersections')}/{piece.name}": piece
        for piece in pieces(layout, params)
    }


def _bytes(folder):
    return {name: (folder / name).read_bytes() for name in FILES}


def _asset(path, root, scale=1.0):
    """An asset whose default prim is a `root`, with a 2 x 2 x 2 cube in it, or as it."""
    stage = Usd.Stage.CreateNew(str(path))
    UsdGeom.SetStageUpAxis(stage, UsdGeom.Tokens.y)
    UsdGeom.SetStageMetersPerUnit(stage, scale)
    stage.SetDefaultPrim(stage.DefinePrim("/Road", root))
    if root != "Cube":
        stage.DefinePrim("/Road/Box", "Cube")
    stage.Save()
    return str(path)


def test_the_layouts_differ_in_the_shapes_they_use():
    assert {"street", "cross", "block"} <= {p.shape for p in pieces(LAYOUT, PARAMS)}
    assert "cross" not in {p.shape for p in pieces(ONE_BLOCK, PARAMS)}


def test_every_piece_of_a_swapped_shape_shows_the_asset_and_no_other_does(tmp_path):
    write_city(tmp_path, LAYOUT, PARAMS, swaps={"street": str(M_YUP), "cross": str(CM_ZUP)})
    drawn = _drawn(_open(tmp_path))
    expected = _paths(LAYOUT)
    assert drawn.keys() == expected.keys()
    for path, piece in expected.items():
        if piece.shape in ("street", "cross"):
            assert drawn[path] and all(name.startswith("Asset") for name in drawn[path])
        else:
            assert drawn[path] == ["Mesh"]


@pytest.mark.parametrize("meters_per_unit", [1.0, 0.01])
@pytest.mark.parametrize("asset", [M_YUP, CM_ZUP])
def test_the_asset_stands_where_each_piece_does_at_its_true_size(tmp_path, asset, meters_per_unit):
    write_city(tmp_path, LAYOUT, PARAMS, (), meters_per_unit, swaps={"street": str(asset)})
    stage, xforms = _open(tmp_path), UsdGeom.XformCache()
    for path, piece in _paths(LAYOUT).items():
        if piece.shape != "street":
            continue
        to_world = xforms.GetLocalToWorldTransform(stage.GetPrimAtPath(f"{path}/Asset"))
        turn = math.radians(piece.turn)
        for x, y, z in ((0, 0, 0), (3, 0, 0), (0, 5, 0), (0, 0, 7)):  # meters, y up
            own = (100 * x, -100 * z, 100 * y) if asset == CM_ZUP else (x, y, z)
            x, y, z = (v / meters_per_unit for v in (x, y, z))
            assert tuple(to_world.Transform(Gf.Vec3d(*own))) == pytest.approx(
                (
                    x * math.cos(turn) - z * math.sin(turn) + piece.center[0],
                    y,
                    x * math.sin(turn) + z * math.cos(turn) + piece.center[1],
                ),
                abs=1e-6,
            )


@pytest.mark.parametrize("root", ["Xform", "Cube", "Scope", ""])
def test_an_asset_shows_at_true_size_whatever_its_default_prim_is(tmp_path, root):
    """A single exported mesh is often its file's default prim itself."""
    asset = _asset(tmp_path / "road.usda", root, scale=0.5)
    write_city(tmp_path / "usd", LAYOUT, PARAMS, swaps={"block": asset})
    stage, xforms = _open(tmp_path / "usd"), UsdGeom.XformCache()
    drawn, inside = _drawn(stage), "Asset" if root == "Cube" else "Asset/Box"
    blocks = [path for path, piece in _paths(LAYOUT).items() if piece.shape == "block"]
    for path in blocks:
        assert drawn[path] == [inside]
        to_world = xforms.GetLocalToWorldTransform(stage.GetPrimAtPath(f"{path}/{inside}"))
        assert to_world.TransformDir(Gf.Vec3d(1, 0, 0)).GetLength() == pytest.approx(0.5)


@pytest.mark.parametrize(
    "road",
    [
        'def Cube "Road" (instanceable = true)',
        'def "Road" (payload = @./box.usda@)',  # its type is known only once loaded
        'def "Road" (instanceable = true payload = @./box.usda@)',
    ],
    ids=["instanceable", "payload", "both"],
)
def test_an_asset_that_is_one_mesh_is_drawn_however_it_says_so(tmp_path, road):
    _asset(tmp_path / "box.usda", "Cube")
    road = road.replace(" payload", "\n payload")
    asset = tmp_path / "road.usda"
    asset.write_text(f'#usda 1.0\n(defaultPrim = "Road"\nmetersPerUnit = 1)\n{road}\n{{\n}}\n')
    write_city(tmp_path / "usd", LAYOUT, PARAMS, swaps={"block": str(asset)})
    drawn = _drawn(_open(tmp_path / "usd"))
    blocks = [path for path, piece in _paths(LAYOUT).items() if piece.shape == "block"]
    assert {path: drawn.get(path) for path in blocks} == {path: ["Asset"] for path in blocks}


def test_a_swap_changes_only_placements_usda(tmp_path):
    write_city(tmp_path / "a", LAYOUT, PARAMS, (_placement(),))
    write_city(tmp_path / "b", LAYOUT, PARAMS, (_placement(),), swaps={"street": str(M_YUP)})
    a, b = _bytes(tmp_path / "a"), _bytes(tmp_path / "b")
    assert {name for name in FILES if a[name] != b[name]} == {"placements.usda"}


def test_a_regenerate_keeps_the_swap_through_a_layout_without_its_shape(tmp_path):
    write_city(tmp_path, LAYOUT, PARAMS, swaps={"cross": str(M_YUP)})
    before, shown = _bytes(tmp_path), _drawn(_open(tmp_path))
    write_layout(tmp_path, ONE_BLOCK, PARAMS)
    assert (tmp_path / "placements.usda").read_bytes() == before["placements.usda"]
    assert _drawn(_open(tmp_path)) == {path: ["Mesh"] for path in _paths(ONE_BLOCK)}
    write_layout(tmp_path, LAYOUT, PARAMS)
    assert _bytes(tmp_path) == before
    assert _drawn(_open(tmp_path)) == shown


def test_placements_read_back_without_the_swaps(tmp_path):
    placed = (_placement(), _placement(name="free", lot_ids=()))
    write_city(tmp_path / "a", LAYOUT, PARAMS, placed)
    write_city(tmp_path / "b", LAYOUT, PARAMS, placed, swaps={"street": str(CM_ZUP)})
    found = read_placements(tmp_path / "b")
    assert len(found) == 2 and found == read_placements(tmp_path / "a")


def test_a_swap_references_its_asset_relative_to_the_file(tmp_path):
    write_city(tmp_path / "usd", LAYOUT, PARAMS, swaps={"street": str(M_YUP)})
    layer = Sdf.Layer.FindOrOpen(str(tmp_path / "usd" / "placements.usda"))
    spec = layer.GetPrimAtPath("/City/Streets/Kit/street/Asset")
    (reference,) = spec.referenceList.prependedItems
    relative = Path(os.path.relpath(M_YUP, tmp_path / "usd")).as_posix()
    assert reference.assetPath == f"./{relative}"


def test_the_order_swaps_are_given_in_doesnt_change_the_file(tmp_path):
    swaps = {"street": str(M_YUP), "block": str(CM_ZUP)}
    write_city(tmp_path / "a", LAYOUT, PARAMS, swaps=swaps)
    write_city(tmp_path / "b", LAYOUT, PARAMS, swaps=dict(reversed(swaps.items())))
    assert _bytes(tmp_path / "a") == _bytes(tmp_path / "b")


def test_an_asset_that_cant_be_used_is_named_and_nothing_is_written(tmp_path):
    with pytest.raises(FileNotFoundError, match="gone.usda doesn't exist"):
        write_city(tmp_path / "usd", LAYOUT, PARAMS, swaps={"street": str(ASSETS / "gone.usda")})
    assert not (tmp_path / "usd").exists()
