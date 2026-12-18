"""write_city(): the root and its three layers, written together."""

from citylayout.model import Params
from cityusd.layout import layout_layer
from cityusd.stage import ROOT, city_layer, root_layer, write_files


def write_city(folder, layout, params=Params(), meters_per_unit=1.0, hidden=()):
    """Write city.usda and its layers for `layout`. `hidden` lot ids get invisible boxes."""
    layers = {
        ROOT: root_layer(meters_per_unit),
        "placements.usda": city_layer("placements.usda", meters_per_unit),
        "streets.usda": city_layer("streets.usda", meters_per_unit),
        "layout.usda": layout_layer(layout, params, meters_per_unit, hidden),
    }
    write_files(folder, {name: layer.ExportToString() for name, layer in layers.items()})
