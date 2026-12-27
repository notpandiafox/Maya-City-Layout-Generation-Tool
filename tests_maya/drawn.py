"""Shared by the Maya tests: is the city drawn as generate() says, and made-up images and assets."""

import math
import struct
import zlib

import maya.api.OpenMaya as om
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


def where(placement):
    """Where a node stands in the world: x, y, z in scene units, and its turn about Y."""
    world = cmds.getAttr(f"{placement}.worldMatrix[0]")  # in centimeters
    turn = math.degrees(math.atan2(-world[2], world[0]))
    return (*(om.MDistance.internalToUI(v) for v in world[12:15]), turn)


def assert_drawn(city, layout, hidden=()):
    """The city shows the layout's boxes, but for the `hidden` lots', and its street ground."""
    boxes = draw.boxes(city)
    shown = {lot_id for lot_id, node in boxes.items() if cmds.getAttr(f"{node}.visibility")}
    assert shown == {box.lot_id for box in layout.boxes} - set(hidden)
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


def png(path, rows):
    """A grey PNG written by hand, top row first as PNG stores it: no Maya code decides the
    orientation the test checks."""

    def chunk(kind, data):
        crc = struct.pack(">I", zlib.crc32(kind + data))
        return struct.pack(">I", len(data)) + kind + data + crc

    raw = b"".join(b"\0" + bytes(v for grey in row for v in (grey,) * 3) for row in rows)
    head = struct.pack(">IIBBBBB", len(rows[0]), len(rows), 8, 2, 0, 0, 0)
    body = chunk(b"IHDR", head) + chunk(b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b"")
    path.write_bytes(b"\x89PNG\r\n\x1a\n" + body)
    return str(path)


def usda(path, size, meters_per_unit=1.0, up_axis="Y", purpose="default", moved=None):
    """A one-cube USD asset standing on its origin: size is (width x, depth, height) in the
    asset's own units, the height along its up axis. `moved` is its default prim's own translate."""
    width, depth, height = size
    if up_axis == "Z":
        translate, scale = (0, 0, height / 2), (width, depth, height)
    else:
        translate, scale = (0, height / 2, 0), (width, height, depth)
    own = f"""
    double3 xformOp:translate = {moved}
    uniform token[] xformOpOrder = ["xformOp:translate"]
"""
    own = own if moved else ""
    path.write_text(
        f"""#usda 1.0
(
    defaultPrim = "Asset"
    metersPerUnit = {meters_per_unit}
    upAxis = "{up_axis}"
)
def Xform "Asset"
{{{own}
    def Cube "Body"
    {{
        uniform token purpose = "{purpose}"
        double size = 1
        float3[] extent = [(-0.5, -0.5, -0.5), (0.5, 0.5, 0.5)]
        double3 xformOp:translate = {translate}
        float3 xformOp:scale = {scale}
        uniform token[] xformOpOrder = ["xformOp:translate", "xformOp:scale"]
    }}
}}
"""
    )
    return str(path)
