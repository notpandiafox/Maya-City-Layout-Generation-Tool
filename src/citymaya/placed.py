"""The city's placements as they stand: their records, links, copies and lot frames."""

from dataclasses import dataclass

import maya.api.OpenMaya as om
from maya import cmds

from citylayout.footprint import footprint
from citylayout.geometry import point_in_polygon
from citymaya import draw
from citymaya.rules import CityError, Unseen, asset_conversion, leaves, lot_frame, world_yaw


@dataclass(frozen=True)
class Placed:
    """One placement as it stands in the world, in scene units."""

    path: str  # long
    locked: bool
    lot_ids: tuple[str, ...]  # empty for a free placement
    translate: tuple[float, float, float]
    turn: float  # rotateY
    extent: tuple[float, ...]  # citylayout.footprint's

    @property
    def name(self):
        return self.path.split("|")[-1]

    @property
    def corners(self):
        x, _, z = self.translate
        return footprint(self.extent, (x, z), self.turn)


def _stand(path, locked, lot_ids, world):
    """A placement's record, from its world matrix as 16 numbers, in centimeters."""
    to_ui = om.MDistance.internalToUI
    return Placed(
        path=path,
        locked=locked,
        lot_ids=tuple(lot_ids or ()),
        translate=tuple(to_ui(v) for v in world[12:15]),
        turn=world_yaw(path.split("|")[-1], world),
        extent=tuple(cmds.getAttr(f"{path}.extent")),
    )


def read(city):
    """The city's placements where they stand now. Refuses a tilted, scaled or sheared one.

    Reading each one's links cleans them, so its next move or lock change dirties the city again.
    """
    links, matrices = draw.plug(city, "placements"), draw.plug(city, "placement_matrices")
    files = draw.plug(city, "placement_files")
    found = []
    for index in links.getExistingArrayAttributeIndices():
        link = links.elementByLogicalIndex(index)
        if not link.isDestination:  # a removed placement leaves its element unlinked
            continue
        file = files.elementByLogicalIndex(index)
        if file.isDestination:  # not on a placement made before M29
            file.asString()
        path = om.MFnDagNode(link.source().node()).fullPathName()
        world = om.MFnMatrixData(matrices.elementByLogicalIndex(index).asMObject()).matrix()
        lot_ids = cmds.getAttr(f"{path}.lotIds")
        found.append(_stand(path, link.asBool(), lot_ids, tuple(world)))
    return found


def _unlinked(stands):
    """Placements linked to no city: copies, and what a deleted city left behind."""
    known = {p.path for p in stands}
    return [
        path
        for path in cmds.ls("*.lotFrame", recursive=True, objectsOnly=True, long=True)
        if path not in known
        and not cmds.listConnections(f"{path}.locked", source=False, type="cityLayout")
    ]


def _own_id(path):
    return cmds.ls(path, uuid=True)[0]


def _is_copy(path):
    """A copy (Ctrl+D) keeps its original's placementId. One made before M20 has none: a copy."""
    has_id = cmds.attributeQuery("placementId", node=path, exists=True)
    return not has_id or cmds.getAttr(f"{path}.placementId") != _own_id(path)


def copies(stands):
    """The copied placements, as the locked free ones join makes them (spec req 18). Refuses one
    whose attributes join writes are locked or connected, before anything is written."""
    found = [path for path in _unlinked(stands) if _is_copy(path)]
    for path in found:
        for attribute in _joins(path, stands):
            if draw.plug(path, attribute).isFreeToChange() != om.MPlug.kFreeToChange:
                raise Unseen(
                    f"{path.split('|')[-1]} can't join the city: its {attribute} is locked or "
                    "connected: free it"
                )
    return [_stand(path, True, (), cmds.getAttr(f"{path}.worldMatrix[0]")) for path in found]


def _joins(path, stands):
    """The attributes join writes on a copy: in its original's lot frame, the frame's place too."""
    frames = [lot_frame_of(p.path) for p in stands]
    if any(frame and path.startswith(f"{frame}|") for frame in frames):
        return ("offsetParentMatrix", "inheritsTransform", "lotIds", "locked")
    return ("lotIds", "locked")


def left_behind(stands):
    """A warning for each placement a deleted city left: never changed, so undo gives it back."""
    return [
        f"{path.split('|')[-1]} belongs to no city: undo the city's delete, or delete it"
        for path in _unlinked(stands)
        if not _is_copy(path)
    ]


def mark(path):
    """Stores a new placement's own id. A copy keeps it, joined or not, so it stays a copy: one
    that joined is locked and free already, and a new city taking it in changes nothing of it."""
    cmds.addAttr(path, longName="placementId", dataType="string")
    cmds.setAttr(f"{path}.placementId", _own_id(path), type="string")


def link(city, path):
    """Links a placement to the city."""
    index = max(cmds.getAttr(f"{city}.placements", multiIndices=True) or [], default=-1) + 1
    cmds.connectAttr(f"{path}.locked", f"{city}.placements[{index}]")
    cmds.connectAttr(f"{path}.worldMatrix[0]", f"{city}.placement_matrices[{index}]")
    (stage,) = cmds.ls(path, dag=True, type="mayaUsdProxyShape", long=True)
    cmds.connectAttr(f"{stage}.filePath", f"{city}.placement_files[{index}]")


_LINKS = ("placements", "placement_matrices", "placement_files")


def cut_links(node):
    """Cuts what still links a placement and a city when one of them leaves the scene.

    Deleting a node cuts its links, but undoing its creation leaves the ones join made, which
    isn't in the undo queue: Maya then crashes once it frees the node. A redo joins it again.
    """
    cut = om.MDGModifier()
    for plug in om.MFnDependencyNode(node).getConnections():
        for end in (plug, *plug.destinations()):
            if om.MFnAttribute(end.attribute()).name in _LINKS:
                cut.disconnect(end.source(), end)
    cut.doIt()


def join(city, path, stands):
    """Links a copied placement to the city, locked and free, where it stands.

    A copy sits in its original's lot frame, which moves. Taking it out would break undo and redo,
    which put it back there, and so would writing its translate or rotateY. So it stays, and stops
    following: the frame's place goes into its offset matrix.
    """
    if "inheritsTransform" in _joins(path, stands):
        around = cmds.getAttr(f"{path}.parentMatrix[0]")  # its own offset matrix is in it
        cmds.setAttr(f"{path}.offsetParentMatrix", around, type="matrix")
        cmds.setAttr(f"{path}.inheritsTransform", False)
    cmds.setAttr(f"{path}.lotIds", 0, type="stringArray")
    cmds.setAttr(f"{path}.locked", True)
    link(city, path)


def read_size(asset, reload=False):
    """The asset's units and size (cityusd.assets), refusing a file the city can't use."""
    cmds.loadPlugin("mayaUsdPlugin", quiet=True)  # its pxr, which cityusd imports
    from cityusd.assets import read_asset

    try:
        return read_asset(asset, om.MDistance(1.0, om.MDistance.uiUnit()).asMeters(), reload)
    except (OSError, ValueError) as error:
        raise CityError(str(error)) from None


def set_size(placement, units, size):
    """Stores an asset's size on its placement, and its units on the transform under it."""
    scale, turn_x = asset_conversion(size.meters_per_unit, size.up_axis)
    cmds.setAttr(f"{placement}.extent", size.extent, type="doubleArray")
    draw.set_locked(units, "scale", scale, scale, scale)
    draw.set_locked(units, "rotate", turn_x, 0, 0)


def relinks(stands):
    """(placement, its stage, the stage's file, that file's size) for each placement whose stage
    shows a file other than the one its size was read from: relinked (spec req 17). Refuses a
    file the city can't use."""
    found = []
    for p in stands:
        for stage in cmds.ls(p.path, dag=True, type="mayaUsdProxyShape", long=True):
            file = cmds.getAttr(f"{stage}.filePath")
            if file != cmds.getAttr(f"{p.path}.asset"):
                found.append((p.path, stage, file, read_size(file, reload=True)))
    return found


def relink(path, stage, file, size):
    """Gives a relinked placement its new file's size, as relinks() read it."""
    cmds.setAttr(f"{path}.asset", file, type="string")
    set_size(path, cmds.listRelatives(stage, parent=True, fullPath=True)[0], size)


def lock_stages():
    """Makes every placement's USD layers read-only, so nothing moves inside its stage (spec req
    13). Maya doesn't save that with the scene, nor keep it on a copy, so every redraw sets it
    first, before anything can refuse: a stopped city's are locked too."""
    every = cmds.ls("*.lotFrame", recursive=True, objectsOnly=True, long=True)
    if every:
        for shape in cmds.ls(every, dag=True, type="mayaUsdProxyShape", long=True):
            from mayaUsd import ufe  # here, as only a stage shape means its plug-in is loaded
            from pxr import Tf

            try:
                layers = ufe.getStage(shape).GetLayerStack()
            except Tf.ErrorException:
                continue  # a file USD can't open shows nothing; relinks() names it
            for layer in layers:
                layer.SetPermissionToEdit(False)


def street_warnings(stands, layout, shape):
    """A warning for each placement reaching past its block or the outline (spec req 15)."""
    here, warnings = {lot.id for lot in layout.lots}, []
    for p in stands:
        if p.lot_ids and here.issuperset(p.lot_ids):
            center = lot_frame(p.lot_ids, layout)[:2]
            block = next(b for b in layout.blocks if point_in_polygon(center, b))
            if leaves(p.corners, block):
                warnings.append(f"{p.name} leaves its block")
        if leaves(p.corners, shape):
            warnings.append(f"{p.name} leaves the outline")
    return warnings


def frame_moves(stands, layout):
    """(lot frame, its new place) of each unlocked placement whose lots moved, carrying it along
    with the artist's nudge (spec req 12). Refuses a placement taken out of its frame."""
    moves = []
    for p in stands:
        if p.locked or not p.lot_ids:
            continue
        frame = lot_frame_of(p.path)
        if not frame or not p.path.startswith(f"{frame}|"):
            raise CityError(
                f"{p.name} isn't under its lot frame, so it can't follow its lot: undo that, or "
                f"press Lock / Unlock on {p.name}"
            )
        place = lot_frame(p.lot_ids, layout)
        x, _, z = cmds.getAttr(f"{frame}.translate")[0]
        now = (x, z, -cmds.getAttr(f"{frame}.rotateY"))
        if any(abs(a - b) > 1e-9 for a, b in zip(now, place, strict=True)):
            moves.append((frame, place))
    return moves


def lot_frame_of(path):
    """The lot frame made for a placement, or None. A locked or free one has none."""
    linked = cmds.listConnections(f"{path}.lotFrame", destination=False)
    return cmds.ls(linked, long=True)[0] if linked else None
