"""What every city file shares: stage settings, the /City prim, safe writes and prim names."""

import os
from pathlib import Path

from pxr import Kind, Sdf, Tf

ROOT = "city.usda"
LAYERS = ("placements.usda", "streets.usda", "layout.usda")  # strongest first
GROUPS = {"placements.usda": "Placements", "streets.usda": "Streets", "layout.usda": "Layout"}


def _settings(layer, meters_per_unit):
    layer.pseudoRoot.SetInfo("metersPerUnit", float(meters_per_unit))
    layer.pseudoRoot.SetInfo("upAxis", "Y")
    layer.defaultPrim = "City"


def _define(layer, path, kind):
    spec = Sdf.CreatePrimInLayer(layer, path)
    spec.specifier = Sdf.SpecifierDef
    spec.typeName = "Xform"
    spec.kind = kind
    return spec


def root_layer(meters_per_unit=1.0):
    """city.usda: the three layers, strongest first, and nothing else."""
    layer = Sdf.Layer.CreateAnonymous(".usda")
    _settings(layer, meters_per_unit)
    layer.subLayerPaths[:] = list(LAYERS)
    return layer


def city_layer(name, meters_per_unit=1.0):
    """One of LAYERS, in memory: the settings, /City, and the one group prim this file owns."""
    layer = Sdf.Layer.CreateAnonymous(".usda")
    _settings(layer, meters_per_unit)
    _define(layer, "/City", Kind.Tokens.assembly)
    _define(layer, f"/City/{GROUPS[name]}", Kind.Tokens.group)
    return layer


def write_files(folder, contents):
    """Write {file name: text} into folder. If any file can't be written, none is replaced."""
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    written = []
    try:
        for name, text in contents.items():
            tmp = folder / f"{name}.tmp"
            tmp.write_text(text, encoding="utf-8", newline="\n")
            written.append(tmp)
    except OSError:
        for tmp in written:
            tmp.unlink()
        raise
    # shortcut: each rename is atomic, the set isn't; a crash between renames mixes old and new.
    for tmp in written:
        os.replace(tmp, tmp.with_suffix(""))


def write_city(folder, meters_per_unit=1.0):
    """Write the root and the three layers. Later tasks fill the layers."""
    layers = {ROOT: root_layer(meters_per_unit)}
    layers.update((name, city_layer(name, meters_per_unit)) for name in LAYERS)
    write_files(folder, {name: layer.ExportToString() for name, layer in layers.items()})


def prim_names(names):
    """Valid USD names, in order; a name already taken gets _1, _2 and so on."""
    taken, result = set(), []
    for name in names:
        base = candidate = Tf.MakeValidIdentifier(name)
        n = 0
        while candidate in taken:
            n += 1
            candidate = f"{base}_{n}"
        taken.add(candidate)
        result.append(candidate)
    return tuple(result)
