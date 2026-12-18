"""Writing the city: everything from Maya, or only the generated layers on a regenerate."""

from citylayout.model import Params
from cityusd.layout import layout_layer
from cityusd.placements import placements_layer
from cityusd.stage import ROOT, city_layer, root_layer, write_files


def _write(folder, layers):
    write_files(folder, {name: layer.ExportToString() for name, layer in layers.items()})


def _layout(layout, params, placements, meters_per_unit, hidden):
    """layout.usda, with a frame for each unlocked building that spans several lots."""
    rectangles = [p.lot_ids for p in placements if not p.locked and len(p.lot_ids) > 1]
    return layout_layer(layout, params, meters_per_unit, hidden, rectangles)


def write_city(folder, layout, params=Params(), placements=(), meters_per_unit=1.0, hidden=()):
    """Write city.usda and all three layers. `hidden` lot ids get invisible boxes."""
    _write(
        folder,
        {
            ROOT: root_layer(meters_per_unit),
            "placements.usda": placements_layer(placements, layout, folder, meters_per_unit),
            "streets.usda": city_layer("streets.usda", meters_per_unit),
            "layout.usda": _layout(layout, params, placements, meters_per_unit, hidden),
        },
    )


def write_layout(folder, layout, params=Params(), placements=(), meters_per_unit=1.0, hidden=()):
    """Write only the generated layer, never placements.usda: what a regenerate does. The
    placements (as read back from placements.usda) say which rectangle frames it needs."""
    _write(folder, {"layout.usda": _layout(layout, params, placements, meters_per_unit, hidden)})
