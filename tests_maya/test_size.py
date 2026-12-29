"""M17: an asset's size comes from its file, read again on open and before Export USD, so Maya and
the export hide the same boxes."""

import os
from pathlib import Path

import pytest
from drawn import assert_drawn, layout, usda
from maya import cmds

from citymaya import draw, export, live, placements, scene, ui
from citymaya.rules import CityError

SMALL, BIG = (4.0, 4.0, 10.0), (60.0, 60.0, 30.0)


@pytest.fixture
def hall(tmp_path):
    return tmp_path / "hall.usda"


@pytest.fixture
def city(tmp_path, hall):
    """A saved meters scene with a free hall over its tallest box, and a copy of it."""
    cmds.currentUnit(linear="m")
    curve = cmds.circle(normal=(0, 1, 0), radius=150, sections=16, constructionHistory=False)[0]
    city, _ = scene.create_city(curve)
    placed = placements.place(city, usda(hall, SMALL))
    _onto(placed, _tallest(city, 1)[0])
    live.tick()
    cmds.duplicate(placed)
    _onto(cmds.ls(selection=True)[0], _tallest(city, 9)[-1])
    live.tick()
    assert len(placements.find(city)) == 2
    _save(tmp_path)
    return city


def _save(tmp_path):
    cmds.file(rename=str(tmp_path / "town.ma"))
    cmds.file(save=True, type="mayaAscii")


def _reopen(tmp_path):
    cmds.file(str(tmp_path / "town.ma"), open=True, force=True)
    live.tick()


def _tallest(city, count):
    return sorted(layout(city).boxes, key=lambda b: -b.height)[:count]


def _onto(placement, box):
    cmds.move(box.center[0], 0, box.center[1], placement, absolute=True, worldSpace=True)


def _republish(path, *args, **kwargs):
    later = path.stat().st_mtime + 10  # USD looks at the time: twice in a second looks unchanged
    usda(path, *args, **kwargs)
    os.utime(path, (later, later))


def _hidden(city):
    return {i for i, node in draw.boxes(city).items() if not cmds.getAttr(f"{node}.visibility")}


def _hidden_in(folder):
    from pxr import Usd, UsdGeom

    from cityusd.layout import box_id

    stage = Usd.Stage.Open(str(folder / "city.usda"))
    boxes = UsdGeom.PointInstancer(stage.GetPrimAtPath("/City/Layout/Boxes"))
    return set(boxes.GetInvisibleIdsAttr().Get()), box_id


def _assert_the_export_hides_the_same(city, folder):
    export.export(city, folder)
    live.tick()
    ids, box_id = _hidden_in(folder)
    assert ids == {box_id(lot_id) for lot_id in _hidden(city)}


def _world_size(placement):
    x0, y0, z0, x1, y1, z1 = cmds.exactWorldBoundingBox(placement)
    return x1 - x0, z1 - z0, y1 - y0


@pytest.fixture
def warnings(monkeypatch):
    shown = []
    monkeypatch.setattr(cmds, "warning", shown.append)
    return shown


@pytest.mark.parametrize("purpose", ["proxy", "render"])
def test_an_asset_with_only_proxy_or_render_geometry_has_its_real_size(
    city, tmp_path, hall, purpose
):
    asset = usda(tmp_path / "other.usda", BIG, purpose=purpose)
    placed = placements.place(city, asset)
    assert cmds.getAttr(f"{placed}.extent") == pytest.approx([-30, 30, -30, 30, 30])
    live.tick()
    assert len(_hidden(city)) > 3
    _assert_the_export_hides_the_same(city, tmp_path / "out")


REPUBLISHED = [
    {"size": BIG},
    {"size": [v * 100 for v in BIG], "meters_per_unit": 0.01, "up_axis": "Z"},
]


@pytest.mark.parametrize("change", REPUBLISHED, ids=["bigger", "bigger in cm, Z up"])
@pytest.mark.parametrize("when", ["reopen", "export"])
def test_a_republished_asset_hides_the_same_boxes_in_maya_and_the_export(
    city, tmp_path, hall, change, when
):
    before = _hidden(city)
    _republish(hall, **change)
    if when == "reopen":
        _reopen(tmp_path)
        assert _hidden(city) > before
    _assert_the_export_hides_the_same(city, tmp_path / "out")
    assert _hidden(city) > before
    for placed in placements.find(city):
        assert cmds.getAttr(f"{placed}.extent") == pytest.approx([-30, 30, -30, 30, 30])
    first = placements.find(city)[0]
    cmds.setAttr(f"{first}.rotateY", 0)
    assert _world_size(first) == pytest.approx(BIG, rel=1e-3)  # it shows the new file, true size
    units = cmds.listRelatives(first, children=True, fullPath=True)[0]
    assert cmds.getAttr(f"{units}.scale", lock=True) and cmds.getAttr(f"{units}.rotate", lock=True)


def test_a_new_size_asks_for_no_save_and_adds_no_undo_step(city, tmp_path, hall):
    _republish(hall, BIG)
    cmds.file(modified=False)  # Maya marks a scene with a USD stage as changed when it opens
    assert placements.refresh(city) == []
    live.tick()
    assert not cmds.file(query=True, modified=True)
    cmds.createNode("transform", name="mine")
    _republish(hall, SMALL)
    export.export(city, tmp_path / "out")
    cmds.undo()
    assert not cmds.objExists("mine")
    assert cmds.getAttr(f"{placements.find(city)[0]}.extent") == pytest.approx([-2, 2, -2, 2, 10])


def _delete(hall):
    hall.unlink()


def _tear(hall):
    hall.write_text("#usda 1.0\ndef Xform {{{")
    os.utime(hall, (4e9, 4e9))


@pytest.mark.parametrize("break_hall", [_delete, _tear])
def test_a_broken_asset_keeps_its_size_on_open_with_one_warning(
    city, tmp_path, hall, warnings, break_hall
):
    before = _hidden(city)
    break_hall(hall)
    _reopen(tmp_path)
    ours = [w for w in warnings if w.startswith("city: ")]
    assert len(ours) == 1 and "hall.usda" in ours[0]
    assert _hidden(city) == before
    assert_drawn(city, layout(city), hidden=before)


@pytest.mark.parametrize("break_hall", [_delete, _tear])
def test_the_export_button_refuses_a_broken_asset_before_asking_for_a_folder(
    city, hall, warnings, monkeypatch, break_hall
):
    asked = []
    monkeypatch.setattr(cmds, "fileDialog2", lambda **options: asked.append(options))
    break_hall(hall)
    dict(ui.BUTTONS)["Export USD"]()
    assert asked == []
    assert len(warnings) == 1 and "hall.usda" in warnings[0]


@pytest.mark.parametrize("button", ["Swap", "Place"])
@pytest.mark.parametrize(("moved", "told"), [((3, 0, 0), 1), (None, 0)])
def test_swap_and_place_warn_when_the_default_prim_has_its_own_transform(
    city, tmp_path, warnings, monkeypatch, button, moved, told
):
    box = _tallest(city, 3)[-1]
    asset = usda(tmp_path / "off.usda", (box.width, box.depth, box.height), moved=moved)
    monkeypatch.setattr(cmds, "fileDialog2", lambda **_: [asset])
    cmds.select(draw.boxes(city)[box.lot_id])
    dict(ui.BUTTONS)[button]()
    assert len(placements.find(city)) == 3
    assert len(warnings) == told
    assert all("off.usda" in w and "transform of its own" in w for w in warnings)


def test_an_asset_the_export_couldnt_reference_is_refused(city, tmp_path):
    loose = tmp_path / "loose.usda"
    loose.write_text('#usda 1.0\n\ndef Xform "Tower"\n{\n}\n')
    with pytest.raises(CityError, match="loose.usda has no defaultPrim"):
        placements.place(city, str(loose))


def test_a_city_with_no_assets_opens_and_exports_without_reading_any(tmp_path, warnings):
    cmds.currentUnit(linear="m")
    curve = cmds.circle(normal=(0, 1, 0), radius=60, constructionHistory=False)[0]
    city, _ = scene.create_city(curve)
    _save(tmp_path)
    _reopen(tmp_path)
    _assert_the_export_hides_the_same(city, tmp_path / "out")
    assert warnings == []


def _stage_of(placement):
    (shape,) = cmds.ls(placement, dag=True, type="mayaUsdProxyShape", long=True)
    return shape


@pytest.mark.parametrize("change", REPUBLISHED, ids=["bigger", "bigger in cm, Z up"])
def test_a_stage_relinked_to_another_file_is_read_and_undo_reads_the_old(city, tmp_path, change):
    before = _hidden(city)
    first = placements.find(city)[0]
    other = str(usda(tmp_path / "other.usda", **change))
    cmds.setAttr(f"{_stage_of(first)}.filePath", other, type="string")
    live.tick()  # the relink alone must have dirtied the city
    assert _hidden(city) > before
    assert Path(cmds.getAttr(f"{first}.asset")) == Path(other)
    assert cmds.getAttr(f"{first}.extent") == pytest.approx([-30, 30, -30, 30, 30])
    _assert_the_export_hides_the_same(city, tmp_path / "out")
    cmds.undo()
    live.tick()
    assert _hidden(city) == before
    assert cmds.getAttr(f"{first}.extent") == pytest.approx([-2, 2, -2, 2, 10])


def test_a_stage_relinked_to_a_file_the_city_cant_use_is_refused(city, tmp_path):
    first = placements.find(city)[0]
    (tmp_path / "broken.usda").write_text("not USD")
    cmds.setAttr(f"{_stage_of(first)}.filePath", str(tmp_path / "broken.usda"), type="string")
    with pytest.raises(CityError, match="broken.usda"):
        scene.redraw(city)


def test_a_placement_made_before_its_file_was_linked_still_redraws(city, tmp_path):
    first = placements.find(city)[0]
    file = f"{_stage_of(first)}.filePath"
    (linked,) = cmds.listConnections(file, source=False, plugs=True)
    cmds.disconnectAttr(file, linked)
    before = _hidden(city)
    _onto(first, _tallest(city, 4)[-1])
    assert scene.redraw(city) == []
    assert _hidden(city) != before
    _assert_the_export_hides_the_same(city, tmp_path / "out")
