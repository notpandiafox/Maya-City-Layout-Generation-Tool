"""Swap, place and remove: the artist's USD assets in the city (Maya tool spec reqs 9-13, 17).

A placement is a transform under `cityPlacements`, linked to the city's `placements`. It holds
`asset` (the USD file), `lotIds` (empty for a free placement) and `locked`; its translate and
rotateY are where it stands, and its scale stays 1. Under it, a locked transform converts the
asset's units and up axis, over a mayaUSD stage shape showing the file.
"""

import re
from pathlib import Path

from maya import cmds

from citylayout.geometry import area_centroid, parse_outline
from citymaya import draw, scene
from citymaya.rules import CityError, asset_conversion, lot_rectangle


def _conversion(asset):
    """The scale and X turn for an asset file, refusing one USD can't open."""
    cmds.loadPlugin("mayaUsdPlugin", quiet=True)
    from pxr import Tf, Usd, UsdGeom  # mayaUSD's, importable once its plug-in is loaded

    try:
        stage = Usd.Stage.Open(asset, Usd.Stage.LoadNone)
    except Tf.ErrorException:
        raise CityError(f"USD can't open {asset}") from None
    return asset_conversion(UsdGeom.GetStageMetersPerUnit(stage), UsdGeom.GetStageUpAxis(stage))


def _group(city):
    linked = cmds.listConnections(f"{city}.placement_group", destination=False)
    if linked:
        return linked[0]
    group = cmds.createNode("transform", name="cityPlacements")
    cmds.connectAttr(f"{group}.message", f"{city}.placement_group")
    return group


def _new(city, asset, conversion, position, turn, lot_ids, locked):
    """One placement, linked to the city. Returns its long path."""
    name = re.sub(r"[^0-9A-Za-z_]|^(?=[0-9])", "_", Path(asset).stem)  # a valid Maya name
    placement = cmds.createNode("transform", name=name, parent=_group(city))
    cmds.addAttr(placement, longName="asset", dataType="string")
    cmds.addAttr(placement, longName="lotIds", dataType="stringArray")
    cmds.addAttr(placement, longName="locked", attributeType="bool")
    cmds.setAttr(f"{placement}.asset", asset, type="string")
    cmds.setAttr(f"{placement}.lotIds", len(lot_ids), *lot_ids, type="stringArray")
    cmds.setAttr(f"{placement}.locked", locked)
    cmds.setAttr(f"{placement}.translate", position[0], 0, position[1])
    cmds.setAttr(f"{placement}.rotateY", turn)
    scale, turn_x = conversion
    units = cmds.createNode("transform", name=f"{name}Units", parent=placement)
    cmds.setAttr(f"{units}.scale", scale, scale, scale)
    cmds.setAttr(f"{units}.rotateX", turn_x)
    for attribute in ("translate", "rotate", "scale"):
        cmds.setAttr(f"{units}.{attribute}", lock=True)
    shape = cmds.createNode("mayaUsdProxyShape", name=f"{name}Shape", parent=units)
    cmds.setAttr(f"{shape}.filePath", asset, type="string")
    cmds.connectAttr("time1.outTime", f"{shape}.time")
    index = max(cmds.getAttr(f"{city}.placements", multiIndices=True) or [], default=-1) + 1
    cmds.connectAttr(f"{placement}.message", f"{city}.placements[{index}]")
    return cmds.ls(placement, long=True)[0]


def find(city):
    """The city's placements, as long paths."""
    return cmds.ls(cmds.listConnections(f"{city}.placements", destination=False) or [], long=True)


def selected_lots(city, nodes):
    """The lot ids of the city's boxes among `nodes`, in their order. Refuses none."""
    lot_of = {path: lot_id for lot_id, path in draw.boxes(city).items()}
    lot_ids = [
        lot_of[path] for node in nodes for path in cmds.ls(node, long=True) if path in lot_of
    ]
    if not lot_ids:
        raise CityError("select one or more boxes to swap")
    return lot_ids


def swap(city, nodes, asset, one_building=False):
    """Each selected box becomes a placement of `asset`, centered on its lot and turned to the
    grid, unlocked, as one undo step. Returns the placements, selected.

    With `one_building`, the boxes get one placement together instead, centered on the smallest
    rectangle of lots holding them (all in one block), and standing on all of its lots.
    """
    lot_ids = selected_lots(city, nodes)
    conversion = _conversion(asset)
    drawn = scene.layout(city)
    if one_building:
        lots, center, _, _ = lot_rectangle(lot_ids, drawn)
        with scene._one_undo_step("Swap"):
            made = [_new(city, asset, conversion, center, -drawn.angle, lots, locked=False)]
            cmds.select(made)
        return made
    by_id = {box.lot_id: box for box in drawn.boxes}
    gone = [lot_id for lot_id in lot_ids if lot_id not in by_id]
    if gone:
        raise CityError(f"no box stands on {', '.join(gone)} now")
    with scene._one_undo_step("Swap"):
        made = [
            _new(city, asset, conversion, by_id[i].center, -drawn.angle, [i], locked=False)
            for i in lot_ids
        ]
        cmds.select(made)
    return made


def place(city, asset):
    """A free placement of `asset` at the outline's middle, locked, for the artist to move, as
    one undo step. Returns it, selected."""
    conversion = _conversion(asset)
    middle = area_centroid(parse_outline(scene.outline(city)))
    with scene._one_undo_step("Place"):
        placement = _new(city, asset, conversion, middle, 0.0, [], locked=True)
        cmds.select(placement)
    return placement


def _owner(path):
    """The placement `path` is or is under, or None."""
    parts = path.split("|")
    for end in range(len(parts), 1, -1):
        if cmds.attributeQuery("asset", node="|".join(parts[:end]), exists=True):
            return "|".join(parts[:end])
    return None


def remove(nodes):
    """Deletes the placements among `nodes` (or holding them), as one undo step. Their boxes
    come back through live update."""
    found = {owner for path in cmds.ls(nodes, long=True) if (owner := _owner(path))}
    if not found:
        raise CityError("select one or more placements to remove")
    with scene._one_undo_step("Remove"):
        cmds.delete(sorted(found))
