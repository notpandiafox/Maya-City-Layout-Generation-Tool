"""R8: the roads in Maya, drawn by one USD stage in memory (road meshes spec rules 14 to 17)."""

import re

import pytest
from drawn import assert_drawn, layout, road_stage, roads_shown, usda
from maya import cmds
from maya.api import OpenMaya as om
from pxr import UsdGeom

from citylayout.road_kit import kit
from citylayout.roads import RoadParams
from citymaya import draw, live, placements, scene
from citymaya.rules import CityError

ROADS = "|cityStreets|cityRoads"


def _create(radius=150):
    curve = cmds.circle(normal=(0, 1, 0), radius=radius, sections=16, constructionHistory=False)[0]
    city, _ = scene.create_city(curve)
    live.tick()
    return city


@pytest.fixture
def city():
    cmds.currentUnit(linear="m")
    return _create()


def _curve(city):
    return cmds.listConnections(f"{city}.outline", destination=False)[0]


def _meshes(city):
    """{shape: its mesh's points} for the shapes in use, the same at every turn."""
    found = {}
    for prim in road_stage(city).Traverse():
        if prim.IsA(UsdGeom.PointInstancer):
            paths = UsdGeom.PointInstancer(prim).GetPrototypesRel().GetTargets()
            meshes = [UsdGeom.Mesh(prim.GetStage().GetPrimAtPath(f"{p}/Mesh")) for p in paths]
            first, *others = ([tuple(p) for p in m.GetPointsAttr().Get()] for m in meshes)
            assert others == [first] * len(others)
            found[prim.GetName()] = first
    return found


def _assert_meshes(city, settings):
    expected, shown = kit(scene.params(city), settings), _meshes(city)
    assert set(shown) == {shape for shape, *_ in roads_shown(city)}
    for shape, points in shown.items():
        assert sum(points, ()) == pytest.approx(sum(expected[shape].points, ()), abs=1e-5)


@pytest.mark.parametrize("unit", ["m", "cm"])
def test_the_roads_follow_the_curve_and_the_settings(unit):
    cmds.currentUnit(linear=unit)
    city = _create()
    assert {"block", "street", "corner", "cross"} <= {shape for shape, *_ in roads_shown(city)}
    assert_drawn(city, layout(city))
    _assert_meshes(city, RoadParams())
    # The road's size in the world, by Maya itself: a sidewalk is 0.15 scene units over a gutter.
    assert cmds.exactWorldBoundingBox(ROADS)[1::3] == pytest.approx([-0.15, 0.0], abs=1e-4)
    cmds.setAttr(f"{_curve(city)}.scaleX", 1.4)
    live.tick()
    assert_drawn(city, layout(city))
    cmds.setAttr(f"{city}.grid_angle", 31.0)
    cmds.setAttr(f"{city}.curb_height", 0.4)
    live.tick()
    assert_drawn(city, layout(city))
    _assert_meshes(city, RoadParams(curb_height=0.4))
    for name, value in (("street_width", 9.0), ("block_size", 26.0)):  # they shape the meshes too
        cmds.setAttr(f"{city}.{name}", value)
        live.tick()
        assert_drawn(city, layout(city))
        _assert_meshes(city, RoadParams(curb_height=0.4))


def test_a_flat_curb_leaves_no_curb_from_before(city):
    cmds.setAttr(f"{city}.curb_height", 0.0)
    live.tick()
    _assert_meshes(city, RoadParams(curb_height=0.0))
    for prim in road_stage(city).Traverse():
        if prim.IsA(UsdGeom.Mesh):
            subsets = UsdGeom.Subset.GetAllGeomSubsets(UsdGeom.Mesh(prim))
            faces = sorted(k for s in subsets for k in s.GetIndicesAttr().Get())
            assert faces == list(range(len(UsdGeom.Mesh(prim).GetFaceVertexCountsAttr().Get())))


def test_an_instancer_lists_only_the_quarter_turns_its_pieces_use(city):
    """Maya logs a warning for each one that nothing uses, every time it draws the roads."""
    found = 0
    for prim in road_stage(city).Traverse():
        if prim.IsA(UsdGeom.PointInstancer):
            instancer = UsdGeom.PointInstancer(prim)
            listed = instancer.GetPrototypesRel().GetTargets()
            assert set(instancer.GetProtoIndicesAttr().Get()) == set(range(len(listed)))
            found += 1
    assert found


def test_the_meshes_are_rebuilt_only_for_a_setting_that_shapes_them(city, monkeypatch):
    from cityusd import streets

    built, real = [], streets.write_mesh
    monkeypatch.setattr(streets, "write_mesh", lambda *a: built.append(a) or real(*a))
    for name, value in (("seed", 4), ("max_height", 30.0), ("corner_radius", 1000.0)):
        cmds.setAttr(f"{city}.{name}", value)
        live.tick()
    built.clear()
    cmds.setAttr(f"{city}.corner_radius", 2000.0)  # cut to the same size as 1000
    cmds.setAttr(f"{_curve(city)}.scaleZ", 1.2)
    live.tick()
    assert built == []
    cmds.setAttr(f"{city}.gutter_width", 0.5)
    live.tick()
    assert built != []


def test_a_shape_out_of_use_isnt_on_the_stage_and_comes_back(city):
    everything = roads_shown(city)
    cmds.scale(0.03, 1, 0.03, _curve(city))  # too small for a block
    live.tick()
    assert roads_shown(city) == [] and _meshes(city) == {}
    cmds.scale(1, 1, 1, _curve(city))
    live.tick()
    assert roads_shown(city) == everything
    _assert_meshes(city, RoadParams())


def test_an_update_adds_no_undo_step_and_doesnt_mark_the_scene(city, monkeypatch):
    cmds.setAttr(f"{city}.curb_height", 0.3)
    cmds.file(modified=False)
    live.tick()
    assert not cmds.file(query=True, modified=True)
    cmds.undo()  # the setting, not the update
    assert cmds.getAttr(f"{city}.curb_height") == 0.15


def test_the_roads_cant_be_picked(city):
    (root,) = road_stage(city).GetPseudoRoot().GetChildren()
    assert root.GetMetadata("mayaSelectability") == "off"


def test_undo_and_redo_of_create_city(city):
    shown = roads_shown(city)
    curve = _curve(city)
    cmds.undo()
    assert cmds.objExists(curve) and not cmds.ls(type="mayaUsdProxyShape")
    cmds.redo()
    live.tick()
    assert roads_shown(city) == shown
    cmds.setAttr(f"{city}.block_size", 30.0)
    live.tick()
    assert_drawn(city, layout(city))


@pytest.mark.parametrize("node", ["cityStreets", ROADS])
def test_deleted_roads_are_refused_and_undoing_the_delete_brings_them_back(city, node):
    shown = roads_shown(city)
    cmds.delete(node)
    with pytest.raises(CityError, match=r"^the city's roads were deleted: undo the delete$"):
        scene.redraw(city)
    cmds.undo()
    assert roads_shown(city) == shown
    cmds.setAttr(f"{city}.block_size", 30.0)
    live.tick()
    assert_drawn(city, layout(city))


def _save(path, kind="mayaAscii"):
    cmds.file(rename=str(path))
    cmds.file(save=True, type=kind)


def _assert_no_roads_in(path):
    """No road, no stage, and no USD file next to the scene, where mayaUSD puts unsaved stages."""
    assert [p.name for p in path.parent.iterdir()] == [path.name]
    lines = re.findall(r"^\s*(?:setAttr|connectAttr) .*", path.read_text(), re.MULTILINE)
    assert not [line for line in lines if "stageCacheId" in line or '".scid"' in line]
    assert "PointInstancer" not in path.read_text()


@pytest.mark.parametrize("copied", [False, True], ids=["one", "copied"])
def test_a_save_leaves_the_roads_in_place_and_out_of_the_file(city, tmp_path, copied):
    if copied:
        cmds.duplicate("cityStreets")
    shown, before = roads_shown(city), road_stage(city)
    _save(tmp_path / "city.ma")
    assert not cmds.file(query=True, modified=True)
    assert road_stage(city) == before and roads_shown(city) == shown
    _assert_no_roads_in(tmp_path / "city.ma")


@pytest.mark.parametrize("flag", ["exportAll", "exportSelected"])
def test_an_export_leaves_the_roads_in_place_and_out_of_the_file(city, tmp_path, flag):
    shown = roads_shown(city)
    cmds.select("cityStreets")
    cmds.file(str(tmp_path / "all.ma"), type="mayaAscii", force=True, **{flag: True})
    assert roads_shown(city) == shown
    _assert_no_roads_in(tmp_path / "all.ma")


def test_a_save_that_stops_midway_leaves_the_roads_in_place(city, tmp_path):
    shown = roads_shown(city)
    kind = om.MSceneMessage.kBeforeSaveCheck
    veto = om.MSceneMessage.addCheckCallback(kind, lambda *_: False)
    try:
        with pytest.raises(RuntimeError):
            _save(tmp_path / "city.ma")
    finally:
        om.MMessage.removeCallback(veto)
    assert roads_shown(city) == shown


def test_opening_a_scene_draws_its_roads(city, tmp_path):
    cmds.setAttr(f"{city}.sidewalk_width", 2.0)
    live.tick()
    shown = roads_shown(city)
    _save(tmp_path / "city.ma")
    cmds.file(new=True, force=True)
    cmds.file(str(tmp_path / "city.ma"), open=True, force=True)
    live.tick()
    with pytest.raises(RuntimeError, match="no more commands to undo"):
        cmds.undo()
    assert roads_shown(city) == shown
    _assert_meshes(city, RoadParams(sidewalk_width=2.0))
    assert not cmds.file(query=True, modified=True)


def test_a_scene_from_before_the_roads_is_refused_with_what_to_do(city):
    cmds.delete("cityStreets")  # what a scene had then: a mesh, with its transform linked
    cmds.polyPlane(name="cityStreets", constructionHistory=False)
    cmds.connectAttr("cityStreets.message", f"{city}.streets")
    with pytest.raises(CityError, match="made before roads: delete it .* Create city$"):
        scene.redraw(city)


def test_an_update_leaves_no_node_or_kept_stage_behind(city):
    from pxr import UsdUtils

    assert cmds.ls(type="mayaUsdProxyShape", long=True) == [ROADS]
    stages = UsdUtils.StageCache.Get().GetAllStages()
    assert road_stage(city) not in stages  # it would stay in memory after the scene closes


def test_a_road_setting_changes_no_lot_box_or_placement(city, tmp_path):
    tower = usda(tmp_path / "tower.usda", (4.0, 3.0, 9.0))
    first, *_ = layout(city).boxes
    placements.swap(city, [draw.boxes(city)[first.lot_id]], tower)
    placements.place(city, tower)
    live.tick()

    def standing():
        nodes = [*draw.boxes(city).values(), *placements.find(city)]
        return layout(city), {
            node: (cmds.getAttr(f"{node}.worldMatrix[0]"), cmds.getAttr(f"{node}.visibility"))
            for node in nodes
        }

    before = standing()
    assert len(placements.find(city)) == 2
    for name, value in (
        ("sidewalk_width", 3.0),
        ("curb_height", 0.6),
        ("corner_radius", 4.0),
        ("gutter_width", 0.8),
        ("crown_height", 0.0),
    ):
        shown = _meshes(city)
        cmds.setAttr(f"{city}.{name}", value)
        live.tick()
        assert _meshes(city) != shown  # the setting did change the roads
        assert standing() == before
