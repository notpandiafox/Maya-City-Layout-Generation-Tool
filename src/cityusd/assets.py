"""An asset file as the city uses it: its units, and its size for hiding boxes. The Maya tool and
the export both read them here, so both hide the same boxes (Maya tool spec req 19)."""

from dataclasses import dataclass
from pathlib import Path

from pxr import Gf, Tf, Usd, UsdGeom

from citylayout.footprint import asset_extent

SHOWN = [UsdGeom.Tokens.default_, UsdGeom.Tokens.proxy, UsdGeom.Tokens.render]  # not guides


@dataclass(frozen=True)
class Asset:
    meters_per_unit: float
    up_axis: str  # "Y" or "Z"
    extent: tuple[float, ...]  # citylayout.footprint's, in the city's units; zeros when empty
    moved: bool  # its default prim has a transform of its own, which a placement's replaces


def open_asset(asset, load=Usd.Stage.LoadAll, reload=False):
    """The asset's stage, refusing a file the city can't reference. With `reload`, layers something
    else holds open, such as Maya's viewport, are read from their files again."""
    if not Path(asset).is_file():
        raise FileNotFoundError(f"the asset {asset} doesn't exist")
    try:
        stage = Usd.Stage.Open(str(asset), load)
        if reload:
            for layer in stage.GetUsedLayers():
                # One can be gone, as a file read again may use it no more; a reload would drop
                # someone's unsaved edits.
                if layer and not layer.dirty:
                    layer.Reload()
    except Tf.ErrorException:  # not an OSError or ValueError: callers would show a traceback
        raise ValueError(f"USD can't read the asset {asset}") from None
    if not stage.GetDefaultPrim():  # what the reference points at (USD spec rule 9)
        raise ValueError(f"the asset {asset} has no defaultPrim for the city to reference")
    return stage


def read_asset(asset, meters_per_unit=1.0, reload=False):
    """The asset's units and size, for a city in `meters_per_unit`."""
    stage = open_asset(asset, reload=reload)
    own, up_axis = UsdGeom.GetStageMetersPerUnit(stage), str(UsdGeom.GetStageUpAxis(stage))
    start = Usd.TimeCode.EarliestTime()  # an animated asset may hold nothing at the default time
    # What the reference brings in: the defaultPrim, whose own transform the placement's replaces.
    prim = stage.GetDefaultPrim()
    bound = UsdGeom.BBoxCache(start, SHOWN).ComputeUntransformedBound(prim).ComputeAlignedRange()
    size = own / meters_per_unit
    extent = (0.0,) * 5 if bound.IsEmpty() else asset_extent(bound.min, bound.max, up_axis, size)
    local, _ = UsdGeom.XformCache(start).GetLocalTransformation(prim)
    return Asset(own, up_axis, extent, not Gf.IsClose(local, Gf.Matrix4d(1), 1e-9))
