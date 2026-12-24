"""Swap, place and remove: the artist's USD assets in the city (Maya tool spec reqs 9-13, 17).

A placement is a transform under `cityPlacements`, linked to the city's `placements`. It holds
`asset` (the USD file), `lotIds` (empty for a free placement), `locked`, `frame`: the lot
frame (x, z, grid angle) it was last set from, which live update moves it with, and `extent`:
the asset's bounding box along its own axes in scene units, (x0, x1, z0, z1, height). Its
translate and rotateY are where it stands; its scale, shear, rotateX and rotateZ are locked, as
is the group's transform. Its footprint comes from its world matrix, so a parent, a pivot or an
offset matrix counts too. Under it, a locked transform converts the asset's units and up axis,
over a mayaUSD stage shape showing the file.
"""

import re
from pathlib import Path

import maya.api.OpenMaya as om
from maya import cmds

from citylayout.footprint import asset_extent
from citylayout.geometry import area_centroid, parse_outline
from citymaya import draw, scene
from citymaya.rules import (
    CityError,
    asset_conversion,
    lot_frame,
    lot_rectangle,
)
from citymaya.rules import fit_warnings as _fit


def _conversion(asset):
    """The scale, X turn and extent for an asset file, refusing one USD can't open."""
    cmds.loadPlugin("mayaUsdPlugin", quiet=True)
    from pxr import Tf, Usd, UsdGeom  # mayaUSD's, importable once its plug-in is loaded

    try:
        stage = Usd.Stage.Open(asset)
    except Tf.ErrorException:
        raise CityError(f"USD can't open {asset}") from None
    meters, up_axis = UsdGeom.GetStageMetersPerUnit(stage), UsdGeom.GetStageUpAxis(stage)
    cache = UsdGeom.BBoxCache(Usd.TimeCode.Default(), [UsdGeom.Tokens.default_])
    bound = cache.ComputeWorldBound(stage.GetPseudoRoot()).ComputeAlignedRange()
    size = meters / om.MDistance(1.0, om.MDistance.uiUnit()).asMeters()
    extent = (0.0,) * 5 if bound.IsEmpty() else asset_extent(bound.min, bound.max, up_axis, size)
    return (*asset_conversion(meters, up_axis), extent)


# Everything that places a transform under its parent.
_WHOLE_TRANSFORM = (
    *("translate", "rotate", "scale", "shear", "rotateAxis", "rotatePivot", "scalePivot"),
    *("rotatePivotTranslate", "scalePivotTranslate", "offsetParentMatrix", "inheritsTransform"),
)


def _group(city):
    linked = cmds.listConnections(f"{city}.placement_group", destination=False)
    if linked:
        return linked[0]
    group = cmds.createNode("transform", name="cityPlacements")
    draw.lock(group)
    cmds.connectAttr(f"{group}.message", f"{city}.placement_group")
    return group


def _new(city, asset, conversion, frame, lot_ids, locked):
    """One placement standing on `frame` (x, z, grid angle), linked to the city. Returns its long
    path."""
    name = re.sub(r"[^0-9A-Za-z_]|^(?=[0-9])", "_", Path(asset).stem)  # a valid Maya name
    placement = cmds.createNode("transform", name=name, parent=_group(city))
    cmds.addAttr(placement, longName="asset", dataType="string")
    cmds.addAttr(placement, longName="lotIds", dataType="stringArray")
    cmds.addAttr(placement, longName="locked", attributeType="bool")
    cmds.addAttr(placement, longName="frame", dataType="doubleArray")
    cmds.addAttr(placement, longName="extent", dataType="doubleArray")
    cmds.setAttr(f"{placement}.asset", asset, type="string")
    cmds.setAttr(f"{placement}.lotIds", len(lot_ids), *lot_ids, type="stringArray")
    cmds.setAttr(f"{placement}.locked", locked)
    cmds.setAttr(f"{placement}.frame", frame, type="doubleArray")
    cmds.setAttr(f"{placement}.extent", conversion[2], type="doubleArray")
    cmds.setAttr(f"{placement}.translate", frame[0], 0, frame[1])
    cmds.setAttr(f"{placement}.rotateY", -frame[2])
    # An asset only moves and turns on the ground: its footprint can't show anything else.
    draw.lock(placement, ("scale", "shear", "rotateX", "rotateZ"))
    scale, turn_x, _ = conversion
    units = cmds.createNode("transform", name=f"{name}Units", parent=placement)
    cmds.setAttr(f"{units}.scale", scale, scale, scale)
    cmds.setAttr(f"{units}.rotateX", turn_x)
    draw.lock(units, _WHOLE_TRANSFORM)
    shape = cmds.createNode("mayaUsdProxyShape", name=f"{name}Shape", parent=units)
    cmds.setAttr(f"{shape}.filePath", asset, type="string")
    cmds.connectAttr("time1.outTime", f"{shape}.time")
    index = max(cmds.getAttr(f"{city}.placements", multiIndices=True) or [], default=-1) + 1
    cmds.connectAttr(f"{placement}.locked", f"{city}.placements[{index}]")
    cmds.connectAttr(f"{placement}.worldMatrix[0]", f"{city}.placement_matrices[{index}]")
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
    boxed = {box.lot_id for box in drawn.boxes}
    gone = [lot_id for lot_id in lot_ids if lot_id not in boxed]
    if gone:
        raise CityError(f"no box stands on {', '.join(gone)} now")
    if one_building:
        lots = lot_rectangle(lot_ids, drawn)[0]
        with scene._one_undo_step("Swap"):
            made = [_new(city, asset, conversion, lot_frame(lots, drawn), lots, locked=False)]
            cmds.select(made)
        return made
    with scene._one_undo_step("Swap"):
        made = [
            _new(city, asset, conversion, lot_frame([i], drawn), [i], locked=False) for i in lot_ids
        ]
        cmds.select(made)
    return made


def fit_warnings(city, made):
    """Warnings for swapped placements whose asset doesn't fit what it stands on: its box, or for
    one building its lot rectangle and tallest box (spec req 14)."""
    drawn = scene.layout(city)
    boxes = {box.lot_id: box for box in drawn.boxes}
    tolerance = cmds.getAttr(f"{city}.fit_tolerance")
    warnings = []
    for path in made:
        lot_ids = cmds.getAttr(f"{path}.lotIds")
        x0, x1, z0, z1, height = cmds.getAttr(f"{path}.extent")
        if len(lot_ids) == 1:
            box = boxes[lot_ids[0]]
            target, against = (box.width, box.depth, box.height), ("the box",) * 3
        else:
            _, _, width, depth = lot_rectangle(lot_ids, drawn)
            tallest = max(boxes[lot_id].height for lot_id in lot_ids if lot_id in boxes)
            target = (width, depth, tallest)
            against = ("the lot rectangle", "the lot rectangle", "the tallest box")
        name = path.split("|")[-1]
        warnings += _fit(name, (x1 - x0, z1 - z0, height), target, tolerance, against)
    return warnings


def place(city, asset):
    """A free placement of `asset` at the outline's middle, locked, for the artist to move, as
    one undo step. Returns it, selected."""
    conversion = _conversion(asset)
    middle = area_centroid(parse_outline(scene.outline(city)))
    with scene._one_undo_step("Place"):
        placement = _new(city, asset, conversion, (*middle, 0.0), [], locked=True)
        cmds.select(placement)
    return placement


def _owner(path):
    """The placement `path` is or is under, or None."""
    parts = path.split("|")
    for end in range(len(parts), 1, -1):
        if cmds.attributeQuery("asset", node="|".join(parts[:end]), exists=True):
            return "|".join(parts[:end])
    return None


def _owners(nodes, action):
    """The placements among `nodes` or holding them, sorted. Refuses none."""
    found = {owner for path in cmds.ls(nodes, long=True) if (owner := _owner(path))}
    if not found:
        raise CityError(f"select one or more placements to {action}")
    return sorted(found)


def remove(nodes):
    """Deletes the placements among `nodes` (or holding them), as one undo step. Their boxes
    come back through live update."""
    found = _owners(nodes, "remove")
    with scene._one_undo_step("Remove"):
        cmds.delete(found)


def toggle_lock(nodes):
    """Locks the placements among `nodes` (or holding them), or unlocks them if all are locked,
    as one undo step. Returns whether they're locked now."""
    found = _owners(nodes, "lock or unlock")
    locked = not all(cmds.getAttr(f"{path}.locked") for path in found)
    with scene._one_undo_step("Lock"):
        for path in found:
            cmds.setAttr(f"{path}.locked", locked)
    return locked
