"""layout.usda: a frame for every lot, and the boxes as one PointInstancer (USD spec rules 3-6)."""

import dataclasses
import math

from pxr import Gf, Kind, Sdf, Usd, UsdGeom, Vt

from citylayout.rng import fnv1a64
from cityusd.stage import city_layer


def box_id(lot_id):
    """The lot id's FNV-1a 64 hash as a signed int64: a stable PointInstancer id."""
    value = fnv1a64(lot_id.encode())
    return value - (1 << 64) if value >= 1 << 63 else value


def lot_center(lot):
    (x0, z0), (x1, z1), (x2, z2), (x3, z3) = lot.corners
    return ((x0 + x1 + x2 + x3) / 4, (z0 + z1 + z2 + z3) / 4)


def layout_layer(layout, params, meters_per_unit=1.0, hidden=()):
    """layout.usda in memory. `hidden` lot ids get their boxes listed as invisible."""
    layer = city_layer("layout.usda", meters_per_unit)
    stage = Usd.Stage.Open(layer)
    city = stage.GetPrimAtPath("/City")
    city.SetCustomDataByKey("city:gridAngle", layout.angle)
    city.SetCustomDataByKey("city:params", dataclasses.asdict(params))

    lots = UsdGeom.Xform.Define(stage, "/City/Lots")
    Usd.ModelAPI(lots).SetKind(Kind.Tokens.group)
    for lot in layout.lots:
        frame = UsdGeom.Xform.Define(stage, f"/City/Lots/{lot.id}")
        Usd.ModelAPI(frame).SetKind(Kind.Tokens.group)
        cx, cz = lot_center(lot)
        frame.AddTranslateOp().Set(Gf.Vec3d(cx, 0, cz))
        # The generator's angle turns +X toward +Z; USD's rotateY turns it the other way.
        # Double, not float: placements under the frame are stored as offsets from it.
        frame.AddRotateYOp(UsdGeom.XformOp.PrecisionDouble).Set(-layout.angle)

    boxes = UsdGeom.PointInstancer.Define(stage, "/City/Layout/Boxes")
    cube = UsdGeom.Cube.Define(stage, "/City/Layout/Boxes/Prototypes/Box")
    cube.CreateSizeAttr(1.0)
    boxes.CreatePrototypesRel().SetTargets([cube.GetPath()])
    half = math.radians(-layout.angle) / 2
    turn = Gf.Quatf(math.cos(half), 0, math.sin(half), 0)
    boxes.CreateProtoIndicesAttr(Vt.IntArray([0] * len(layout.boxes)))
    boxes.CreateIdsAttr(Vt.Int64Array([box_id(box.lot_id) for box in layout.boxes]))
    boxes.CreatePositionsAttr(
        Vt.Vec3fArray([Gf.Vec3f(b.center[0], b.height / 2, b.center[1]) for b in layout.boxes])
    )
    boxes.CreateOrientationsfAttr(Vt.QuatfArray([turn] * len(layout.boxes)))
    boxes.CreateScalesAttr(
        Vt.Vec3fArray([Gf.Vec3f(b.width, b.height, b.depth) for b in layout.boxes])
    )
    built = {box.lot_id for box in layout.boxes}
    invisible = sorted(box_id(lot_id) for lot_id in set(hidden) & built)
    boxes.CreateInvisibleIdsAttr(Vt.Int64Array(invisible))
    boxes.GetPrim().CreateAttribute("city:lotIds", Sdf.ValueTypeNames.StringArray).Set(
        Vt.StringArray([box.lot_id for box in layout.boxes])
    )
    return layer
