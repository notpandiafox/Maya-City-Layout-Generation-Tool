"""Swap, place and remove: the artist's USD assets in the city (Maya tool spec reqs 9-13, 17).

A placement is a transform under `cityPlacements`, linked to the city's `placements`. It holds
`asset` (the USD file), `lotIds` (empty for a free placement), `locked`, and `extent`: the
asset's bounding box along its own axes in scene units, (x0, x1, z0, z1, height). An unlocked one
on lots is the child of its lot frame, a locked transform linked to its `lotFrame` that live
update moves with the lots, so its translate and rotateY are the artist's nudge on it. For any
other they are where it stands; its scale, shear, rotateX and rotateZ are locked, as
is the group's transform. Its footprint comes from its world matrix, so a parent, a pivot or an
offset matrix counts too. Under it, a locked transform converts the asset's units and up axis,
over a mayaUSD stage shape showing the file. One copied with Ctrl+D is linked by the next redraw.
"""

import re
from itertools import count
from pathlib import Path

import maya.api.OpenMaya as om
from maya import cmds

from citylayout.geometry import area_centroid, parse_outline
from citymaya import draw, placed, scene, undo
from citymaya.rules import (
    CityError,
    asset_conversion,
    lost_lots,
    lot_frame,
    lot_rectangle,
)
from citymaya.rules import fit_warnings as _fit


def _read(asset, reload=False):
    """The asset's units and size (cityusd.assets), refusing a file the city can't use."""
    cmds.loadPlugin("mayaUsdPlugin", quiet=True)  # its pxr, which cityusd imports
    from cityusd.assets import read_asset

    try:
        return read_asset(asset, om.MDistance(1.0, om.MDistance.uiUnit()).asMeters(), reload)
    except (OSError, ValueError) as error:
        raise CityError(str(error)) from None


def _set_size(placement, units, size):
    """Stores an asset's size on its placement, and its units on the transform under it."""
    scale, turn_x = asset_conversion(size.meters_per_unit, size.up_axis)
    cmds.setAttr(f"{placement}.extent", size.extent, type="doubleArray")
    draw.set_locked(units, "scale", scale, scale, scale)
    draw.set_locked(units, "rotate", turn_x, 0, 0)


def refresh(city):
    """Reads every placement's asset file again (spec req 19), adding no undo step and not marking
    the scene as changed. Returns a warning for each file it can't use: its size then stays."""
    paths, read, warnings = find(city), {}, []
    changed = cmds.file(query=True, modified=True)
    with undo.off():
        for path in paths:
            asset = cmds.getAttr(f"{path}.asset")
            if asset not in read:
                try:
                    read[asset] = _read(asset, reload=True)
                except CityError as error:
                    read[asset] = None
                    warnings.append(str(error))
            stage = cmds.ls(path, dag=True, type="mayaUsdProxyShape", long=True)
            if read[asset] and stage:
                units = cmds.listRelatives(stage[0], parent=True, fullPath=True)[0]
                _set_size(path, units, read[asset])
    cmds.file(modified=changed)
    cmds.dgdirty(city)  # a size isn't linked to the city: live update's cue
    return warnings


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


def _new(city, asset, size, place, lot_ids):
    """One placement of an asset, with its size from _read(), standing at `place` (x, z, grid angle)
    and linked to the city: unlocked in a lot frame on `lot_ids`, or free and locked with none.
    Returns its long path."""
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
    if lot_ids:
        cmds.connectAttr(f"{parent}.message", f"{placement}.lotFrame")
    else:
        cmds.setAttr(f"{placement}.translate", place[0], 0, place[1])
        cmds.setAttr(f"{placement}.rotateY", -place[2])
    # An asset only moves and turns on the ground: its footprint can't show anything else.
    draw.lock(placement, ("scale", "shear", "rotateX", "rotateZ"))
    units = cmds.createNode("transform", name=f"{name}Units", parent=placement)
    _set_size(placement, units, size)
    draw.lock(units, _WHOLE_TRANSFORM)
    shape = cmds.createNode("mayaUsdProxyShape", name=f"{name}Shape", parent=units)
    cmds.setAttr(f"{shape}.filePath", asset, type="string")
    cmds.connectAttr("time1.outTime", f"{shape}.time")
    placed.mark(placement)
    placed.link(city, placement)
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
    size = _read(asset)
    drawn = scene.layout(city)
    boxed = {box.lot_id for box in drawn.boxes}
    gone = [lot_id for lot_id in lot_ids if lot_id not in boxed]
    if gone:
        raise CityError(f"no box stands on {', '.join(gone)} now")
    if one_building:
        lots = lot_rectangle(lot_ids, drawn)[0]
        with undo.one_step("Swap"):
            made = [_new(city, asset, size, lot_frame(lots, drawn), lots)]
            cmds.select(made)
        return made
    with undo.one_step("Swap"):
        made = [_new(city, asset, size, lot_frame([i], drawn), [i]) for i in lot_ids]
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


def transform_warnings(asset):
    """A warning when the asset stands otherwise in the USD city than in Maya (spec req 19)."""
    if not _read(asset).moved:
        return []
    return [
        f"{Path(asset).name}'s default prim has a transform of its own, which the USD city "
        "replaces: move it to a prim inside"
    ]


def place(city, asset):
    """A free placement of `asset` at the outline's middle, locked, for the artist to move, as
    one undo step. Returns it, selected."""
    size = _read(asset)
    middle = area_centroid(parse_outline(scene.outline(city)))
    with undo.one_step("Place"):
        placement = _new(city, asset, size, (*middle, 0.0), [])
        cmds.select(placement)
    return placement


def _owners(nodes, action):
    """The city's placements among `nodes`, or the innermost one holding each, sorted. Never one
    around another: an artist can parent a placement under another. Refuses none."""
    ours = [path for city in cmds.ls(type="cityLayout") for path in find(city)]
    found = set()
    for path in cmds.ls(nodes, long=True):
        holding = [p for p in ours if f"{path}|".startswith(f"{p}|")]
        if holding:
            found.add(max(holding, key=len))
    if not found:
        raise CityError(f"select one or more placements to {action}")
    return sorted(found)


def remove(nodes):
    """Deletes the placements among `nodes` (or holding them) and their lot frames, as one undo
    step. Their boxes come back through live update."""
    found = _owners(nodes, "remove")
    frames = [placed.lot_frame_of(path) for path in found]
    with undo.one_step("Remove"):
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
    group, without moving it in the world."""
    old, city = placed.lot_frame_of(path), _city_of(path)
    if place:
        parent = _frame(city, path.split("|")[-1], place)
    else:
        parent = cmds.ls(_group(city), long=True)[0]
    if cmds.listRelatives(path, parent=True, fullPath=True) != [parent]:
        path = cmds.ls(cmds.parent(path, parent), long=True)[0]
    if place:
        cmds.connectAttr(f"{parent}.message", f"{path}.lotFrame", force=True)
    _drop_frame(old)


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
    ids = {path: cmds.ls(path, uuid=True)[0] for path in found}

    def now(path):  # moving one placement moves the paths of any placed under it
        return cmds.ls(ids[path], long=True)[0]

    with undo.one_step("Lock"):
        for path in changing:
            cmds.setAttr(f"{path}.locked", locked)
        for path in places:
            _change_parent(now(path), places[path])
        cmds.select([now(path) for path in found])
    return locked
