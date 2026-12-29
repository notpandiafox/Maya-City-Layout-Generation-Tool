"""M5: Paint ground. Painted white raises boxes, black lowers them, grey and unpainted do nothing.

Strokes are made with polyColorPerVertex, the command behind Maya's Paint Vertex Color tool,
and land through live update like a real stroke (checked in the GUI with the real tool).
"""

import pytest
from drawn import assert_drawn, layout
from maya import cmds
from maya.api import OpenMaya as om

from citylayout import generate
from citymaya import live, scene
from citymaya.rules import CityError


@pytest.fixture(params=["m", "cm"])
def city(request):
    cmds.currentUnit(linear=request.param)
    curve = cmds.circle(normal=(0, 1, 0), radius=150, sections=16, constructionHistory=False)[0]
    city, _ = scene.create_city(curve)
    live.tick()
    return city


@pytest.fixture
def ground(city):
    ground = scene.paint_ground(city)
    live.tick()
    return ground


def _mesh(ground):
    return om.MFnMesh(om.MSelectionList().add(ground).getDagPath(0).extendToShape())


def _paint(city, ground, around, radius, rgb):
    """One stroke: every ground vertex within `radius` of `around` (x, z) gets `rgb`."""
    points = _mesh(ground).getPoints(om.MSpace.kWorld)
    to_ui = om.MDistance.internalToUI
    near = [
        i
        for i, p in enumerate(points)
        if (to_ui(p.x) - around[0]) ** 2 + (to_ui(p.z) - around[1]) ** 2 <= radius**2
    ]
    assert near
    cmds.polyColorPerVertex([f"{ground}.vtx[{i}]" for i in near], rgb=rgb)
    live.tick()


def _heights_near(city, around, radius):
    """Total box height within `radius` of `around`, as the city is drawn."""
    boxes = layout(city).boxes
    return sum(
        b.height
        for b in boxes
        if (b.center[0] - around[0]) ** 2 + (b.center[1] - around[1]) ** 2 <= radius**2
    )


def test_paint_ground_covers_the_outline_a_vertex_every_quarter_block(city, ground):
    mesh = _mesh(ground)
    to_ui = om.MDistance.internalToUI
    xs = [to_ui(p.x) for p in mesh.getPoints(om.MSpace.kWorld)]
    zs = [to_ui(p.z) for p in mesh.getPoints(om.MSpace.kWorld)]
    assert min(xs) <= -150 + 1e-6 and max(xs) >= 150 - 1e-6
    assert min(zs) <= -150 + 1e-6 and max(zs) >= 150 - 1e-6
    assert sorted(set(round(x, 6) for x in xs))[1] - min(xs) == pytest.approx(20.0 / 4)
    assert all(mesh.getPolygonNormal(i, om.MSpace.kWorld).y > 0.99 for i in range(3))
    # block_size / 20 over the street ground: any closer and they fight from a city's distance
    assert cmds.getAttr(f"{ground}.translateY") == pytest.approx(20.0 / 20)
    assert cmds.getAttr(f"{_mesh(ground).fullPathName()}.displayColors")
    assert {round(c.r, 6) for c in mesh.getVertexColors()} == {0.5}


def test_a_city_has_one_paint_ground(city, ground):
    with pytest.raises(CityError, match="already has a paint ground"):
        scene.paint_ground(city)


def test_unpainted_ground_changes_nothing(city, ground):
    plain = generate(scene.outline(city), scene.centers(city), angle=layout(city).angle)
    assert layout(city).boxes == plain.boxes
    assert {v for row in scene.painted_map(city).values for v in row} == {0.0}
    assert_drawn(city, plain)


def test_white_raises_boxes_and_black_lowers_them(city, ground):
    spot = (40.0, 20.0)  # about 45 m from the center: influence ~0.4, room both ways
    plain = _heights_near(city, spot, 25)
    _paint(city, ground, spot, 30, (1, 1, 1))
    assert _heights_near(city, spot, 25) > plain
    assert_drawn(city, layout(city))
    _paint(city, ground, spot, 30, (0, 0, 0))
    assert _heights_near(city, spot, 25) < plain
    assert_drawn(city, layout(city))


def test_repainting_grey_and_undoing_a_stroke_bring_the_city_back(city, ground):
    plain = layout(city)
    _paint(city, ground, (90.0, 30.0), 30, (1, 1, 1))
    _paint(city, ground, (90.0, 30.0), 30, (0.5, 0.5, 0.5))
    assert_drawn(city, plain)
    _paint(city, ground, (-60.0, -40.0), 40, (1, 1, 1))
    cmds.undo()
    live.tick()
    assert_drawn(city, plain)


def test_deleting_the_paint_ground_is_refused_and_keeps_the_paint(city):
    plain = layout(city)
    ground = scene.paint_ground(city)
    live.tick()
    _paint(city, ground, (90.0, 30.0), 30, (1, 1, 1))
    painted, drawn = scene.painted_map(city), layout(city)
    cmds.delete(ground)
    with pytest.raises(CityError, match="the city's paint ground was deleted: undo the delete"):
        scene.redraw(city)
    live.tick()
    assert scene.painted_map(city) == painted
    assert_drawn(city, drawn)
    cmds.undo()  # the ground is back, painted
    live.tick()
    assert scene.painted_map(city) == painted
    cmds.undo(), cmds.undo()  # the stroke, then Paint ground itself
    live.tick()
    assert scene.painted_map(city) is None
    assert not cmds.objExists(ground)
    assert scene.redraw(city) == []
    assert_drawn(city, plain)


def test_paint_ground_again_after_a_delete_starts_unpainted(city, ground):
    plain = layout(city)
    _paint(city, ground, (90.0, 30.0), 30, (1, 1, 1))
    cmds.delete(ground)
    scene.paint_ground(city)
    live.tick()
    assert scene.redraw(city) == []
    assert_drawn(city, plain)


def test_a_paint_ground_moved_by_its_own_channels_is_refused(city, ground):
    cmds.setAttr(f"{ground}.translate", lock=False)
    cmds.move(50, 0, 0, ground, relative=True)
    with pytest.raises(CityError, match="cityGround was moved or parented: undo that"):
        scene.redraw(city)


def test_the_map_is_stored_on_the_city_and_survives_save_and_reopen(city, ground, tmp_path):
    _paint(city, ground, (90.0, 30.0), 30, (1, 1, 1))
    painted = scene.painted_map(city)
    path = str(tmp_path / "painted.ma")
    cmds.file(rename=path)
    cmds.file(save=True, type="mayaAscii")
    cmds.file(path, open=True, force=True)
    (city,) = cmds.ls(type="cityLayout")
    assert scene.painted_map(city) == painted
    live.tick()
    assert_drawn(city, layout(city))


def test_paint_ground_refuses_a_bad_setting_and_adds_nothing(city):
    cmds.setAttr(f"{city}.block_size", -1.0)
    with pytest.raises(CityError, match="block_size"):
        scene.paint_ground(city)
    assert not cmds.objExists("cityGround")


def test_a_stroke_redraws_once(city, ground, monkeypatch):
    redraws = []
    redraw = scene.redraw
    monkeypatch.setattr(scene, "redraw", lambda city: redraws.append(city) or redraw(city))
    _paint(city, ground, (40.0, 20.0), 30, (1, 1, 1))
    assert len(redraws) == 1


@pytest.mark.parametrize("image", [False, True])
def test_a_reshaped_paint_ground_is_refused_until_undone(city, ground, image):
    if image:
        count = cmds.getAttr(f"{city}.map_columns") * cmds.getAttr(f"{city}.map_rows")
        cmds.setAttr(f"{city}.map_image_values", [0.0] * count, type="doubleArray")
    cmds.polySmooth(ground, divisions=1)
    with pytest.raises(
        CityError,
        match=r"the paint ground's mesh was changed \(\d+ vertices, the map grid has \d+\): undo "
        r"that edit$",
    ):
        scene.redraw(city)
    cmds.undo()
    assert scene.redraw(city) == []


def test_a_refused_redraw_leaves_the_stored_map_alone(city, ground):
    before = scene.painted_map(city)
    cmds.setAttr(f"{city}.block_size", -5.0)
    _paint(city, ground, (0, 0), 40, (1, 1, 1))
    assert scene.painted_map(city) == before
    cmds.setAttr(f"{city}.block_size", 20.0)
    live.tick()
    assert scene.painted_map(city) != before
