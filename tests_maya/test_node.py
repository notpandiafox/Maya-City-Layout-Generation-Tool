"""M1: the module file, the plug-in and the cityLayout node."""

import os
from dataclasses import fields
from pathlib import Path

import pytest
from maya import cmds

from citylayout import Params
from citylayout.roads import KIT_SHAPES, RoadParams

ROOT = Path(__file__).resolve().parent.parent
EXTRA = {"fit_tolerance": 0.25, "grid_angle": 0.0}  # the node's settings beyond Params


def test_the_module_file_puts_src_on_mayas_python_path():
    paths = [Path(p).resolve() for p in os.environ.get("PYTHONPATH", "").split(os.pathsep) if p]
    assert ROOT / "src" in paths


def test_the_plugin_is_found_by_name_through_the_module_file():
    assert cmds.pluginInfo("cityLayoutPlugin", query=True, loaded=True)
    path = Path(cmds.pluginInfo("cityLayoutPlugin", query=True, path=True)).resolve()
    assert path == ROOT / "plug-ins" / "cityLayoutPlugin.py"


def test_the_city_node_has_one_attribute_per_setting_with_its_default():
    node = cmds.createNode("cityLayout")
    expected = {f.name: getattr(Params(), f.name) for f in fields(Params)} | EXTRA
    expected |= {f.name: getattr(RoadParams(), f.name) for f in fields(RoadParams)}
    assert {name: cmds.getAttr(f"{node}.{name}") for name in expected} == pytest.approx(expected)
    for name, value in expected.items():
        kind = "long" if isinstance(value, int) else "double"
        assert cmds.getAttr(f"{node}.{name}", type=True) == kind, name


def test_the_city_node_has_an_empty_text_attribute_per_road_shape():
    node = cmds.createNode("cityLayout")
    assert len(KIT_SHAPES) == 7
    for shape in KIT_SHAPES:
        assert cmds.getAttr(f"{node}.road_{shape}", type=True) == "string"
        assert not cmds.getAttr(f"{node}.road_{shape}")


@pytest.mark.parametrize("kind", ["mayaAscii", "mayaBinary"])
def test_settings_survive_save_and_reopen(tmp_path, kind):
    node = cmds.createNode("cityLayout", name="city")
    changed = {
        "block_size": 33.5,
        "lots_per_side": 3,
        "seed": 42,
        "grid_angle": 12.5,
        "curb_height": 0.2,
    }
    for name, value in changed.items():
        cmds.setAttr(f"{node}.{name}", value)
    path = tmp_path / ("city.ma" if kind == "mayaAscii" else "city.mb")
    cmds.file(rename=str(path))
    cmds.file(save=True, type=kind)
    cmds.file(new=True, force=True)
    cmds.file(str(path), open=True, force=True)
    assert {name: cmds.getAttr(f"city.{name}") for name in changed} == changed


def test_the_plugin_unloads_and_loads_again():
    cmds.unloadPlugin("cityLayoutPlugin")
    assert not cmds.pluginInfo("cityLayoutPlugin", query=True, loaded=True)
    cmds.loadPlugin("cityLayoutPlugin")
    assert cmds.objExists(cmds.createNode("cityLayout"))
