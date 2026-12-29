"""Draws a layout: one box per built lot, all instancing one cube, and the blocks' ground.

Redraws write through OpenMaya and add boxes with undo off, so they add no undo steps. Boxes
are never deleted, only hidden and shown again.
"""

import math

import maya.api.OpenMaya as om
from maya import cmds

from citylayout.geometry import ground_faces
from citymaya import undo
from citymaya.rules import CityError, Unseen, box_transform, paint_plane


def plug(node, name):
    """A node's plug, through OpenMaya."""
    return om.MFnDependencyNode(om.MSelectionList().add(node).getDependNode(0)).findPlug(
        name, False
    )


def _path(node):
    return om.MSelectionList().add(node).getDagPath(0)


def _show(node, visible):
    om.MFnDagNode(_path(node)).findPlug("visibility", False).setBool(visible)


# Everything that places a transform under its parent.
WHOLE_TRANSFORM = (
    *("translate", "rotate", "scale", "shear", "rotateAxis", "rotatePivot", "scalePivot"),
    *("rotatePivotTranslate", "scalePivotTranslate", "offsetParentMatrix", "inheritsTransform"),
)
_IDENTITY = (1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1)


def lock(node, attributes=WHOLE_TRANSFORM):
    """Locks a node's attributes, its whole transform by default."""
    for attribute in attributes:
        cmds.setAttr(f"{node}.{attribute}", lock=True)


def set_locked(node, attribute, *value):
    """Sets an attribute that is locked for the artist, opening its lock to do it."""
    cmds.setAttr(f"{node}.{attribute}", lock=False)
    cmds.setAttr(f"{node}.{attribute}", *value)
    cmds.setAttr(f"{node}.{attribute}", lock=True)


def stand(frame, place):
    """Puts a lot frame at its `place` (x, z, grid angle)."""
    x, z, angle = place
    set_locked(frame, "translate", x, 0, z)
    set_locked(frame, "rotate", 0, -angle, 0)


_DRAWN = {"boxes": "boxes group", "streets": "street ground", "cube": "hidden cube cityBox"}


def _linked(city, attribute):
    linked = cmds.listConnections(f"{city}.{attribute}", destination=False, shapes=True)
    if not linked:
        raise CityError(f"the city's {_DRAWN[attribute]} was deleted: undo the delete")
    return cmds.ls(linked, long=True)[0]


def _drawn(city):
    """({lot id: box node}, the cube or None, copied boxes) under the boxes group.

    A box shows the cube's shape and has a lotId, so renaming one doesn't lose it. A copy (Ctrl+D)
    has a shape of its own, or as an instance comes after its original. Anything else is ignored.
    """
    group = om.MFnDagNode(_path(_linked(city, "boxes")))  # first: deleting it deletes the cube
    shape = _path(_linked(city, "cube")).node()
    have, cube, copies = {}, None, []
    for child in (om.MFnDagNode(group.child(i)) for i in range(group.childCount())):
        ours = child.childCount() and child.child(0) == shape
        if child.hasAttribute("lotId"):  # OpenMaya: cmds.attributeQuery took half the redraw
            lot_id = child.findPlug("lotId", False).asString()
            if ours and lot_id not in have:
                have[lot_id] = child.fullPathName()
            else:
                copies.append(child.name())
        elif ours:
            cube = child.fullPathName()
    return have, cube, copies


def boxes(city):
    """{lot id: box node} of the city's own boxes."""
    return _drawn(city)[0]


def streets(city):
    """The ground mesh: one face per block, so the gaps between faces read as streets."""
    return cmds.listRelatives(_linked(city, "streets"), shapes=True, fullPath=True)[0]


def _new_box(cube, lot_id):
    node = cmds.ls(cmds.instance(cube, name=lot_id)[0], long=True)[0]
    cmds.addAttr(node, longName="lotId", dataType="string")
    cmds.setAttr(f"{node}.lotId", lot_id, type="string")
    return node


def _place(node, box):
    (x, y, z), (_, turn, _), scale = box_transform(box)
    to_cm = om.MDistance.uiToInternal  # the API works in centimeters
    transform = om.MFnTransform(_path(node))
    transform.setTranslation(om.MVector(to_cm(x), to_cm(y), to_cm(z)), om.MSpace.kTransform)
    transform.setRotation(om.MEulerRotation(0.0, math.radians(turn), 0.0), om.MSpace.kTransform)
    transform.setScale(scale)


def _vertices(points):
    to_cm = om.MDistance.uiToInternal  # the API works in centimeters
    return [om.MPoint(to_cm(x), y, to_cm(z)) for x, y, z in points]


def _mesh(parent, points, counts, connects, name):
    """A mesh shape under `parent`. Undoing the step that made `parent` removes it too."""
    shape = om.MFnMesh().create(_vertices(points), counts, connects, parent=_path(parent).node())
    with undo.off():
        name = cmds.rename(om.MFnDagNode(shape).fullPathName(), name)
        cmds.sets(name, edit=True, forceElement="initialShadingGroup")
    return cmds.ls(name, long=True)[0]


def _ground(parent, blocks):
    points, counts, connects = ground_faces(blocks)
    shapes = cmds.listRelatives(parent, shapes=True, fullPath=True)
    if not shapes:
        _mesh(parent, points, counts, connects, "cityStreetsShape")
    elif counts:  # filling a mesh with nothing leaves its old faces, so no blocks hides it
        om.MFnMesh(_path(shapes[0])).createInPlace(_vertices(points), counts, connects)
    _show(parent, bool(counts))


def _pinned(plug):
    """A plug update() can't move: locked, or driven, as a key is, which Maya still lets one set."""
    driven = [plug]
    if plug.isCompound:  # translate, rotate and scale: a key drives one child, as rotateY
        driven += [plug.child(i) for i in range(plug.numChildren())]
    free = plug.isFreeToChange() == om.MPlug.kFreeToChange
    return not free or any(p.isDestination for p in driven)


def _unmoved(city, streets):
    """Refuses a group of the city's, or its paint ground, that something above it or its own
    unlocked channels moved: what it holds would stand away from the layout (spec req 13)."""
    groups = [_linked(city, "boxes"), streets]
    groups += cmds.listConnections(f"{city}.placement_group", destination=False) or []
    for node in groups:
        _check_unmoved(node, _IDENTITY)
    for ground in cmds.listConnections(f"{city}.ground", destination=False) or []:
        floats = om.MDistance.uiToInternal(cmds.getAttr(f"{city}.map_cell") / 5)  # as paint_ground
        _check_unmoved(ground, (*_IDENTITY[:13], floats, *_IDENTITY[14:]))


def _check_unmoved(node, own):
    if any(
        abs(a - b) > 1e-9 for a, b in zip(cmds.getAttr(f"{node}.worldMatrix[0]"), own, strict=True)
    ):
        raise Unseen(f"{node.split('|')[-1]} was moved or parented: undo that")


def ready(city, layout):
    """What update() draws a layout with: (street ground, {lot id: box node}, the cube, lot ids
    with no box yet, copied boxes). Refuses, before anything changes, what update() couldn't draw
    with."""
    streets, (have, cube, copies) = _linked(city, "streets"), _drawn(city)
    _unmoved(city, streets)
    missing = [box.lot_id for box in layout.boxes if box.lot_id not in have]
    if missing and not cube:
        raise CityError(f"the city's {_DRAWN['cube']} was deleted: undo the delete")
    written = [(streets, ("visibility",))]  # what update() writes: a box's place, and showing it
    written += [(node, ("visibility", "translate", "rotate", "scale")) for node in have.values()]
    for node, attributes in written:
        fn = om.MFnDagNode(_path(node))
        for attribute in attributes:
            if _pinned(fn.findPlug(attribute, False)):
                name = node.split("|")[-1]
                raise Unseen(f"{name}'s {attribute} is locked or connected: free it")
    return streets, have, cube, missing, copies


def update(drawing, layout, hidden=frozenset()):
    """Redraws boxes and ground, from ready(), to show a layout, but for the `hidden` lots'
    boxes. Returns a warning for copied boxes."""
    streets, have, cube, missing, copies = drawing
    if missing:
        with undo.off():
            for lot_id in missing:
                have[lot_id] = _new_box(cube, lot_id)
    wanted = {box.lot_id: box for box in layout.boxes}
    for lot_id, node in have.items():
        _show(node, lot_id in wanted and lot_id not in hidden)
        if lot_id in wanted:
            _place(node, wanted[lot_id])
    _ground(streets, layout.blocks)
    return (
        [f"{', '.join(copies)}: a copied box isn't part of the city: delete it"] if copies else []
    )


def create(city, layout):
    """Draws a new city and links it to the node. Part of Create city's undo step."""
    group = cmds.createNode("transform", name="cityBoxes")
    cube = cmds.polyCube(name="cityBox", width=1, height=1, depth=1, constructionHistory=False)[0]
    cube = cmds.parent(cube, group)[0]
    cmds.setAttr(f"{cube}.visibility", False)  # the cube every box instances
    ground = cmds.createNode("transform", name="cityStreets")
    lock(group)
    lock(ground)
    cmds.connectAttr(f"{group}.message", f"{city}.boxes")
    cmds.connectAttr(f"{ground}.message", f"{city}.streets")
    shape = cmds.listRelatives(cube, shapes=True, fullPath=True)[0]
    cmds.connectAttr(f"{shape}.message", f"{city}.cube")
    update(ready(city, layout), layout)


def paint_ground(grid):
    """The paint ground for a paint grid, mid grey (map value 0), its colors on show.

    It floats block_size / 20 over the street ground: seen from across a city, a smaller gap
    lets the street ground show through it. Returns its shape.
    """
    origin, cell, columns, rows = grid
    ground = cmds.createNode("transform", name="cityGround")
    cmds.setAttr(f"{ground}.translateY", cell / 5)  # the cell is block_size / 4
    lock(ground)
    shape = _mesh(ground, *paint_plane(origin, cell, columns, rows), "cityGroundShape")
    mesh = om.MFnMesh(_path(shape))
    mesh.setVertexColors([om.MColor((0.5, 0.5, 0.5))] * mesh.numVertices, range(mesh.numVertices))
    cmds.setAttr(f"{shape}.displayColors", True)
    return shape
