"""placements.usda: the artist's assets, written from Placement records and read back
(USD spec rules 8-13, 16)."""

import math
import os
from pathlib import Path

from pxr import Gf, Sdf, Tf, Usd, UsdGeom, Vt

from citylayout.footprint import asset_extent, covered, footprint
from cityusd.layout import frame_center, frame_name
from cityusd.model import Placement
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
    if not Path(asset).is_file():
        raise FileNotFoundError(f"the asset {asset} doesn't exist")
    try:
        stage = Usd.Stage.Open(str(asset), Usd.Stage.LoadNone)
    except Tf.ErrorException:  # not an OSError or ValueError: callers would show a traceback
        raise ValueError(f"USD can't read the asset {asset}") from None
    if not stage.GetDefaultPrim():  # what the reference points at (rule 9)
        raise ValueError(f"the asset {asset} has no defaultPrim for the city to reference")
    scale = UsdGeom.GetStageMetersPerUnit(stage) / meters_per_unit
    return scale, UsdGeom.GetStageUpAxis(stage) == UsdGeom.Tokens.z


def covers(placement, boxes, meters_per_unit=1.0):
    """Lot ids of the boxes the placement's asset stands over, by the Maya tool's own rule
    (citylayout.footprint), with its footprint from the asset's bounding box."""
    scale, z_up = _conversion(placement.asset, meters_per_unit)
    stage = Usd.Stage.Open(str(placement.asset))  # loaded: payloads count toward its bound
    cache = UsdGeom.BBoxCache(Usd.TimeCode.Default(), [UsdGeom.Tokens.default_])
    # What the reference brings in: the defaultPrim, whose own transform the placement's replaces.
    bound = cache.ComputeUntransformedBound(stage.GetDefaultPrim()).ComputeAlignedRange()
    if bound.IsEmpty():
        return []
    extent = asset_extent(bound.min, bound.max, "Z" if z_up else "Y", scale)
    x, _, z = placement.translate
    return covered(footprint(extent, (x, z), placement.rotate_y), boxes)


def _on_frame(placement, layout):
    """The placement's frame, and its world translate and turn as seen from that frame."""
    cx, cz = frame_center(layout, placement.lot_ids)
    dx, dz = placement.translate[0] - cx, placement.translate[2] - cz
    a = math.radians(layout.angle)  # the frame turns by -angle, so undo it with +angle
    local = (dx * math.cos(a) + dz * math.sin(a), placement.translate[1],
             -dx * math.sin(a) + dz * math.cos(a))  # fmt: skip
    frame = f"/City/Lots/{frame_name(placement.lot_ids)}"
    return frame, local, placement.rotate_y + layout.angle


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
    # Frames only add to what layout.usda defines (rule 8): defining them here would draw a
    # placement whose frame is gone at its offset, as if that were a world position.
    lots = layer.GetPrimAtPath("/City/Lots")
    for frame in [lots, *lots.nameChildren] if lots else []:
        frame.specifier = Sdf.SpecifierOver
    return layer


def _author(stage, placements, layout, meters_per_unit):
    """Each placement's prim, transform and attributes; returns (prim path, placement) pairs."""
    references = []
    for name, placement in zip(prim_names(p.name for p in placements), placements, strict=True):
        if placement.locked or not placement.lot_ids:
            parent, local, turn = "/City/Placements", placement.translate, placement.rotate_y
        else:
            parent, local, turn = _on_frame(placement, layout)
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


def read_placements(folder):
    """The placements in `folder`, as the records they were written from. Placements on lots
    are put back in world space through the layout.usda they were written with."""
    folder = Path(folder)
    for name in ("placements.usda", "layout.usda"):
        if not (folder / name).exists():
            raise FileNotFoundError(f"{folder / name} is missing: export the city from Maya first")
    layer = Sdf.Layer.FindOrOpen(str(folder / "placements.usda"))  # where the asset paths are
    root = Sdf.Layer.CreateAnonymous()  # not city.usda: a regenerate works without it
    root.subLayerPaths = [layer.identifier, str(folder / "layout.usda")]
    stage = Usd.Stage.Open(root)
    angle = stage.GetPrimAtPath("/City").GetCustomData()["city"]["gridAngle"]
    world = UsdGeom.XformCache()
    every = Usd.PrimAllPrimsPredicate  # with frames layout.usda lost: the regenerate restores them
    prims = list(stage.GetPrimAtPath("/City/Placements").GetChildren())
    prims += [prim for frame in stage.GetPrimAtPath("/City/Lots").GetFilteredChildren(every)
              for prim in frame.GetFilteredChildren(every)]  # fmt: skip
    records = []
    for prim in prims:
        try:  # placements.usda may be hand-edited (USD spec, flagged concern 2)
            records.append(_record(prim, layer, world, angle, folder))
        except (TypeError, ValueError) as error:
            raise ValueError(
                f"{prim.GetPath()} in placements.usda can't be read: {error}"
            ) from None
    return tuple(records)


def _record(prim, layer, world, angle, folder):
    translate = prim.GetAttribute("xformOp:translate").Get()
    turn = prim.GetAttribute("xformOp:rotateY").Get()
    frame = prim.GetParent()
    if frame.GetPath() != Sdf.Path("/City/Placements"):
        translate = world.GetLocalToWorldTransform(frame).Transform(translate)
        turn -= angle
    (reference,) = layer.GetPrimAtPath(prim.GetPath()).referenceList.prependedItems
    return Placement(
        name=prim.GetName(),
        asset=os.path.normpath(folder / reference.assetPath),
        translate=tuple(translate),
        rotate_y=turn,
        lot_ids=tuple(prim.GetAttribute("city:lotIds").Get()),
        locked=prim.GetAttribute("city:locked").Get(),
        source=prim.GetAttribute("city:source").Get(),
    )
