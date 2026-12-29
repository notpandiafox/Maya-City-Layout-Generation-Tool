"""U10: the headless regenerate, tools/regenerate.py (USD spec rules 15-18)."""

import importlib.util
from dataclasses import replace
from pathlib import Path

import pytest
from maya import cmds
from pxr import Usd, UsdGeom

from citymaya import scene
from cityusd import Placement, write_city
from cityusd.layout import lot_center

ROOT = Path(__file__).resolve().parent.parent
ASSET = ROOT / "tests_usd" / "assets" / "tower_m_yup.usda"
_spec = importlib.util.spec_from_file_location("regenerate", ROOT / "tools" / "regenerate.py")
regenerate = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(regenerate)


def _layout(city):
    return scene.layout(city)


def _lots(layout):
    return {lot.id: lot for lot in layout.lots}


@pytest.fixture
def city(tmp_path):
    """A saved scene with a city, its layout now and after block_size goes to 30."""
    cmds.currentUnit(linear="m")
    curve = cmds.circle(normal=(0, 1, 0), radius=150, sections=16, constructionHistory=False)[0]
    city = scene.create_city(curve)[0]
    before = _layout(city)
    cmds.setAttr(f"{city}.block_size", 30.0)
    after = _layout(city)
    cmds.setAttr(f"{city}.block_size", 20.0)
    path = tmp_path / "city.ma"
    cmds.file(rename=str(path))
    cmds.file(save=True, type="mayaAscii")
    return city, path, before, after


def _export(folder, city, layout, *placements):
    write_city(folder, layout, scene.params(city), placements, roads=scene.roads(city))


def _on(lot, name="tower", **changes):
    x, z = lot_center(lot)
    return Placement(name, str(ASSET), (x + 1.0, 0.0, z - 2.0), 30.0, (lot.id,), False, **changes)


def _set_and_save(city, path, **settings):
    for name, value in settings.items():
        cmds.setAttr(f"{city}.{name}", value)
    cmds.file(save=True, type="mayaAscii")
    return str(path)


def _world(folder, path):
    stage = Usd.Stage.Open(str(folder / "city.usda"))
    assert stage.GetCompositionErrors() == []
    return tuple(UsdGeom.XformCache().GetLocalToWorldTransform(stage.GetPrimAtPath(path))[3])[:3]


def test_a_setting_change_moves_unlocked_placements_and_never_touches_placements_usda(
    city, tmp_path
):
    city, path, before, after = city
    kept, moved = _lots(before), _lots(after)
    lot_id = next(i for i in kept if i in moved and lot_center(kept[i]) != lot_center(moved[i]))
    folder = tmp_path / "usd"
    unlocked = _on(kept[lot_id])
    locked = replace(_on(kept[lot_id], name="locked"), locked=True)
    _export(folder, city, before, unlocked, locked)
    placements = (folder / "placements.usda").read_bytes()
    layout = (folder / "layout.usda").read_bytes()

    assert regenerate.main([_set_and_save(city, path, block_size=30.0), str(folder)]) == 0

    assert (folder / "placements.usda").read_bytes() == placements
    assert (folder / "layout.usda").read_bytes() != layout
    (ox, oz), (nx, nz) = lot_center(kept[lot_id]), lot_center(moved[lot_id])
    x, y, z = unlocked.translate
    assert _world(folder, f"/City/Lots/{lot_id}/tower") == pytest.approx(
        (x + nx - ox, y, z + nz - oz)
    )
    assert _world(folder, "/City/Placements/locked") == pytest.approx(locked.translate)


def test_the_regenerated_layers_are_what_the_scene_gives(city, tmp_path):
    city, path, before, after = city
    _export(tmp_path / "b", city, before)
    saved = _set_and_save(city, path, block_size=30.0)
    _export(tmp_path / "a", city, after)  # what Export USD would write now
    assert regenerate.main([saved, str(tmp_path / "b")]) == 0
    for name in ("layout.usda", "streets.usda"):
        assert (tmp_path / "b" / name).read_bytes() == (tmp_path / "a" / name).read_bytes()


def test_the_regenerated_streets_have_the_scenes_road_settings(city, tmp_path):
    city, path, before, _ = city
    for folder in ("a", "b"):
        _export(tmp_path / folder, city, before)
    old = (tmp_path / "b" / "streets.usda").read_bytes()
    saved = _set_and_save(city, path, curb_height=0.25, corner_radius=0.0)
    _export(tmp_path / "a", city, before)  # what Export USD would write now
    assert regenerate.main([saved, str(tmp_path / "b")]) == 0
    a, b = (
        {file.name: file.read_bytes() for file in (tmp_path / folder).iterdir()}
        for folder in ("a", "b")
    )
    assert a == b and b["streets.usda"] != old


def test_a_bad_road_setting_exits_with_1_names_it_and_changes_no_file(city, tmp_path, capsys):
    city, path, before, _ = city
    _export(tmp_path / "usd", city, before)
    files = {p.name: p.read_bytes() for p in (tmp_path / "usd").iterdir()}
    saved = _set_and_save(city, path, crown_height=-1.0)
    assert regenerate.main([saved, str(tmp_path / "usd")]) == 1
    assert {p.name: p.read_bytes() for p in (tmp_path / "usd").iterdir()} == files
    assert "crown_height must be" in capsys.readouterr().err


def test_a_lost_lot_exits_with_1_names_it_and_changes_no_file(city, tmp_path, capsys):
    city, path, before, after = city
    lot_id = next(i for i in _lots(before) if i not in _lots(after))
    folder = tmp_path / "usd"
    _export(folder, city, before, _on(_lots(before)[lot_id]))
    files = {p.name: p.read_bytes() for p in folder.iterdir()}

    assert regenerate.main([_set_and_save(city, path, block_size=30.0), str(folder)]) == 1

    assert {p.name: p.read_bytes() for p in folder.iterdir()} == files
    error = capsys.readouterr().err
    assert "tower" in error and lot_id in error


def test_city_usda_is_written_only_when_missing(city, tmp_path):
    city, path, before, _ = city
    folder = tmp_path / "usd"
    _export(folder, city, before)
    root = folder / "city.usda"
    edited = root.read_bytes() + b"\n"
    root.write_bytes(edited)
    assert regenerate.main([str(path), str(folder)]) == 0
    assert root.read_bytes() == edited

    root.unlink()
    assert regenerate.main([str(path), str(folder)]) == 0
    assert root.read_bytes() == edited[:-1]


def test_a_scene_with_no_city_exits_with_1(tmp_path, capsys):
    path = tmp_path / "empty.ma"
    cmds.file(rename=str(path))
    cmds.file(save=True, type="mayaAscii")
    assert regenerate.main([str(path), str(tmp_path / "usd")]) == 1
    assert "no city" in capsys.readouterr().err
    assert not (tmp_path / "usd").exists()


def test_an_export_in_another_unit_exits_with_1_and_changes_no_file(city, tmp_path, capsys):
    city, path, before, _ = city  # the scene is in meters
    folder = tmp_path / "usd"
    write_city(folder, before, scene.params(city), meters_per_unit=0.01)  # exported in cm
    files = {p.name: p.read_bytes() for p in folder.iterdir()}

    assert regenerate.main([str(path), str(folder)]) == 1

    assert {p.name: p.read_bytes() for p in folder.iterdir()} == files
    assert "unit" in capsys.readouterr().err


def test_a_folder_that_was_never_exported_exits_with_1(city, tmp_path, capsys):
    _, path, _, _ = city
    assert regenerate.main([str(path), str(tmp_path / "usd")]) == 1
    assert "placements.usda" in capsys.readouterr().err


def test_a_scene_that_does_not_exist_exits_with_1(tmp_path, capsys):
    assert regenerate.main([str(tmp_path / "gone.ma"), str(tmp_path / "usd")]) == 1
    assert "gone.ma" in capsys.readouterr().err
