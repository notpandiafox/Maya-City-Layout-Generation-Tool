"""Checks shared by the Maya tests: is the city drawn as generate() says?"""

import pytest
from maya import cmds

from citylayout import generate
from citymaya import draw, scene
from citymaya.rules import box_transform


def grid_angle(city):
    return cmds.getAttr(f"{city}.grid_angle")


def layout(city, params=None):
    """What generate() gives for the city's inputs and stored map, at its stored grid angle."""
    params = params or scene.params(city)
    return generate(
        scene.outline(city),
        scene.centers(city),
        params,
        scene.painted_map(city),
        angle=grid_angle(city),
    )


def assert_drawn(city, layout):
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
