"""Writing the city: everything from Maya, or only the generated layers on a regenerate."""

import math
from pathlib import Path

from pxr import Sdf

from citylayout.model import Params
from citylayout.roads import RoadParams
from cityusd.layout import layout_layer
from cityusd.lost import check_lots, on_lots
from cityusd.placements import covers, placements_layer
from cityusd.stage import ROOT, root_layer, write_files
from cityusd.streets import streets_layer


def _write(folder, layers):
    write_files(folder, {name: layer.ExportToString() for name, layer in layers.items()})


def _layout(layout, params, placements, meters_per_unit):
    """layout.usda, after checking no placement loses its lots: a frame for each unlocked
    building across several lots, the boxes under unlocked lot placements hidden, and those
    locked and free placements stand over."""
    check_lots(layout, placements)
    hanging = on_lots(placements)
    rectangles = [p.lot_ids for p in hanging if len(p.lot_ids) > 1]
    # Worked out here from the records, never passed in, so an export and a regenerate always
    # hide the same boxes.
    hidden = {lot_id for p in hanging for lot_id in p.lot_ids}
    for placement in placements:
        if placement not in hanging:
            hidden.update(covers(placement, layout.boxes, meters_per_unit))
    return layout_layer(layout, params, meters_per_unit, hidden, rectangles)


def write_city(
    folder, layout, params=Params(), placements=(), meters_per_unit=1.0, roads=RoadParams(),
    swaps=None,
):  # fmt: skip
    """Write city.usda and all three layers. `swaps` is {road shape: the asset shown in its place}.
    Raises LostLot, writing nothing, if an unlocked placement's lots aren't in the layout."""
    _write(  # in the order write_files() renames them: see there
        folder,
        {
            "layout.usda": _layout(layout, params, placements, meters_per_unit),
            "streets.usda": streets_layer(layout, params, roads, meters_per_unit),
            "placements.usda": placements_layer(placements, layout, folder, meters_per_unit, swaps),
            ROOT: root_layer(meters_per_unit),
        },
    )


def write_layout(
    folder, layout, params=Params(), placements=(), meters_per_unit=1.0, roads=RoadParams()
):
    """Write only the generated layers, never placements.usda: what a regenerate does. The
    placements, read back with read_placements(), say which frames it needs and which boxes
    to hide. Writes city.usda too, if it's missing. Raises LostLot, writing nothing, if any
    would lose its lots, FileNotFoundError if the folder holds no export, and ValueError if
    the export is in another unit."""
    exported = Path(folder) / "placements.usda"
    if not exported.exists():
        raise FileNotFoundError(f"{exported} is missing: export the city from Maya first")
    layer = Sdf.Layer.FindOrOpen(str(exported))  # held: its specs expire with it
    unit = layer.pseudoRoot.GetInfo("metersPerUnit")
    if not math.isclose(unit, meters_per_unit):  # USD doesn't convert units between layers
        raise ValueError(
            f"the city was exported with 1 unit = {unit} m, not {meters_per_unit} m: "
            "set the scene's unit back, or export again"
        )
    layers = {"layout.usda": _layout(layout, params, placements, meters_per_unit)}
    layers["streets.usda"] = streets_layer(layout, params, roads, meters_per_unit)
    if not (Path(folder) / ROOT).exists():
        layers[ROOT] = root_layer(meters_per_unit)
    _write(folder, layers)
