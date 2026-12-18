"""Writing the city: everything from Maya, or only the generated layers on a regenerate."""

from citylayout.model import Params
from cityusd.layout import layout_layer
from cityusd.placements import placements_layer
from cityusd.stage import ROOT, city_layer, root_layer, write_files


def _write(folder, layers):
    write_files(folder, {name: layer.ExportToString() for name, layer in layers.items()})


def write_city(folder, layout, params=Params(), placements=(), meters_per_unit=1.0, hidden=()):
    """Write city.usda and all three layers. `hidden` lot ids get invisible boxes."""
    _write(
        folder,
        {
            ROOT: root_layer(meters_per_unit),
            "placements.usda": placements_layer(placements, layout, folder, meters_per_unit),
            "streets.usda": city_layer("streets.usda", meters_per_unit),
            "layout.usda": layout_layer(layout, params, meters_per_unit, hidden),
        },
    )


def write_layout(folder, layout, params=Params(), meters_per_unit=1.0, hidden=()):
    """Write only the generated layer, never placements.usda: what a regenerate does."""
    _write(folder, {"layout.usda": layout_layer(layout, params, meters_per_unit, hidden)})
