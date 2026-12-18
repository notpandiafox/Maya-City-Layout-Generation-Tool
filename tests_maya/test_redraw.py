"""M3: redrawing an existing city, bad input, Refit grid."""

import pytest
from maya import cmds
from maya.api import OpenMaya as om

from citylayout import Params, generate
from citymaya import draw, scene
from citymaya.rules import CityError, box_transform


@pytest.fixture(params=["m", "cm"])
def city(request):
    cmds.currentUnit(linear=request.param)
    curve = cmds.circle(normal=(0, 1, 0), radius=150, sections=16, constructionHistory=False)[0]
    return scene.create_city(curve)[0]


def _curve(city):
    return cmds.listConnections(f"{city}.outline", destination=False)[0]


def _grid_angle(city):
    return cmds.getAttr(f"{city}.grid_angle")


def _layout(city, params=None):
    """What generate() gives for the city's inputs, at its stored grid angle."""
    params = params or scene.params(city)
    return generate(scene.outline(city), scene.centers(city), params, angle=_grid_angle(city))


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


def _assert_drawn(city, layout):
    boxes = draw.boxes(city)
    shown = {lot_id for lot_id, node in boxes.items() if cmds.getAttr(f"{node}.visibility")}
    assert shown == {box.lot_id for box in layout.boxes}
    for box in layout.boxes:
        node = boxes[box.lot_id]
        translate, rotate, scale = box_transform(box)
        assert cmds.getAttr(f"{node}.translate")[0] == pytest.approx(translate)
        assert cmds.getAttr(f"{node}.rotate")[0] == pytest.approx(rotate)
        assert cmds.getAttr(f"{node}.scale")[0] == pytest.approx(scale)
        _, y0, _, _, y1, _ = cmds.exactWorldBoundingBox(node)
        assert (y0, y1) == pytest.approx((0.0, box.height), abs=1e-6)
    ground = cmds.listRelatives(draw.streets(city), parent=True, fullPath=True)[0]
    assert cmds.getAttr(f"{ground}.visibility") == bool(layout.blocks)
    if layout.blocks:
        assert cmds.polyEvaluate(ground, face=True) == len(layout.blocks)


def test_a_redraw_hides_shows_and_adds_boxes_never_deleting_one(city):
    first = set(draw.boxes(city))
    cmds.scale(0.6, 1, 0.6, _curve(city))
    assert scene.redraw(city) == []
    _assert_drawn(city, _layout(city))
    assert set(draw.boxes(city)) == first  # fewer shown, none deleted
    cmds.scale(1.3, 1, 1.3, _curve(city))
    scene.redraw(city)
    _assert_drawn(city, _layout(city))
    assert set(draw.boxes(city)) > first  # more lots: new boxes added


def test_a_redraw_uses_the_nodes_settings(city):
    cmds.setAttr(f"{city}.seed", 9)
    cmds.setAttr(f"{city}.block_size", 30.0)
    scene.redraw(city)
    _assert_drawn(city, _layout(city, Params(seed=9, block_size=30.0)))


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
    _assert_drawn(city, _layout(city))  # nothing shown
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


def test_a_curve_edit_keeps_the_grid_angle(city):
    angle = _grid_angle(city)
    _pull_out_a_cv(city)
    assert generate(scene.outline(city), scene.centers(city)).angle != pytest.approx(angle)
    scene.redraw(city)
    assert _grid_angle(city) == angle
    _assert_drawn(city, _layout(city))


def test_refit_grid_turns_to_the_generators_choice_and_one_undo_puts_it_back(city):
    angle = _grid_angle(city)
    _pull_out_a_cv(city)
    scene.redraw(city)
    scene.refit_grid(city)
    chosen = generate(scene.outline(city), scene.centers(city), scene.params(city))
    assert _grid_angle(city) == pytest.approx(chosen.angle)
    _assert_drawn(city, chosen)
    cmds.undo()
    assert _grid_angle(city) == pytest.approx(angle)


def test_refit_grid_refuses_bad_input_and_changes_nothing(city):
    angle, good = _grid_angle(city), _state(city)
    _bad_setting(city)
    with pytest.raises(CityError, match="block_size"):
        scene.refit_grid(city)
    assert (_grid_angle(city), _state(city)) == (angle, good)


def test_redo_of_create_city_brings_the_whole_city_back():
    cmds.currentUnit(linear="m")
    curve = cmds.circle(normal=(0, 1, 0), radius=150, sections=16, constructionHistory=False)[0]
    city, _ = scene.create_city(curve)
    good = _state(city)
    cmds.undo()
    cmds.redo()
    _same(_state(city), good)
    mesh = om.MFnMesh(om.MSelectionList().add(draw.streets(city)).getDagPath(0))
    assert mesh.numPolygons == len(_layout(city).blocks)
