"""M3: redrawing an existing city, bad input, Refit grid."""

import pytest
from drawn import assert_drawn, grid_angle, layout, usda
from maya import cmds
from maya.api import OpenMaya as om

from citylayout import Params, generate
from citymaya import draw, live, placements, scene
from citymaya.rules import CityError


@pytest.fixture(params=["m", "cm"])
def city(request):
    cmds.currentUnit(linear=request.param)
    curve = cmds.circle(normal=(0, 1, 0), radius=150, sections=16, constructionHistory=False)[0]
    return scene.create_city(curve)[0]


def _curve(city):
    return cmds.listConnections(f"{city}.outline", destination=False)[0]


def _state(city):
    """What the artist sees: each box's visibility and place, and the ground."""
    boxes = {
        lot_id: (
            cmds.getAttr(f"{node}.visibility"),
            *(v for a in "trs" for v in cmds.getAttr(f"{node}.{a}")[0]),
        )
        for lot_id, node in draw.boxes(city).items()
    }
    ground = cmds.listRelatives(draw.streets(city), parent=True, fullPath=True)[0]
    return boxes, cmds.getAttr(f"{ground}.visibility"), cmds.polyEvaluate(ground, face=True)


def test_a_redraw_hides_shows_and_adds_boxes_never_deleting_one(city):
    first = set(draw.boxes(city))
    cmds.scale(0.6, 1, 0.6, _curve(city))
    assert scene.redraw(city) == []
    assert_drawn(city, layout(city))
    assert set(draw.boxes(city)) == first  # fewer shown, none deleted
    cmds.scale(1.3, 1, 1.3, _curve(city))
    scene.redraw(city)
    assert_drawn(city, layout(city))
    assert set(draw.boxes(city)) > first  # more lots: new boxes added


def test_a_redraw_uses_the_nodes_settings(city):
    cmds.setAttr(f"{city}.seed", 9)
    cmds.setAttr(f"{city}.block_size", 30.0)
    scene.redraw(city)
    assert_drawn(city, layout(city, Params(seed=9, block_size=30.0)))


def test_a_redraw_adds_no_undo_step(city):
    before = set(draw.boxes(city))
    cmds.scale(1.3, 1, 1.3, _curve(city))
    scene.redraw(city)
    assert set(draw.boxes(city)) > before  # the redraw added boxes
    cmds.undo()  # undoes the scale, not the redraw
    assert cmds.getAttr(f"{_curve(city)}.scale")[0] == pytest.approx((1.0, 1.0, 1.0))


def _open_curve(city):
    curve = cmds.curve(degree=1, point=[(0, 0, 0), (100, 0, 0), (100, 0, 100)])
    shape = cmds.listRelatives(curve, shapes=True, fullPath=True)[0]
    cmds.connectAttr(f"{shape}.worldSpace[0]", f"{city}.outline", force=True)


def _crossing_curve(city):
    cv = f"{_curve(city)}.cv[4]"
    x, _, z = cmds.pointPosition(cv, world=True)
    cmds.move(-2 * x, 0, -2 * z, cv, absolute=True, worldSpace=True)


def _bad_setting(city):
    cmds.setAttr(f"{city}.block_size", -5.0)


@pytest.mark.parametrize(
    ("break_input", "message"),
    [(_open_curve, "closed"), (_crossing_curve, "crosses itself"), (_bad_setting, "block_size")],
)
def test_bad_input_keeps_the_last_good_city_and_it_recovers(city, break_input, message):
    good = _state(city)
    curve = _curve(city)
    cmds.undoInfo(openChunk=True)
    break_input(city)
    cmds.undoInfo(closeChunk=True)
    with pytest.raises(CityError, match=message):
        scene.redraw(city)
    assert _state(city) == good
    cmds.undo()  # the artist fixes the input
    assert _curve(city) == curve
    scene.redraw(city)
    _same(_state(city), good)


def test_a_too_small_outline_hides_everything_names_block_size_and_recovers(city):
    good = _state(city)
    cmds.scale(0.03, 1, 0.03, _curve(city))
    warnings = scene.redraw(city)
    assert any("block_size" in w for w in warnings)
    assert_drawn(city, layout(city))  # nothing shown
    cmds.scale(1, 1, 1, _curve(city))  # cmds.scale sets the scale, it does not multiply
    scene.redraw(city)
    _same(_state(city), good)


def _same(state, good):
    boxes, ground_visible, faces = state
    good_boxes, good_ground, good_faces = good
    assert (ground_visible, faces) == (good_ground, good_faces)
    assert boxes.keys() == good_boxes.keys()
    for lot_id, (visible, *place) in boxes.items():
        assert visible == good_boxes[lot_id][0]
        assert tuple(place) == pytest.approx(good_boxes[lot_id][1:])


def _pull_out_a_cv(city):
    cv = f"{_curve(city)}.cv[2]"
    x, _, z = cmds.pointPosition(cv, world=True)
    cmds.move(1.3 * x, 0, 1.3 * z, cv, absolute=True, worldSpace=True)


def test_a_curve_edit_keeps_thegrid_angle(city):
    angle = grid_angle(city)
    _pull_out_a_cv(city)
    assert generate(scene.outline(city), scene.centers(city)).angle != pytest.approx(angle)
    scene.redraw(city)
    assert grid_angle(city) == angle
    assert_drawn(city, layout(city))


def test_refit_grid_turns_to_the_generators_choice_and_one_undo_puts_it_back(city):
    angle = grid_angle(city)
    _pull_out_a_cv(city)
    scene.redraw(city)
    scene.refit_grid(city)
    chosen = generate(scene.outline(city), scene.centers(city), scene.params(city))
    assert grid_angle(city) == pytest.approx(chosen.angle)
    assert_drawn(city, chosen)
    cmds.undo()
    assert grid_angle(city) == pytest.approx(angle)


def test_refit_grid_refuses_bad_input_and_changes_nothing(city):
    angle, good = grid_angle(city), _state(city)
    _bad_setting(city)
    with pytest.raises(CityError, match="block_size"):
        scene.refit_grid(city)
    assert (grid_angle(city), _state(city)) == (angle, good)


def test_redo_of_create_city_brings_the_whole_city_back():
    cmds.currentUnit(linear="m")
    curve = cmds.circle(normal=(0, 1, 0), radius=150, sections=16, constructionHistory=False)[0]
    city, _ = scene.create_city(curve)
    good = _state(city)
    cmds.undo()
    cmds.redo()
    _same(_state(city), good)
    mesh = om.MFnMesh(om.MSelectionList().add(draw.streets(city)).getDagPath(0))
    assert mesh.numPolygons == len(layout(city).blocks)


def _shown(monkeypatch):
    live.tick()  # Create city's own redraw
    shown = []
    monkeypatch.setattr(live.cmds, "warning", shown.append)
    return shown


def test_a_deleted_cube_stops_a_redraw_that_needs_a_new_box_until_undone(city, monkeypatch):
    shown = _shown(monkeypatch)
    cmds.delete("cityBoxes|cityBox")
    cmds.setAttr(f"{city}.block_size", 15)  # smaller blocks: lots with no box yet
    with pytest.raises(CityError, match=r"hidden cube cityBox was deleted: undo the delete$"):
        scene.redraw(city)
    live.tick()
    assert len(shown) == 1 and "cityBox was deleted" in shown[0]
    cmds.undo(), cmds.undo()  # the setting, then the delete
    cmds.setAttr(f"{city}.block_size", 15)
    assert scene.redraw(city) == []
    assert_drawn(city, layout(city))


def test_a_deleted_cube_stops_no_redraw_that_needs_no_new_box(city, monkeypatch):
    shown = _shown(monkeypatch)
    cmds.delete("cityBoxes|cityBox")
    cmds.scale(0.6, 1, 0.6, _curve(city))  # fewer lots, all with boxes already
    live.tick()
    assert shown == []
    assert_drawn(city, layout(city))


@pytest.mark.parametrize(
    ("node", "named"), [("cityBoxes", "boxes group"), ("cityStreets", "street ground")]
)
def test_a_deleted_drawing_warns_how_to_recover(city, monkeypatch, node, named):
    shown = _shown(monkeypatch)
    cmds.delete(node)
    cmds.setAttr(f"{city}.block_size", 18)
    live.tick()
    assert shown == [f"{city}: the city's {named} was deleted: undo the delete"]


def test_a_deleted_curve_warns_and_undoing_the_delete_recovers(city, monkeypatch):
    shown, good = _shown(monkeypatch), _state(city)
    cmds.delete(_curve(city))
    live.tick()
    assert shown == [f"{city}: the city's curve was deleted: undo the delete"]
    assert _state(city) == good
    with pytest.raises(CityError, match="curve was deleted"):
        scene.add_center(city)  # a button gets the same refusal
    cmds.undo()
    cmds.setAttr(f"{city}.block_size", 30.0)
    live.tick()
    assert len(shown) == 1
    assert_drawn(city, layout(city, Params(block_size=30.0)))


@pytest.mark.parametrize("node", ["box", "cityStreets"])
def test_a_locked_visibility_is_refused_by_name_before_any_box_changes(city, node):
    node = sorted(draw.boxes(city).values())[-1] if node == "box" else node
    cmds.setAttr(f"{node}.visibility", lock=True)
    good = _state(city)
    cmds.setAttr(f"{city}.block_size", 30.0)
    with pytest.raises(CityError, match=f"{node.split('|')[-1]}'s visibility is locked"):
        scene.redraw(city)
    assert _state(city) == good
    cmds.setAttr(f"{node}.visibility", lock=False)
    scene.redraw(city)
    assert_drawn(city, layout(city))


@pytest.mark.parametrize(
    "pin, channel",
    [
        (lambda node: cmds.setAttr(f"{node}.translateX", lock=True), "translate"),
        (lambda node: cmds.setKeyframe(node, attribute="rotateY"), "rotate"),
        (lambda node: cmds.setAttr(f"{node}.scaleZ", lock=True), "scale"),
    ],
    ids=["locked translateX", "keyed rotateY", "locked scaleZ"],
)
def test_a_pinned_box_channel_is_refused_by_name_before_any_box_changes(city, pin, channel):
    node = sorted(draw.boxes(city).values())[-1]
    pin(node)
    good = _state(city)
    cmds.setAttr(f"{city}.grid_angle", cmds.getAttr(f"{city}.grid_angle") + 20)
    name = node.split("|")[-1]
    with pytest.raises(CityError, match=f"{name}'s {channel} is locked or connected"):
        scene.redraw(city)
    assert _state(city) == good


@pytest.fixture
def groups(city, tmp_path):
    """The city's groups and its paint ground, each made: {name: node}."""
    size = 1 if cmds.currentUnit(query=True, linear=True) == "m" else 0.01
    placements.place(city, usda(tmp_path / "hall.usda", (6.0, 6.0, 10.0), size))
    scene.paint_ground(city)
    scene.redraw(city)
    return {name: cmds.ls(name, long=True)[0] for name in GROUPS}


GROUPS = ("cityBoxes", "cityStreets", "cityPlacements", "cityGround")
WHOLE = (
    *("translate", "rotate", "scale", "shear", "rotateAxis", "rotatePivot", "scalePivot"),
    *("rotatePivotTranslate", "scalePivotTranslate", "offsetParentMatrix", "inheritsTransform"),
)


def test_the_citys_groups_lock_their_whole_transform(groups):
    for name, node in groups.items():
        unlocked = [a for a in WHOLE if not cmds.getAttr(f"{node}.{a}", lock=True)]
        assert unlocked == [], name


@pytest.mark.parametrize("name", GROUPS)
def test_a_group_moved_by_its_offset_matrix_stops_the_city_by_name(city, groups, name):
    node = groups[name]
    cmds.setAttr(f"{node}.offsetParentMatrix", lock=False)
    moved = [1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, 0, 50, 0, 0, 1]
    cmds.setAttr(f"{node}.offsetParentMatrix", moved, type="matrix")
    good = _state(city)
    cmds.setAttr(f"{city}.block_size", 30.0)
    with pytest.raises(CityError, match=f"{name} was moved or parented: undo that"):
        scene.redraw(city)
    assert _state(city) == good


@pytest.mark.parametrize("name", GROUPS)
def test_a_group_parented_under_a_moved_one_stops_the_city_by_name(city, groups, name):
    holder = cmds.createNode("transform", name="holder")
    cmds.setAttr(f"{holder}.translateX", 50)
    cmds.parent(groups[name], holder)
    with pytest.raises(CityError, match=f"{name} was moved or parented: undo that"):
        scene.redraw(city)
    cmds.undo()
    scene.redraw(city)
