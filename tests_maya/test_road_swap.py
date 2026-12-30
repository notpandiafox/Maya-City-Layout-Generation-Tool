"""R10: the artist's asset in place of a road shape (road meshes spec rules 23, 24, 26 to 29)."""

import os
from itertools import product

import pytest
from drawn import assert_drawn, layout, road_stage, roads_shown, usda
from maya import cmds
from pxr import Gf, Sdf, Usd, UsdGeom

from citylayout.road_kit import kit
from citylayout.roads import KIT_SHAPES
from citymaya import live, roads, scene
from citymaya.rules import CityError

STREET = (11.4, 6.0, 0.5)  # the generated street's length and width with default settings


@pytest.fixture
def warnings(monkeypatch):
    shown = []
    monkeypatch.setattr(cmds, "warning", shown.append)
    return shown


def _create():
    curve = cmds.circle(normal=(0, 1, 0), radius=150, sections=16, constructionHistory=False)[0]
    city, _ = scene.create_city(curve)
    live.tick()
    return city


@pytest.fixture
def city():
    cmds.currentUnit(linear="m")
    return _create()


@pytest.fixture
def slab(tmp_path):
    return usda(tmp_path / "slab.usda", STREET)


def _swap(city, shape, asset):
    roads.swap(city, shape, asset)
    live.tick()


def _is_drawn(prim):
    return prim.IsA(UsdGeom.Cube) and not prim.IsInstance()  # USD draws no geometry that is one


def _size(turned):
    """The size (x, height, z) in scene units of the one box under a quarter turn, from its corners,
    and checks that it stands on y = 0."""
    (box,) = (prim for prim in Usd.PrimRange(turned) if _is_drawn(prim))
    to_piece, _ = UsdGeom.XformCache().ComputeRelativeTransform(box, turned)
    half = UsdGeom.Cube(box).GetSizeAttr().Get() / 2
    corners = [to_piece.Transform(Gf.Vec3d(*corner)) for corner in product((-half, half), repeat=3)]
    low, high = ([pick(c[k] for c in corners) for k in range(3)] for pick in (min, max))
    if box.GetParent() != turned:  # usda()'s stand on their origin
        assert low[1] == pytest.approx(0, abs=1e-6)
    return tuple(round(b - a, 3) for a, b in zip(low, high, strict=True))


def _shown(city):
    """{shape: what its instancer repeats}: "generated", or the _size() of the asset, the same at
    every turn."""
    found = {}
    for prim in road_stage(city).Traverse():
        if not prim.IsA(UsdGeom.PointInstancer):
            continue
        kinds = set()
        for path in UsdGeom.PointInstancer(prim).GetPrototypesRel().GetTargets():
            turned = prim.GetStage().GetPrimAtPath(path)
            (inside,) = turned.GetChildren()
            kinds.add("generated" if inside.GetName() == "Mesh" else _size(turned))
        (found[prim.GetName()],) = kinds
    return found


def _republish(path, *args):
    later = path.stat().st_mtime + 10  # USD looks at the time: twice in a second looks unchanged
    usda(path, *args)
    os.utime(path, (later, later))


def _save(tmp_path, kind="mayaAscii"):
    cmds.file(rename=str(tmp_path / "town.ma"))
    cmds.file(save=True, type=kind)


def _reopen(tmp_path):
    cmds.file(new=True, force=True)
    cmds.file(str(tmp_path / "town.ma"), open=True, force=True)
    live.tick()


def test_street_is_the_generated_streets_size(city):
    xs, _, zs = zip(*kit(scene.params(city), scene.roads(city))["street"].points, strict=True)
    assert (max(xs) - min(xs), max(zs) - min(zs)) == pytest.approx(STREET[:2])


@pytest.mark.parametrize("unit", ["m", "cm"])
@pytest.mark.parametrize("up_axis", ["Y", "Z"])
def test_a_swapped_shape_shows_the_asset_at_true_size_where_its_pieces_are(tmp_path, unit, up_axis):
    cmds.currentUnit(linear=unit)
    city = _create()
    before = _shown(city)
    assert set(before.values()) == {"generated"}
    asset = usda(tmp_path / "slab.usda", (1140, 600, 50), 0.01, up_axis)  # in centimeters
    _swap(city, "street", asset)
    in_unit = 1 if unit == "m" else 100
    size = (11.4 * in_unit, 0.5 * in_unit, 6.0 * in_unit)
    shown = _shown(city)
    assert shown.pop("street") == pytest.approx(size)
    assert shown == {shape: kind for shape, kind in before.items() if shape != "street"}
    assert_drawn(city, layout(city))  # every piece still where, and turned as, it was


def test_every_shape_can_be_swapped(city, slab):
    for shape in KIT_SHAPES:
        roads.swap(city, shape, slab)
    live.tick()
    assert "generated" not in _shown(city).values()
    assert roads.swaps(city) == {shape: slab for shape in KIT_SHAPES}


@pytest.mark.parametrize("how", ["plain", "instanceable", "payload"])
def test_an_asset_that_is_one_mesh_shows(city, tmp_path, how):
    path = str(tmp_path / "mesh.usda")
    stage = Usd.Stage.CreateNew(path)
    UsdGeom.SetStageMetersPerUnit(stage, 1.0)
    cube = stage.DefinePrim("/Road", "Cube")
    cube.SetInstanceable(how == "instanceable")
    stage.SetDefaultPrim(cube)
    stage.Save()
    if how == "payload":
        path = str(tmp_path / "road.usda")
        stage = Usd.Stage.CreateNew(path)
        UsdGeom.SetStageMetersPerUnit(stage, 1.0)
        road = stage.DefinePrim("/Road")
        road.GetPayloads().AddPayload("./mesh.usda")
        stage.SetDefaultPrim(road)
        stage.Save()
    _swap(city, "cross", path)
    assert _shown(city)["cross"] == (2, 2, 2)


def test_reset_and_undo_bring_the_generated_shape_back(city, slab, tmp_path):
    other = usda(tmp_path / "other.usda", (11.4, 6.0, 2.0))
    generated = _shown(city)
    _swap(city, "street", slab)
    swapped = _shown(city)
    _swap(city, "street", other)
    assert _shown(city)["street"] == (11.4, 2.0, 6.0)
    cmds.undo()  # one step
    live.tick()
    assert _shown(city) == swapped
    roads.reset(city, "street")
    live.tick()
    assert _shown(city) == generated and roads.swaps(city) == {}
    cmds.undo()
    live.tick()
    assert _shown(city) == swapped
    cmds.undo()
    live.tick()
    assert _shown(city) == generated
    cmds.redo()
    live.tick()
    assert _shown(city) == swapped


def test_a_swap_that_leaves_a_gap_or_an_overlap_warns_and_again_when_a_setting_changes(
    city, tmp_path, warnings
):
    _swap(city, "street", usda(tmp_path / "just.usda", (11.4 * 1.009, 6.0 * 0.991, 0.5)))
    assert warnings == []
    _swap(city, "street", usda(tmp_path / "long.usda", (11.4 * 1.011, 6.0, 0.5)))
    assert len(warnings) == 1
    assert "long.usda is 11.53 x 6.00" in warnings[0] and "street is 11.40 x 6.00" in warnings[0]
    cmds.move(5, 0, 0, cmds.listConnections(f"{city}.centers", destination=False)[0])
    live.tick()
    assert len(warnings) == 1  # nothing about the street changed
    cmds.setAttr(f"{city}.street_width", 7.0)
    live.tick()
    assert len(warnings) == 2 and "x 7.00" in warnings[1]


def test_a_narrow_asset_warns_too(city, tmp_path, warnings):
    _swap(city, "street", usda(tmp_path / "thin.usda", (11.4, 6.0 * 0.989, 0.5)))
    assert len(warnings) == 1 and "thin.usda is 11.40 x 5.93" in warnings[0]


def test_swapping_in_the_same_file_again_reads_it_again(city, tmp_path, warnings):
    path = tmp_path / "road.usda"
    _swap(city, "street", usda(path, (20.0, 6.0, 0.5)))
    assert len(warnings) == 1
    _republish(path, (11.4, 6.0, 0.5))
    _swap(city, "street", str(path))
    assert _shown(city)["street"] == (11.4, 0.5, 6.0)
    assert scene.redraw(city) == []  # it fits now


def test_a_file_the_city_cant_use_is_refused_and_changes_nothing(city, slab, tmp_path):
    _swap(city, "street", slab)
    before = _shown(city)
    bad = tmp_path / "bad.usda"
    bad.write_text('#usda 1.0\n(\n)\ndef Xform "A"\n{\n}\n')
    broken = tmp_path / "broken.usda"
    broken.write_text("not usd")
    for path, why in (
        (tmp_path / "gone.usda", "doesn't exist"),
        (bad, "no defaultPrim"),
        (broken, "can't read"),
    ):
        with pytest.raises(CityError, match=why):
            roads.swap(city, "street", str(path))
        live.tick()
        assert roads.swaps(city) == {"street": slab} and _shown(city) == before
    cmds.undo()  # the one step there is: the good swap
    assert roads.swaps(city) == {}


def test_the_road_settings_leave_a_swapped_shape_alone(city, slab):
    _swap(city, "street", slab)
    before = _shown(city)
    for name, value in (("curb_height", 0.4), ("sidewalk_width", 2.0), ("corner_radius", 1.0)):
        cmds.setAttr(f"{city}.{name}", value)
        live.tick()
    assert _shown(city) == before
    roads.reset(city, "street")
    live.tick()
    mesh = road_stage(city).GetPrimAtPath("/Roads/street/turn_0/Mesh")
    points = kit(scene.params(city), scene.roads(city))["street"].points
    shown = [tuple(p) for p in UsdGeom.Mesh(mesh).GetPointsAttr().Get()]
    assert sum(shown, ()) == pytest.approx(sum(points, ()), abs=1e-5)


def test_a_swap_stays_while_its_shape_is_out_of_use(city, slab):
    _swap(city, "cross", slab)
    swapped = _shown(city)
    cmds.setAttr(f"{city}.block_size", 1000.0)  # no lots, so no roads
    live.tick()
    assert _shown(city) == {}
    cmds.setAttr(f"{city}.block_size", 20.0)
    live.tick()
    assert _shown(city) == swapped


def test_a_shape_swapped_while_out_of_use_shows_once_its_used(city, slab):
    cmds.setAttr(f"{city}.block_size", 1000.0)
    live.tick()
    _swap(city, "cross", slab)
    cmds.setAttr(f"{city}.block_size", 20.0)
    live.tick()
    assert _shown(city)["cross"] == (11.4, 0.5, 6.0)


def test_save_and_reopen_keeps_the_swaps(city, slab, tmp_path):
    _swap(city, "street", slab)
    shown, pieces = _shown(city), roads_shown(city)
    _save(tmp_path)
    assert "Body" not in (tmp_path / "town.ma").read_text()
    _reopen(tmp_path)
    (city,) = cmds.ls(type="cityLayout")
    assert roads.swaps(city) == {"street": slab}
    assert _shown(city) == shown and roads_shown(city) == pieces
    assert not cmds.file(query=True, modified=True)


def test_an_asset_changed_while_the_scene_was_closed_shows_as_it_is_now(city, tmp_path, warnings):
    path = tmp_path / "road.usda"
    _swap(city, "street", usda(path, STREET))
    _save(tmp_path)
    held = Sdf.Layer.FindOrOpen(str(path))  # as Maya's viewport can
    cmds.file(new=True, force=True)
    _republish(path, (20.0, 6.0, 1.0))
    _reopen(tmp_path)
    (city,) = cmds.ls(type="cityLayout")
    assert _shown(city)["street"] == (20.0, 1.0, 6.0)
    assert len(warnings) == 1 and "road.usda is 20.00 x 6.00" in warnings[0]
    assert held


def test_a_missing_asset_warns_and_shows_the_generated_shape(city, slab, tmp_path, warnings):
    _swap(city, "street", slab)
    _save(tmp_path)
    cmds.file(new=True, force=True)
    os.remove(slab)
    _reopen(tmp_path)
    (city,) = cmds.ls(type="cityLayout")
    cmds.setAttr(f"{city}.seed", 5)
    live.tick()
    assert_drawn(city, layout(city))  # the city still updates
    assert set(_shown(city).values()) == {"generated"}
    assert len(warnings) == 1 and "slab.usda doesn't exist" in warnings[0]
    assert roads.swaps(city) == {"street": slab}


def test_an_update_doesnt_read_the_assets_again(city, slab, monkeypatch):
    """A drag updates many times a second, and an asset can be big."""
    from cityusd import assets

    _swap(city, "street", slab)
    opened = []
    monkeypatch.setattr(assets, "open_asset", lambda *a, **k: opened.append(a))
    cmds.setAttr(f"{city}.seed", 5)
    live.tick()
    cmds.setAttr(f"{city}.curb_height", 0.3)
    live.tick()
    assert opened == []
    assert_drawn(city, layout(city))
