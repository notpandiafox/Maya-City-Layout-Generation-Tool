"""C7: the C++ node, build/plug-ins/cityLayout.mll, computes what the Python generator does.

Each test loads the .mll by itself, without cityLayoutPlugin.py, and compares it with Python's
generate() called directly (scene.layout reads the C++ node's outputs). The .mll must be built
first (see CLAUDE.md): these tests fail without it, they never skip.
"""

from pathlib import Path

import pytest
from drawn import grid_angle
from maya import cmds

from citylayout import LayoutError, generate
from citymaya import scene
from citymaya.node import settings
from citymaya.rules import CityError

MLL = Path(__file__).resolve().parent.parent / "build" / "plug-ins" / "cityLayout.mll"
OUTPUTS = [
    "ok",
    "error_message",
    "angle",
    "fit_angle",
    "lot_ids",
    "lot_corners",
    "lot_influence",
    "box_lot_ids",
    "box_centers",
    "box_widths",
    "box_depths",
    "box_heights",
    "blocks",
]


def _attributes():
    node = cmds.createNode("cityLayout")
    names = cmds.listAttr(node)
    types = {name: cmds.getAttr(f"{node}.{name}", type=True) for name in settings()}
    defaults = {name: cmds.getAttr(f"{node}.{name}") for name in settings()}
    cmds.delete(node)
    return names, types, defaults


@pytest.fixture
def python_node(monkeypatch):
    """listAttr, types and defaults of the Python node, read before it's unloaded."""
    monkeypatch.setenv("CITYLAYOUT_NODE", "python")
    cmds.unloadPlugin("cityLayoutPlugin")
    cmds.loadPlugin("cityLayoutPlugin")
    return _attributes()


@pytest.fixture(autouse=True)
def cpp(python_node):
    assert MLL.exists(), f"build the C++ node first: {MLL} is missing"
    cmds.file(new=True, force=True)
    cmds.unloadPlugin("cityLayoutPlugin")
    cmds.loadPlugin(str(MLL))
    yield
    cmds.file(new=True, force=True)
    cmds.unloadPlugin("cityLayout")


@pytest.fixture(params=["m", "cm"])
def city(request):
    """A city with a turned, moved, uneven curve, two centers and a painted map."""
    cmds.currentUnit(linear=request.param)
    curve = cmds.circle(normal=(0, 1, 0), radius=150, sections=16, constructionHistory=False)[0]
    cmds.move(30, 0, -12, f"{curve}.cv[3]", relative=True)
    cmds.xform(curve, translation=(7.5, 2, -3.25), rotation=(0, 23, 0))
    city, _ = scene.create_city(curve)
    scene.add_center(city)
    cmds.move(60, 0, 40, _centers(city)[1], absolute=True)
    for name, value in (("origin_x", -150), ("origin_z", -160), ("cell", 40), ("columns", 9)):
        cmds.setAttr(f"{city}.map_{name}", value)
    _set_map(city, [(i % 7) / 6 for i in range(9 * 8)])
    return city


def _set_map(city, values):
    """The map as a loaded image leaves it. A redraw copies the image into map_values,
    which is all the C++ node reads, so both are set."""
    for name in ("map_image_values", "map_values"):
        cmds.setAttr(f"{city}.{name}", values, type="doubleArray")


def _centers(city):
    return cmds.listConnections(f"{city}.centers", destination=False)


def _generate(city, angle):
    """Python's generate() on the city's inputs, as the Python node's scene.layout calls it."""
    return generate(
        scene.outline(city), scene.centers(city), scene.params(city), scene.painted_map(city), angle
    )


def _python(city):
    """The outputs, as Python's generate() gives them for the city's inputs."""
    layout = _generate(city, grid_angle(city))
    flat = [c for lot in layout.lots for corner in lot.corners for c in corner]
    return {
        "ok": True,
        "error_message": "",
        "angle": layout.angle,
        "fit_angle": _generate(city, None).angle,
        "lot_ids": [lot.id for lot in layout.lots],
        "lot_corners": flat,
        "lot_influence": [lot.influence for lot in layout.lots],
        "box_lot_ids": [box.lot_id for box in layout.boxes],
        "box_centers": [c for box in layout.boxes for c in box.center],
        "box_widths": [box.width for box in layout.boxes],
        "box_depths": [box.depth for box in layout.boxes],
        "box_heights": [box.height for box in layout.boxes],
        "blocks": [c for block in layout.blocks for corner in block for c in corner],
    }


def _cpp(city):
    """The node's outputs. Reading them is what runs compute."""
    return {name: _get(city, name) for name in OUTPUTS}


def _get(city, name):
    value = cmds.getAttr(f"{city}.{name}")
    if value is None:  # an empty string or array
        return "" if name == "error_message" else []
    return value


def test_the_cpp_node_has_the_python_nodes_inputs_then_its_outputs(python_node):
    names, types, defaults = _attributes()
    assert names == python_node[0] + OUTPUTS
    assert types == python_node[1]
    assert defaults == python_node[2]


def test_a_road_setting_doesnt_compute_the_layout_again(city):
    for name, again in (("curb_height", False), ("corner_radius", False), ("gap", True)):
        assert cmds.getAttr(f"{city}.ok")
        cmds.setAttr(f"{city}.{name}", 0.05)
        assert cmds.isDirty(f"{city}.blocks", datablock=True) is again, name


def test_the_outputs_are_never_saved():
    node = cmds.createNode("cityLayout")
    for name in OUTPUTS:
        assert not cmds.attributeQuery(name, node=node, storable=True), name
        assert not cmds.attributeQuery(name, node=node, writable=True), name


def test_the_outputs_equal_python_generate_on_the_same_inputs(city):
    expected = _python(city)
    assert expected["lot_ids"] and expected["box_lot_ids"]
    assert _cpp(city) == expected  # exactly: same points in, same arithmetic


def test_fit_angle_is_the_angle_generate_picks_now(city):
    cmds.setAttr(f"{city}.grid_angle", grid_angle(city) + 17)
    outputs = _cpp(city)
    assert outputs["fit_angle"] != outputs["angle"]
    assert outputs == _python(city)


@pytest.mark.parametrize(
    "edit",
    [
        lambda city: cmds.move(-40, 0, 25, _centers(city)[0], absolute=True),
        lambda city: cmds.move(-20, 0, 9, f"{_curve(city)}.cv[7]", relative=True),
        lambda city: cmds.rotate(0, 61, 0, _curve(city), absolute=True),
        lambda city: cmds.setAttr(f"{city}.block_size", 26.5),
        lambda city: cmds.setAttr(f"{city}.seed", 11),
        lambda city: cmds.setAttr(f"{city}.grid_angle", 33.0),
        lambda city: _set_map(city, [0.5] * 72),
        lambda city: _set_map(city, []),
    ],
    ids=["center", "cv", "curve turn", "setting", "seed", "angle", "map", "no map"],
)
def test_an_edit_changes_the_outputs_with_no_other_call(city, edit):
    before = _cpp(city)
    edit(city)
    after = _cpp(city)
    assert after != before
    assert after == _python(city)


def _curve(city):
    return cmds.listConnections(f"{city}.outline", destination=False)[0]


def _python_message(city):
    with pytest.raises((LayoutError, CityError)) as refused:
        _generate(city, grid_angle(city))
    return str(refused.value)


@pytest.mark.parametrize(
    "edit",
    [
        lambda city: cmds.setAttr(f"{city}.block_size", -1),
        lambda city: cmds.setAttr(f"{city}.max_height", 1),
        lambda city: cmds.setAttr(f"{city}.map_cell", 0),
    ],
    ids=["block_size", "heights", "map"],
)
def test_bad_input_gives_ok_false_and_keeps_the_last_good_layout(city, edit):
    good = _cpp(city)
    edit(city)
    outputs = _cpp(city)
    assert outputs == good | {"ok": False, "error_message": _python_message(city)}
    cmds.undo()
    assert _cpp(city) == good


def test_an_open_curve_gives_ok_false(city):
    good = _cpp(city)
    curve = cmds.curve(point=[(0, 0, 0), (50, 0, 0), (50, 0, 50), (0, 0, 60)])
    shape = cmds.listRelatives(curve, shapes=True)[0]
    cmds.connectAttr(f"{shape}.worldSpace[0]", f"{city}.outline", force=True)
    assert _cpp(city) == good | {"ok": False, "error_message": _python_message(city)}


def test_a_deleted_center_stops_pulling(city):
    before = _cpp(city)
    cmds.delete(_centers(city)[1])
    after = _cpp(city)
    assert after != before
    assert after == _python(city)
    cmds.undo()
    assert _cpp(city) == before


def test_a_deleted_curve_gives_ok_false_until_undone(city):
    good = _cpp(city)
    cmds.delete(_curve(city))
    assert _cpp(city) == good | {"ok": False, "error_message": _python_message(city)}
    cmds.undo()
    assert _cpp(city) == good
