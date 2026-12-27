"""C8: cityLayoutPlugin.py loads the C++ node when it's built, and scenes swap between the nodes.

tools/maya_tests.py runs every Maya test twice, once with CITYLAYOUT_NODE=python and once with
the C++ node, so the rest of tests_maya/ checks the tool on both.
"""

import os
import subprocess
import sys
from pathlib import Path

import pytest
from drawn import layout
from maya import cmds

from citymaya import scene
from citymaya.rules import CityError

ROOT = Path(__file__).resolve().parent.parent
NODES = ["python", "cpp"]


def _is_cpp(city):
    return cmds.attributeQuery("ok", node=city, exists=True)


def _load(node, monkeypatch):
    """A new scene with cityLayoutPlugin.py loaded again, asked for the `node`."""
    cmds.file(new=True, force=True)
    cmds.unloadPlugin("cityLayoutPlugin")
    monkeypatch.setenv("CITYLAYOUT_NODE", node)
    cmds.loadPlugin("cityLayoutPlugin")


def _city():
    curve = cmds.circle(normal=(0, 1, 0), radius=150, sections=16, constructionHistory=False)[0]
    cmds.move(30, 0, -12, f"{curve}.cv[3]", relative=True)
    city, _ = scene.create_city(curve)
    cmds.setAttr(f"{city}.seed", 7)
    cmds.setAttr(f"{city}.block_size", 23.5)
    return city


def _save(tmp_path, kind):
    path = tmp_path / ("city.ma" if kind == "mayaAscii" else "city.mb")
    cmds.file(rename=str(path))
    cmds.file(save=True, type=kind)
    return path


def test_the_run_uses_the_node_it_was_asked_for():
    asked = os.environ.get("CITYLAYOUT_NODE") == "python"
    assert _is_cpp(cmds.createNode("cityLayout")) != asked


@pytest.mark.parametrize("node", NODES)
def test_the_plugin_loads_the_node_asked_for(monkeypatch, node):
    _load(node, monkeypatch)
    assert _is_cpp(cmds.createNode("cityLayout")) == (node == "cpp")
    assert cmds.pluginInfo("cityLayout", query=True, loaded=True) == (node == "cpp")


@pytest.mark.parametrize("node", NODES)
def test_the_plugin_unloads_with_the_node_it_loaded(monkeypatch, node):
    _load(node, monkeypatch)
    cmds.unloadPlugin("cityLayoutPlugin")
    assert not cmds.pluginInfo("cityLayout", query=True, loaded=True)
    assert "cityLayout" not in (cmds.allNodeTypes() or [])


@pytest.mark.parametrize("node", NODES)
def test_a_saved_scene_names_cityLayoutPlugin(tmp_path, monkeypatch, node):
    _load(node, monkeypatch)
    _city()
    lines = _save(tmp_path, "mayaAscii").read_text().splitlines()
    assert any(line.startswith("requires") and '"cityLayoutPlugin.py"' in line for line in lines)


def test_scene_layout_reads_the_cpp_nodes_outputs_and_equals_generate(monkeypatch):
    _load("cpp", monkeypatch)
    city = _city()
    assert _is_cpp(city)
    assert scene.layout(city) == layout(city)
    cmds.setAttr(f"{city}.block_size", -1)
    with pytest.raises(CityError, match="block_size must be"):
        scene.layout(city)


@pytest.mark.parametrize("kind", ["mayaAscii", "mayaBinary"])
@pytest.mark.parametrize(("saved", "opened"), [("python", "cpp"), ("cpp", "python")])
def test_a_scene_saved_with_one_node_opens_with_the_other(
    tmp_path, monkeypatch, saved, opened, kind
):
    _load(saved, monkeypatch)
    before = scene.layout(_city())
    path = _save(tmp_path, kind)
    _load(opened, monkeypatch)
    cmds.file(str(path), open=True, force=True)
    assert _is_cpp("city") == (opened == "cpp")
    assert scene.layout("city") == before
    assert scene.layout("city").boxes


OPEN = """
import sys
import maya.standalone
maya.standalone.initialize()
from maya import cmds
from citymaya import scene
from citymaya.rules import CityError
cmds.file(sys.argv[1], open=True, force=True)
print("RESULT", cmds.nodeType("city"), cmds.attributeQuery("ok", node="city", exists=True),
      cmds.getAttr("city.block_size"), len(scene.layout("city").boxes))
"""


@pytest.mark.parametrize("kind", ["mayaAscii", "mayaBinary"])
@pytest.mark.parametrize("saved", NODES)
def test_a_saved_scene_opens_as_the_python_node_where_nothing_is_built(
    tmp_path, monkeypatch, saved, kind
):
    _load(saved, monkeypatch)
    boxes = len(scene.layout(_city()).boxes)
    path = _save(tmp_path, kind)
    modules = tmp_path / "modules"  # the repo's module, without build/plug-ins on the plug-in path
    modules.mkdir()
    (modules / "citylayout.mod").write_text(
        f"+ MAYAVERSION:2027 citylayout 0.1 {ROOT}\nPYTHONPATH +:= src\n"
    )
    env = os.environ | {"MAYA_MODULE_PATH": str(modules), "CITYLAYOUT_NODE": "python"}
    env.pop("MAYA_PLUG_IN_PATH", None)
    done = subprocess.run(
        [sys.executable, "-c", OPEN, str(path)], env=env, capture_output=True, text=True
    )
    result = [line for line in done.stdout.splitlines() if line.startswith("RESULT")]
    assert result == [f"RESULT cityLayout False 23.5 {boxes}"], done.stdout + done.stderr


def test_a_cpp_scene_opened_on_the_python_node_leaves_the_mll_unloaded(tmp_path, monkeypatch):
    _load("cpp", monkeypatch)
    _city()
    path = _save(tmp_path, "mayaAscii")
    _load("python", monkeypatch)
    cmds.file(str(path), open=True, force=True)  # names the .mll, which refuses: the type is taken
    assert not cmds.pluginInfo("cityLayout", query=True, loaded=True)
    assert not _is_cpp("city")
    _load("cpp", monkeypatch)
    assert _is_cpp(cmds.createNode("cityLayout"))
