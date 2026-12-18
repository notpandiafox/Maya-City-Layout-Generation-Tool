"""M2: Create city, Add center and the window's actions."""

import pytest
from maya import cmds
from maya.api import OpenMaya as om

from citylayout import generate
from citylayout.geometry import area_centroid, parse_outline
from citymaya import draw, scene, ui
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
    assert any("meters" in w for w in warnings) == (unit != "m")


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


def test_the_window_buttons_create_a_city_and_add_a_center(meters):
    assert [label for label, _ in ui.BUTTONS] == ["Create city", "Add center"]
    actions = dict(ui.BUTTONS)
    actions["Add center"]()  # no city yet: a warning, no error
    cmds.select(_circle(5.0))
    actions["Create city"]()  # too small: made, with a block_size warning
    (city,) = cmds.ls(type="cityLayout")
    actions["Add center"]()
    assert len(scene.centers(city)) == 2
    cmds.select(clear=True)
    actions["Create city"]()  # nothing selected: a warning, no error


@pytest.mark.parametrize("unit", ["m", "cm"])
def test_a_box_is_as_tall_as_the_generator_says(unit):
    cmds.currentUnit(linear=unit)
    city, _ = scene.create_city(_circle(150.0))
    boxes = draw.boxes(city)
    for box in generate(scene.outline(city), scene.centers(city)).boxes[:5]:
        _, y0, _, _, y1, _ = cmds.exactWorldBoundingBox(boxes[box.lot_id])
        assert (y0, y1) == pytest.approx((0.0, box.height), abs=1e-6)
