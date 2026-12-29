"""M2: Create city, Add center and the window's actions."""

from pathlib import Path

import pytest
from drawn import png, usda
from maya import cmds
from maya.api import OpenMaya as om

from citylayout import generate
from citylayout.geometry import area_centroid, parse_outline
from citymaya import draw, live, placements, scene, ui
from citymaya.rules import CityError, box_transform, sample_params


@pytest.fixture
def meters():
    cmds.currentUnit(linear="m")


def _circle(radius=150.0):
    return cmds.circle(normal=(0, 1, 0), radius=radius, sections=16, constructionHistory=False)[0]


def _sampled(curve):
    """The curve sampled with Maya's own pointOnCurve, apart from the tool's sampler."""
    lo, hi = cmds.getAttr(f"{curve}.minValue"), cmds.getAttr(f"{curve}.maxValue")
    points = [cmds.pointOnCurve(curve, parameter=t, position=True) for t in sample_params(lo, hi)]
    return [(x, z) for x, _, z in points]


def test_a_circle_gives_exactly_the_generators_boxes(meters):
    curve = _circle()
    city, warnings = scene.create_city(curve)
    assert warnings == []
    outline = _sampled(curve)
    expected = generate(outline, (area_centroid(parse_outline(outline)),))
    assert expected.boxes
    boxes = draw.boxes(city)
    assert sorted(boxes) == sorted(box.lot_id for box in expected.boxes)
    for box in expected.boxes:
        node = boxes[box.lot_id]
        translate, rotate, scale = box_transform(box)
        assert cmds.getAttr(f"{node}.translate")[0] == pytest.approx(translate)
        assert cmds.getAttr(f"{node}.rotate")[0] == pytest.approx(rotate)
        assert cmds.getAttr(f"{node}.scale")[0] == pytest.approx(scale)
    assert cmds.getAttr(f"{city}.grid_angle") == pytest.approx(expected.angle)


def test_a_new_city_has_one_center_at_its_middle(meters):
    curve = cmds.circle(
        normal=(0, 1, 0), center=(30, 0, -20), radius=120, constructionHistory=False
    )
    city, _ = scene.create_city(curve[0])
    centers = scene.centers(city)
    assert len(centers) == 1
    assert centers[0] == pytest.approx((30.0, -20.0), abs=1e-6)


def test_add_center_connects_a_second_center(meters):
    city, _ = scene.create_city(_circle())
    locator = scene.add_center(city)
    cmds.move(50, 0, 40, locator, absolute=True)
    assert scene.centers(city)[1] == pytest.approx((50.0, 40.0))


@pytest.mark.parametrize("unit", ["m", "cm"])
def test_the_outline_is_read_in_scene_units(unit):
    cmds.currentUnit(linear=unit)
    city, warnings = scene.create_city(_circle(150.0))
    radii = [(x * x + z * z) ** 0.5 for x, z in scene.outline(city)]
    assert len(radii) == 200
    assert max(radii) == pytest.approx(150.0, rel=0.02)
    cm = (
        "the scene unit is cm; sizes are read in scene units and the defaults suit meters "
        "(block_size 20 is 20 cm here)"
    )
    assert [w for w in warnings if "scene unit" in w] == ([] if unit == "m" else [cm])


def test_ground_faces_point_up_in_maya(meters):
    city, _ = scene.create_city(_circle())
    mesh = om.MFnMesh(om.MSelectionList().add(draw.streets(city)).getDagPath(0))
    assert mesh.numPolygons > 0
    assert all(mesh.getPolygonNormal(i, om.MSpace.kWorld).y > 0.99 for i in range(mesh.numPolygons))


def test_a_renamed_box_is_still_found_by_its_lot_id(meters):
    city, _ = scene.create_city(_circle())
    lot_id, node = next(iter(draw.boxes(city).items()))
    renamed = cmds.rename(node, "myBox")
    assert draw.boxes(city)[lot_id].split("|")[-1] == renamed


@pytest.mark.parametrize(
    ("make", "message"),
    [
        (lambda: cmds.curve(degree=1, point=[(0, 0, 0), (100, 0, 0), (100, 0, 100)]), "closed"),
        (lambda: cmds.spaceLocator()[0], "NURBS curve"),
        (
            lambda: cmds.closeCurve(
                cmds.curve(degree=1, point=[(0, 0, 0), (100, 0, 100), (100, 0, 0), (0, 0, 100)]),
                constructionHistory=False,
                replaceOriginal=True,
            )[0],
            "crosses itself",
        ),
    ],
)
def test_a_bad_curve_is_refused_and_nothing_is_drawn(meters, make, message):
    with pytest.raises(CityError, match=message):
        scene.create_city(make())
    assert cmds.ls(type="cityLayout") == []
    assert not cmds.objExists("cityBoxes")


def test_one_city_per_scene(meters):
    scene.create_city(_circle())
    with pytest.raises(CityError, match="already has a city"):
        scene.create_city(_circle(90.0))


def test_a_too_small_outline_names_block_size(meters):
    city, warnings = scene.create_city(_circle(5.0))
    assert draw.boxes(city) == {}
    assert any("block_size" in w for w in warnings)


def test_one_undo_removes_the_city_and_keeps_the_curve(meters):
    curve = _circle()
    before = set(cmds.ls())
    scene.create_city(curve)
    cmds.undo()
    assert set(cmds.ls()) == before
    assert cmds.objExists(curve)


def test_the_window_buttons(meters, monkeypatch, tmp_path):
    assert [label for label, _ in ui.BUTTONS] == [
        "Create city",
        "Refit grid",
        "Add center",
        "Paint ground",
        "Load map image",
        "Swap",
        "Place",
        "Lock / Unlock",
        "Remove",
        "Export USD",
    ]
    actions = dict(ui.BUTTONS)
    monkeypatch.setattr(cmds, "fileDialog2", lambda **_: None)  # cancelled
    actions["Add center"]()  # no city yet: a warning, no error
    actions["Load map image"]()
    actions["Swap"]()
    actions["Place"]()
    actions["Lock / Unlock"]()  # nothing selected: a warning
    actions["Remove"]()
    actions["Refit grid"]()
    actions["Paint ground"]()
    cmds.select(_circle(5.0))
    actions["Create city"]()  # too small: made, with a block_size warning
    (city,) = cmds.ls(type="cityLayout")
    actions["Add center"]()
    assert len(scene.centers(city)) == 2
    cmds.setAttr(f"{city}.grid_angle", 7.0)
    actions["Refit grid"]()
    assert cmds.getAttr(f"{city}.grid_angle") != 7.0
    actions["Paint ground"]()
    assert cmds.ls(selection=True) == ["cityGround"]
    actions["Paint ground"]()  # a second one is refused with a warning
    actions["Load map image"]()
    assert cmds.getAttr(f"{city}.map_image") is None
    image = png(tmp_path / "grey.png", [[128]])
    monkeypatch.setattr(cmds, "fileDialog2", lambda **_: [image])
    actions["Load map image"]()
    assert cmds.getAttr(f"{city}.map_image") == image
    cmds.setAttr(f"{city}.block_size", 2.0)  # the 5 m city gets boxes to swap
    cmds.setAttr(f"{city}.street_width", 0.4)
    cmds.setAttr(f"{city}.gap", 0.1)
    live.tick()
    box = next(iter(draw.boxes(city).values()))
    cmds.select(box)
    actions["Swap"]()  # the dialog still gives the PNG: not a USD asset, a warning
    monkeypatch.setattr(cmds, "fileDialog2", lambda **_: None)
    actions["Swap"]()
    actions["Place"]()
    assert placements.find(city) == []
    asset = usda(tmp_path / "asset.usda", (1, 1, 1))
    monkeypatch.setattr(cmds, "fileDialog2", lambda **_: [asset])
    cmds.select(box)
    actions["Swap"]()
    (swapped,) = placements.find(city)
    actions["Remove"]()  # the swap left its placement selected
    assert placements.find(city) == []
    swaps = []
    monkeypatch.setattr(placements, "swap", lambda *_, **options: swaps.append(options) or [])
    cmds.select(box)
    actions["Swap"]()
    monkeypatch.setitem(ui.options, "one_building", True)  # what the One building box sets
    actions["Swap"]()
    assert swaps == [{"one_building": False}, {"one_building": True}]
    actions["Place"]()
    (placed,) = placements.find(city)
    assert Path(cmds.getAttr(f"{placed}.asset")) == Path(asset)
    actions["Lock / Unlock"]()  # Place left its locked placement selected
    assert cmds.getAttr(f"{placed}.locked") is False
    cmds.select(clear=True)
    actions["Create city"]()  # nothing selected: a warning, no error


def _clips(camera):
    return cmds.getAttr(f"{camera}.nearClipPlane"), cmds.getAttr(f"{camera}.farClipPlane")


def test_create_city_fits_the_perspective_cameras_clip_planes_to_a_city(meters):
    # A meters scene's cameras see 1 mm to 100 m: a city is cut off past 100 m, and its faces
    # fight for depth from across it.
    assert _clips("perspShape") == pytest.approx((0.001, 100.0))
    close = cmds.camera(nearClipPlane=0.5, farClipPlane=50000.0)[1]
    top = _clips("topShape")
    scene.create_city(_circle())
    assert _clips("perspShape") == pytest.approx((20.0 / 200, 20.0 * 1000))  # block_size 20
    assert _clips(close) == pytest.approx((0.5, 50000.0))  # an artist's wider setting stays
    assert _clips("topShape") == pytest.approx(top)  # orthographic depth doesn't fight
    cmds.undo()
    assert _clips("perspShape") == pytest.approx((0.001, 100.0))
