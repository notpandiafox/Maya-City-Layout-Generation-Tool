"""M14: footprints come from where an asset stands in the world, or the city refuses it by name
(spec req 13)."""

import maya.api.OpenMaya as om
import pytest
from drawn import assert_drawn, layout, usda
from maya import cmds

from citylayout.footprint import covered
from citymaya import draw, live, placed, placements, scene


@pytest.fixture(params=["m", "cm"])
def city(request):
    cmds.currentUnit(linear=request.param)
    curve = cmds.circle(normal=(0, 1, 0), radius=150, sections=16, constructionHistory=False)[0]
    city, _ = scene.create_city(curve)
    live.tick()
    return city


@pytest.fixture
def hall(city, tmp_path):
    """A free placement of a 40 by 10 hall standing off its own origin, so a wrong turn shows."""
    unit = 1.0 if cmds.currentUnit(query=True, linear=True) == "m" else 0.01
    path = tmp_path / "hall.usda"
    usda(path, (40.0, 10.0, 8.0), unit)
    path.write_text(path.read_text().replace("translate = (0,", "translate = (25,"))
    placement = placements.place(city, str(path))
    live.tick()
    return placement


@pytest.fixture
def warnings(monkeypatch):
    shown = []
    monkeypatch.setattr(live.cmds, "warning", shown.append)
    return shown


def _hidden(city):
    boxes = draw.boxes(city).items()
    return {lot_id for lot_id, node in boxes if not cmds.getAttr(f"{node}.visibility")}


def _set(attribute, *value, **kind):
    return lambda hall: cmds.setAttr(f"{hall}.{attribute}", *value, **kind)


def _pivot(hall):
    cmds.xform(hall, rotatePivot=(15, 0, 0))
    cmds.setAttr(f"{hall}.rotateY", 50)


def _offset(turn):
    def edit(hall):
        matrix = om.MTransformationMatrix()
        matrix.setRotation(om.MEulerRotation(*(om.MAngle(a, 2).asRadians() for a in turn)))
        x = om.MDistance.uiToInternal(30)
        matrix.setTranslation(om.MVector(x, 0, 0), om.MSpace.kTransform)
        cmds.setAttr(f"{hall}.offsetParentMatrix", *matrix.asMatrix(), type="matrix")

    return edit


def _under(**moved):
    def edit(hall):
        group = cmds.createNode("transform")
        cmds.xform(group, **moved)
        cmds.parent(hall, group, relative=True)

    return edit


def _group_above(hall):
    group = cmds.group("cityPlacements")
    cmds.xform(group, translation=(30, 0, 5), rotation=(0, 50, 0))


@pytest.mark.parametrize(
    "edit",
    [
        _pivot,
        _set("rotateAxisY", 50),
        _offset((0, 50, 0)),
        _under(translation=(30, 0, 5), rotation=(0, 50, 0)),
        _group_above,
    ],
    ids=["pivot", "rotate axis", "offset matrix", "reparented", "group above"],
)
def test_a_footprint_is_where_the_asset_shows_however_it_was_moved(city, hall, warnings, edit):
    before = _hidden(city)
    edit(hall)
    live.tick()  # the edit alone must have dirtied the city
    assert _hidden(city) != before
    (record,) = placed.read(city)
    x0, _, z0, x1, _, z1 = cmds.exactWorldBoundingBox(record.path)
    xs, zs = zip(*record.corners, strict=True)
    assert (min(xs), min(zs), max(xs), max(zs)) == pytest.approx((x0, z0, x1, z1), abs=1e-3)
    drawn = layout(city)
    hidden = covered(record.corners, drawn.boxes)
    assert_drawn(city, drawn, hidden=hidden)
    assert warnings == []


def _unlocked_scale(hall):
    cmds.setAttr(f"{hall}.scale", lock=False)
    cmds.setAttr(f"{hall}.scaleX", 2)


@pytest.mark.parametrize(
    "edit",
    [
        _set("rotateAxisX", 10),
        _offset((0, 50, 10)),
        _under(scale=(2, 2, 2)),
        _under(shear=(0.5, 0, 0)),
        _under(rotation=(0, 0, 10)),
        _unlocked_scale,
    ],
    ids=["rotate axis", "offset matrix", "scaled", "sheared", "tilted", "unlocked"],
)
def test_a_tilted_scaled_or_sheared_asset_stops_the_city_by_name(city, hall, warnings, edit):
    before = _hidden(city)
    edit(hall)
    live.tick()
    (warning,) = warnings
    assert "hall is tilted, scaled or sheared" in warning
    assert _hidden(city) == before


def test_the_unit_conversion_under_an_asset_cant_be_changed(city, hall):
    (units,) = cmds.listRelatives(hall, children=True, fullPath=True)
    pivots = ("rotatePivotX", "scalePivotX", "rotatePivotTranslateX", "scalePivotTranslateX")
    for attribute in ("shearXY", "rotateAxisX", "inheritsTransform", *pivots):
        with pytest.raises(RuntimeError, match="locked"):
            cmds.setAttr(f"{units}.{attribute}", 0)
    with pytest.raises(RuntimeError, match="locked"):
        _offset((0, 0, 10))(units)


def test_what_the_city_draws_cant_be_moved(city):
    scene.paint_ground(city)
    for node in ("cityBoxes", "cityStreets", "cityGround"):
        for attribute in ("translateX", "rotateY", "scaleZ", "shearXY"):
            with pytest.raises(RuntimeError, match="locked"):
                cmds.setAttr(f"{node}.{attribute}", 3)


def _stage(hall):
    from mayaUsd import ufe

    (shape,) = cmds.ls(hall, dag=True, type="mayaUsdProxyShape", long=True)
    return shape, ufe.getStage(shape)


def _selected(command, *args, **flags):
    def edit(prim):
        cmds.select(prim)
        command(*args, **flags)

    return edit


def _on_the_session_layer(prim):
    shape = prim.split(",")[0]
    session = _stage(shape)[1].GetSessionLayer().identifier
    cmds.mayaUsdEditTarget(shape, edit=True, editTarget=session)
    cmds.select(prim)
    cmds.move(3, 0, 0, relative=True)


EDITS_INSIDE = {
    "move": _selected(cmds.move, 3, 0, 0, relative=True),
    "rotate": _selected(cmds.rotate, 0, 0, 30, relative=True),
    "hide": _selected(cmds.hide),
    "setAttr": lambda prim: cmds.setAttr(f"{prim}.size", 4.0),
    "session layer": _on_the_session_layer,
    "delete": _selected(cmds.delete),  # last: with no lock the others would have no prim left
}


@pytest.mark.parametrize("reopened", [False, True], ids=["placed", "reopened"])
def test_nothing_changes_inside_an_assets_stage(city, hall, tmp_path, reopened):
    if reopened:
        cmds.file(rename=str(tmp_path / "town.ma"))
        cmds.file(save=True, type="mayaAscii")
        cmds.file(new=True, force=True)
        cmds.file(str(tmp_path / "town.ma"), open=True, force=True)
        live.tick()
    shape, stage = _stage(hall)
    before, changed = stage.Flatten().ExportToString(), []
    for name, edit in EDITS_INSIDE.items():
        try:
            edit(f"{shape},/Asset/Body")
        except RuntimeError:
            pass  # some of Maya's commands raise on a locked layer, some only print
        if stage.Flatten().ExportToString() != before:
            changed.append(name)
    assert changed == []


@pytest.mark.parametrize("broken", ["missing", "unreadable"])
def test_a_city_still_updates_when_an_assets_file_is_gone(city, hall, tmp_path, warnings, broken):
    cmds.file(rename=str(tmp_path / "town.ma"))
    cmds.file(save=True, type="mayaAscii")
    cmds.file(new=True, force=True)
    if broken == "missing":
        (tmp_path / "hall.usda").unlink()
    else:
        (tmp_path / "hall.usda").write_text("not USD")
    cmds.file(str(tmp_path / "town.ma"), open=True, force=True)
    assert len(warnings) == 1 and "hall.usda" in warnings[0]  # its size can't be read again
    cmds.setAttr(f"{city}.block_size", 25)
    live.tick()
    assert len(warnings) == 1
    drawn = layout(city)
    (record,) = placed.read(city)
    assert_drawn(city, drawn, hidden=covered(record.corners, drawn.boxes))
