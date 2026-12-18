"""placements.usda: the artist's assets, written from Placement records (USD spec rules 8-13)."""

import math
import os
from pathlib import Path

from pxr import Gf, Sdf, Usd, UsdGeom, Vt

from cityusd.layout import lot_center
from cityusd.stage import city_layer, prim_names

DOUBLE = UsdGeom.XformOp.PrecisionDouble


def _asset_path(asset, folder):
    """Relative to the placements file when it can be (rule 12), else the full path."""
    try:
        return "./" + Path(os.path.relpath(asset, folder)).as_posix()
    except ValueError:  # on Windows, another drive has no relative path
        return Path(asset).as_posix()


def _conversion(asset, meters_per_unit):
    """The asset's own units over the city's, and whether it stands on Z."""
    stage = Usd.Stage.Open(str(asset), Usd.Stage.LoadNone)
    scale = UsdGeom.GetStageMetersPerUnit(stage) / meters_per_unit
    return scale, UsdGeom.GetStageUpAxis(stage) == UsdGeom.Tokens.z


def _on_frame(placement, layout):
    """The placement's world translate and turn, as seen from its lot frame."""
    (lot_id,) = placement.lot_ids
    (lot,) = [lot for lot in layout.lots if lot.id == lot_id]
    cx, cz = lot_center(lot)
    dx, dz = placement.translate[0] - cx, placement.translate[2] - cz
    a = math.radians(layout.angle)  # the frame turns by -angle, so undo it with +angle
    local = (dx * math.cos(a) + dz * math.sin(a), placement.translate[1],
             -dx * math.sin(a) + dz * math.cos(a))  # fmt: skip
    return f"/City/Lots/{lot_id}", local, placement.rotate_y + layout.angle


def placements_layer(placements, layout, folder, meters_per_unit=1.0):
    """placements.usda in memory: unlocked placements under their lot frame, the rest under
    /City/Placements, each referencing its asset at true size."""
    layer = city_layer("placements.usda", meters_per_unit)
    references = _author(Usd.Stage.Open(layer), placements, layout, meters_per_unit)
    # Added after the stage is gone: a stage on this unsaved layer would try to open each asset
    # relative to it, and fail, since only the written file sits in `folder`.
    for path, placement in references:
        spec = layer.GetPrimAtPath(path)
        spec.referenceList.Prepend(Sdf.Reference(_asset_path(placement.asset, folder)))
        spec.instanceable = True
    return layer


def _author(stage, placements, layout, meters_per_unit):
    """Each placement's prim, transform and attributes; returns (prim path, placement) pairs."""
    references = []
    for name, placement in zip(prim_names(p.name for p in placements), placements, strict=True):
        if placement.locked or not placement.lot_ids:
            parent, local, turn = "/City/Placements", placement.translate, placement.rotate_y
        else:
            parent, local, turn = _on_frame(placement, layout)
            stage.OverridePrim(parent)
        xform = UsdGeom.Xform.Define(stage, f"{parent}/{name}")
        prim = xform.GetPrim()
        references.append((prim.GetPath(), placement))
        xform.AddTranslateOp(DOUBLE).Set(Gf.Vec3d(*local))
        xform.AddRotateYOp(DOUBLE).Set(turn)
        scale, z_up = _conversion(placement.asset, meters_per_unit)
        xform.AddScaleOp(DOUBLE, "units").Set(Gf.Vec3d(scale))
        if z_up:
            xform.AddRotateXOp(DOUBLE, "upAxis").Set(-90.0)  # turns +Z up to +Y up
        prim.CreateAttribute("city:lotIds", Sdf.ValueTypeNames.StringArray).Set(
            Vt.StringArray(list(placement.lot_ids))
        )
        prim.CreateAttribute("city:locked", Sdf.ValueTypeNames.Bool).Set(placement.locked)
        prim.CreateAttribute("city:source", Sdf.ValueTypeNames.String).Set(placement.source)
    return references
