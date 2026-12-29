"""Shared by the Maya tests: is the city drawn as generate() says, and made-up images and assets."""

import math
import struct
import zlib

import maya.api.OpenMaya as om
import pytest
from maya import cmds
from pxr import Gf, Usd, UsdGeom

from citylayout import generate
from citylayout.roads import pieces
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


def road_stage(city):
    """The USD stage the city's roads are on."""
    (shape,) = cmds.ls(cmds.listConnections(f"{city}.streets", shapes=True), long=True)
    assert cmds.nodeType(shape) == "mayaUsdProxyShape"  # else its plug-in may not be loaded,
    from mayaUsd import ufe  # and then this import crashes Maya

    return ufe.getStage(shape)


def roads_shown(city):
    """[(shape, x, z, and where its +x points)] of every road piece in the world."""
    (shape,) = cmds.ls(cmds.listConnections(f"{city}.streets", shapes=True), long=True)
    world = Gf.Matrix4d(*cmds.getAttr(f"{shape}.worldMatrix[0]"))
    cache, unit, found = UsdGeom.XformCache(), om.MDistance.uiToInternal(1.0), []
    for prim in road_stage(city).Traverse():
        if prim.IsA(UsdGeom.PointInstancer):
            now = Usd.TimeCode.Default()
            placed = UsdGeom.PointInstancer(prim).ComputeInstanceTransformsAtTime(now, now)
            for one in placed:
                full = one * cache.GetLocalToWorldTransform(prim) * world
                x, _, z = full.ExtractTranslation() / unit
                ahead = full.TransformDir(Gf.Vec3d(1, 0, 0)) / unit
                found.append((prim.GetName(), x, z, ahead[0], ahead[2]))
    return sorted(found, key=lambda piece: piece[0])  # stable: a shape's pieces keep their order


def assert_drawn(city, layout, hidden=(), params=None):
    """The city shows the layout's boxes, but for the `hidden` lots', and its roads. `params` is
    what the layout was made with, when the city has others now."""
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
    expected = sorted(pieces(layout, params or scene.params(city)), key=lambda p: p.shape)
    shown = roads_shown(city)
    assert [piece[0] for piece in shown] == [piece.shape for piece in expected]
    for (_, *stands), piece in zip(shown, expected, strict=True):
        turn = math.radians(piece.turn)
        wanted = (*piece.center, math.cos(turn), math.sin(turn))
        assert stands == pytest.approx(wanted, abs=1e-4)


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
