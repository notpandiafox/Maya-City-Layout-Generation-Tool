"""Swap, place and remove: the artist's USD assets in the city (Maya tool spec reqs 9-13, 17).

A placement is a transform under `cityPlacements`, linked to the city's `placements`. It holds
`asset` (the USD file), `lotIds` (empty for a free placement), `locked`, and `extent`: the
asset's bounding box along its own axes in scene units, (x0, x1, z0, z1, height). An unlocked one
on lots is the child of its lot frame, a locked transform linked to its `lotFrame` that live
update moves with the lots, so its translate and rotateY are the artist's nudge on it. For any
other they are where it stands; its scale, shear, rotateX and rotateZ are locked, as
is the group's transform. Its footprint comes from its world matrix, so a parent, a pivot or an
offset matrix counts too. Under it, a locked transform converts the asset's units and up axis,
over a mayaUSD stage shape showing the file.
"""

import re
from itertools import count
from pathlib import Path

import maya.api.OpenMaya as om
from maya import cmds

from citylayout.footprint import asset_extent
from citylayout.geometry import area_centroid, parse_outline
from citymaya import draw, scene
from citymaya.rules import (
    CityError,
    asset_conversion,
    lost_lots,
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


def _frame(city, name, place):
    """A lot frame for placement `name`, at `place` (x, z, grid angle). Returns its long path."""
    frame = cmds.createNode("transform", name=f"{name}Frame", parent=_group(city))
    draw.stand(frame, place)
    draw.lock(frame, _WHOLE_TRANSFORM)
    return cmds.ls(frame, long=True)[0]


def _drop_frame(frame):
    """Deletes a lot frame its placement left, unless the artist put something else in it."""
    if frame and not cmds.listRelatives(frame, children=True):
        cmds.delete(frame)


def _new(city, asset, conversion, place, lot_ids):
    """One placement standing at `place` (x, z, grid angle), linked to the city: unlocked in a lot
    frame on `lot_ids`, or free and locked with none. Returns its long path."""
    stem = re.sub(r"[^0-9A-Za-z_]|^(?=[0-9])", "_", Path(asset).stem)  # a valid Maya name
    # Maya would give the same name again under another frame, and warnings go by name.
    names = (f"{stem}{i or ''}" for i in count())
    name = next(n for n in names if not cmds.objExists(n))
    parent = _frame(city, name, place) if lot_ids else _group(city)
    placement = cmds.ls(cmds.createNode("transform", name=name, parent=parent), long=True)[0]
    cmds.addAttr(placement, longName="asset", dataType="string")
    cmds.addAttr(placement, longName="lotIds", dataType="stringArray")
    cmds.addAttr(placement, longName="locked", attributeType="bool")
    cmds.addAttr(placement, longName="lotFrame", attributeType="message")
    cmds.addAttr(placement, longName="extent", dataType="doubleArray")
    cmds.setAttr(f"{placement}.asset", asset, type="string")
    cmds.setAttr(f"{placement}.lotIds", len(lot_ids), *lot_ids, type="stringArray")
    cmds.setAttr(f"{placement}.locked", not lot_ids)
    cmds.setAttr(f"{placement}.extent", conversion[2], type="doubleArray")
    if lot_ids:
        cmds.connectAttr(f"{parent}.message", f"{placement}.lotFrame")
    else:
        cmds.setAttr(f"{placement}.translate", place[0], 0, place[1])
        cmds.setAttr(f"{placement}.rotateY", -place[2])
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
    return placement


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
            made = [_new(city, asset, conversion, lot_frame(lots, drawn), lots)]
            cmds.select(made)
        return made
    with scene._one_undo_step("Swap"):
        made = [_new(city, asset, conversion, lot_frame([i], drawn), [i]) for i in lot_ids]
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
        placement = _new(city, asset, conversion, (*middle, 0.0), [])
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
    """Deletes the placements among `nodes` (or holding them) and their lot frames, as one undo
    step. Their boxes come back through live update."""
    found = _owners(nodes, "remove")
    frames = [scene.lot_frame_of(path) for path in found]
    with scene._one_undo_step("Remove"):
        cmds.delete(found)
        for frame in frames:
            _drop_frame(frame)


def _city_of(placement):
    return cmds.listConnections(f"{placement}.locked", source=False, type="cityLayout")[0]


def _check_can_change_parent(path):
    """Refuses a placement that would jump: Maya keeps a node in place by setting its channels."""
    name = path.split("|")[-1]
    for channel in (f"{path}.{c}" for c in ("translateX", "translateY", "translateZ", "rotateY")):
        connected = cmds.connectionInfo(channel, isDestination=True)  # an animated one is settable
        if connected or not cmds.getAttr(channel, settable=True):
            raise CityError(
                f"{name}'s translate or rotateY is locked, connected or animated, so Lock / Unlock "
                "can't keep it where it stands: free it first"
            )


def _lots_place(path):
    """Where a placement's lots are now (x, z, grid angle). Refuses to unlock it on lost lots."""
    lot_ids, drawn = cmds.getAttr(f"{path}.lotIds"), scene.layout(_city_of(path))
    lost = lost_lots([(path.split("|")[-1], lot_ids)], {lot.id for lot in drawn.lots})
    if lost:
        ((name, gone),) = lost
        raise CityError(f"{name} can't be unlocked: the city has no {', '.join(gone)} now")
    return lot_frame(lot_ids, drawn)


def _change_parent(path, place):
    """Moves a placement into a new lot frame at `place`, or with None into the placements'
    group, without moving it in the world. Returns its new path."""
    old, city = scene.lot_frame_of(path), _city_of(path)
    if place:
        parent = _frame(city, path.split("|")[-1], place)
    else:
        parent = cmds.ls(_group(city), long=True)[0]
    if cmds.listRelatives(path, parent=True, fullPath=True) != [parent]:
        path = cmds.ls(cmds.parent(path, parent), long=True)[0]
    if place:
        cmds.connectAttr(f"{parent}.message", f"{path}.lotFrame", force=True)
    _drop_frame(old)
    return path


def toggle_lock(nodes):
    """Locks the placements among `nodes` (or holding them), or unlocks them if all are locked,
    as one undo step, and selects them. Locking one on lots takes it out of its lot frame and
    unlocking puts it in a new one, both where it stands. Returns whether they're locked now."""
    found = _owners(nodes, "lock or unlock")
    locked = not all(cmds.getAttr(f"{path}.locked") for path in found)
    changing = [path for path in found if cmds.getAttr(f"{path}.locked") != locked]
    places = {}  # of the ones on lots: where to put a new lot frame, None to leave the old one
    for path in changing:
        if cmds.getAttr(f"{path}.lotIds"):
            _check_can_change_parent(path)
            places[path] = None if locked else _lots_place(path)
    with scene._one_undo_step("Lock"):
        for path in changing:
            cmds.setAttr(f"{path}.locked", locked)
        cmds.select([_change_parent(p, places[p]) if p in places else p for p in found])
    return locked
