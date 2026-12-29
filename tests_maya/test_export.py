"""U9: the Export USD button (USD spec rule 14)."""

import math

import pytest
from drawn import layout, usda, where
from maya import cmds
from pxr import Gf, Sdf, Usd, UsdGeom

from citymaya import draw, export, live, placements, scene, ui
from citymaya.rules import CityError, lot_numbers
from cityusd.layout import box_id

FILES = ["city.usda", "layout.usda", "placements.usda", "streets.usda"]


@pytest.fixture
def city(tmp_path):
    """A saved meters scene with a swap, a one-building swap and a free placement moved off
    the middle."""
    cmds.currentUnit(linear="m")
    curve = cmds.circle(normal=(0, 1, 0), radius=150, sections=16, constructionHistory=False)[0]
    city, _ = scene.create_city(curve)
    live.tick()
    by_numbers = {lot_numbers(box.lot_id): box for box in layout(city).boxes}
    block = min(
        ((i, j) for i, j, a, b in by_numbers if all((i, j, a, b) in by_numbers for a in (0, 1)
                                                  for b in (0, 1))),
        key=lambda ij: math.hypot(*by_numbers[(*ij, 0, 0)].center),
    )  # fmt: skip
    nodes = draw.boxes(city)
    node = {(a, b): nodes[by_numbers[(*block, a, b)].lot_id] for a in (0, 1) for b in (0, 1)}
    tower = usda(tmp_path / "tower.usda", (4.0, 2.0, 10.0))
    hall = usda(tmp_path / "hall.usda", (12.0, 6.0, 8.0))
    placements.swap(city, [node[(0, 0)]], tower)
    placements.swap(city, [node[(0, 1)], node[(1, 1)]], hall, one_building=True)
    free = placements.place(city, tower)
    cmds.setAttr(f"{free}.translate", 7.0, 0.0, -11.0)
    cmds.setAttr(f"{free}.rotateY", 33.0)
    live.tick()
    cmds.file(rename=str(tmp_path / "town.ma"))
    cmds.file(save=True, type="mayaAscii")
    return city


def _open(folder):
    stage = Usd.Stage.Open(str(folder / "city.usda"))
    assert stage.GetCompositionErrors() == []
    return stage


def _placed(stage):
    """The exported placements, by the Maya node they came from."""
    return {
        prim.GetAttribute("city:source").Get(): prim
        for prim in stage.Traverse()
        if prim.HasAttribute("city:source")
    }


def test_the_export_folder_is_usd_and_the_scene_name_next_to_the_scene(city, tmp_path):
    assert export.default_folder() == tmp_path / "usd" / "town"


def test_an_unsaved_scene_has_no_export_folder():
    cmds.file(new=True, force=True)
    with pytest.raises(CityError, match="save the scene"):
        export.default_folder()


def test_the_export_opens_and_matches_the_scene(city, tmp_path):
    export.export(city, tmp_path / "out")
    assert sorted(path.name for path in (tmp_path / "out").iterdir()) == FILES
    stage = _open(tmp_path / "out")
    placed = _placed(stage)
    assert sorted(placed) == sorted(placements.find(city))
    cache = UsdGeom.XformCache()
    for node, prim in placed.items():
        *moved, turn = where(node)
        turned = Gf.Matrix4d().SetRotate(Gf.Rotation(Gf.Vec3d(0, 1, 0), turn))
        expected = turned * Gf.Matrix4d().SetTranslate(Gf.Vec3d(*moved))
        actual = cache.GetLocalToWorldTransform(prim)  # meters, Y-up: no unit scale or turn
        for row in range(4):
            assert tuple(actual.GetRow(row)) == pytest.approx(tuple(expected.GetRow(row)), abs=1e-6)
        assert list(prim.GetAttribute("city:lotIds").Get()) == cmds.getAttr(f"{node}.lotIds")
    boxes = UsdGeom.PointInstancer(stage.GetPrimAtPath("/City/Layout/Boxes"))
    hidden = [
        lot_id for lot_id, n in draw.boxes(city).items() if not cmds.getAttr(f"{n}.visibility")
    ]
    assert len(hidden) >= 4  # the swaps' three lots, and what the free tower stands over
    assert list(boxes.GetInvisibleIdsAttr().Get()) == sorted(box_id(i) for i in hidden)


def test_the_export_has_the_citys_road_settings(city, tmp_path):
    cmds.setAttr(f"{city}.curb_height", 0.25)
    cmds.setAttr(f"{city}.sidewalk_width", 2.0)
    export.export(city, tmp_path / "out")
    stage = _open(tmp_path / "out")
    settings = stage.GetPrimAtPath("/City/Streets").GetCustomDataByKey("city:roads")
    assert settings == {
        "sidewalk_width": 2.0,
        "curb_height": 0.25,
        "corner_radius": 1.5,
        "gutter_width": 0.3,
        "crown_height": 0.1,
    }
    block = UsdGeom.Mesh(stage.GetPrimAtPath("/City/Streets/Kit/block/Mesh"))
    assert min(y for _, y, _ in block.GetPointsAttr().Get()) == pytest.approx(-0.25)


def _regroup(city, **moved):
    """Puts the free tower under a group moved this way. Returns the tower's new path."""
    (free,) = [p for p in placements.find(city) if not cmds.getAttr(f"{p}.lotIds")]
    group = cmds.createNode("transform")
    cmds.xform(group, **moved)
    return cmds.ls(cmds.parent(free, group, relative=True), long=True)[0]


def test_an_asset_moved_by_a_parent_exports_where_it_shows(city, tmp_path):
    free = _regroup(city, translation=(20, 3, 5), rotation=(0, 40, 0))
    export.export(city, tmp_path / "out")
    stage = _open(tmp_path / "out")  # kept: a prim dies with its stage
    prim = _placed(stage)[free]
    bound = UsdGeom.BBoxCache(Usd.TimeCode.Default(), ["default"]).ComputeWorldBound(prim)
    box = bound.ComputeAlignedRange()
    assert (*box.min, *box.max) == pytest.approx(cmds.exactWorldBoundingBox(free), abs=1e-3)


def test_the_export_refuses_a_tilted_asset(city, tmp_path):
    _regroup(city, rotation=(10, 0, 0))
    with pytest.raises(CityError, match="is tilted, scaled or sheared"):
        export.export(city, tmp_path / "out")
    assert not (tmp_path / "out").exists()


def test_a_folder_that_cant_be_written_is_refused(city, tmp_path):
    (tmp_path / "out").write_text("a file, not a folder")
    with pytest.raises(CityError, match="out"):
        export.export(city, tmp_path / "out")


def test_the_export_is_refused_while_the_city_is_stopped_on_a_lost_lot(city, tmp_path):
    cmds.setAttr(f"{city}.lots_per_side", 1)  # the swaps' lots (a, b) = (0, 1), (1, 1) are gone
    live.tick()
    with pytest.raises(CityError, match="hall"):
        export.export(city, tmp_path / "out")
    assert not (tmp_path / "out").exists() or list((tmp_path / "out").iterdir()) == []


def test_the_button_asks_for_a_folder_starting_at_the_default(city, tmp_path, monkeypatch):
    asked = []
    chosen = tmp_path / "chosen"

    def dialog(**options):
        # Maya's dialog opens elsewhere if the folder is missing, so it must exist by now.
        assert (tmp_path / "usd" / "town").is_dir()
        asked.append(options)
        return [str(chosen)] if len(asked) > 1 else None  # cancelled, then picked

    monkeypatch.setattr(cmds, "fileDialog2", dialog)
    press = dict(ui.BUTTONS)["Export USD"]
    press()
    assert not chosen.exists()
    press()
    assert sorted(path.name for path in chosen.iterdir()) == FILES
    assert all(options["fileMode"] == 3 for options in asked)  # a folder
    assert all(options["startingDirectory"] == str(tmp_path / "usd" / "town") for options in asked)


def test_the_button_refuses_a_lost_lot_before_asking_for_a_folder(city, monkeypatch):
    shown, asked = [], []
    monkeypatch.setattr(ui.cmds, "warning", shown.append)
    monkeypatch.setattr(cmds, "fileDialog2", lambda **options: asked.append(options))
    cmds.setAttr(f"{city}.lots_per_side", 1)
    live.tick()
    shown.clear()  # the city's own warning that it stopped
    dict(ui.BUTTONS)["Export USD"]()
    assert asked == []
    assert len(shown) == 1 and "hall" in shown[0]


def test_the_button_refuses_a_bad_road_setting_before_asking_for_a_folder(city, monkeypatch):
    shown, asked = [], []
    monkeypatch.setattr(ui.cmds, "warning", shown.append)
    monkeypatch.setattr(cmds, "fileDialog2", lambda **options: asked.append(options))
    cmds.setAttr(f"{city}.gutter_width", -1.0)
    dict(ui.BUTTONS)["Export USD"]()
    assert asked == []
    assert len(shown) == 1 and "gutter_width must be" in shown[0]


@pytest.mark.parametrize(
    "break_hall",
    [
        lambda hall: hall.unlink(),  # FileNotFoundError
        lambda hall: (  # ValueError; reloaded, as USD keeps the file the viewport opened
            hall.write_text(hall.read_text().replace('defaultPrim = "Asset"', "")),
            Sdf.Layer.Find(str(hall)).Reload(force=True),
        ),
    ],
    ids=["deleted", "no defaultPrim"],
)
def test_the_button_warns_when_an_asset_is_broken(city, tmp_path, monkeypatch, break_hall):
    shown = []
    monkeypatch.setattr(ui.cmds, "warning", shown.append)
    monkeypatch.setattr(cmds, "fileDialog2", lambda **_: [str(tmp_path / "out")])
    break_hall(tmp_path / "hall.usda")
    dict(ui.BUTTONS)["Export USD"]()  # a warning, not a raised error
    assert len(shown) == 1 and "hall.usda" in shown[0]
    assert not (tmp_path / "out" / "city.usda").exists()


def test_the_button_warns_when_refused(city, monkeypatch):
    shown = []
    monkeypatch.setattr(ui.cmds, "warning", shown.append)
    cmds.file(new=True, force=True)
    dict(ui.BUTTONS)["Export USD"]()  # no city
    assert len(shown) == 1


def test_a_default_folder_that_cant_be_made_opens_the_dialog_at_the_scene(
    city, tmp_path, monkeypatch
):
    (tmp_path / "usd").write_text("not a folder")  # so usd/town can't be made
    asked = []
    monkeypatch.setattr(cmds, "fileDialog2", lambda **options: asked.append(options))
    dict(ui.BUTTONS)["Export USD"]()  # no raised error
    assert [options["startingDirectory"] for options in asked] == [str(tmp_path)]
