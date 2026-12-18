"""Draws a layout: one box per built lot, all instancing one cube, and the blocks' ground."""

import maya.api.OpenMaya as om
from maya import cmds

from citymaya.rules import box_transform, ground_faces


def _linked(city, attribute):
    return cmds.ls(cmds.listConnections(f"{city}.{attribute}", destination=False), long=True)[0]


def boxes(city):
    """{lot id: box node}. Found by each box's lotId, so renaming a box doesn't lose it."""
    children = cmds.listRelatives(_linked(city, "boxes"), children=True, fullPath=True) or []
    return {
        cmds.getAttr(f"{node}.lotId"): node
        for node in children
        if cmds.attributeQuery("lotId", node=node, exists=True)
    }


def streets(city):
    """The ground mesh: one face per block, so the gaps between faces read as streets."""
    return cmds.listRelatives(_linked(city, "streets"), shapes=True, fullPath=True)[0]


def _ground(parent, blocks):
    points, counts, connects = ground_faces(blocks)
    if not counts:
        return
    to_cm = om.MDistance.uiToInternal  # the API works in centimeters
    vertices = [om.MPoint(to_cm(x), y, to_cm(z)) for x, y, z in points]
    shape = om.MFnMesh().create(
        vertices, counts, connects, parent=om.MSelectionList().add(parent).getDependNode(0)
    )
    # shortcut: the API makes this shape outside the undo queue, so a redo after undoing Create
    # city brings the ground back empty. The redraw in M3 refills it.
    name = cmds.rename(om.MFnDagNode(shape).fullPathName(), "cityStreetsShape")
    cmds.sets(name, edit=True, forceElement="initialShadingGroup")


def create(city, layout):
    """Draws a new city's boxes and ground and links them to it. Part of Create city's undo step."""
    group = cmds.createNode("transform", name="cityBoxes")
    cube = cmds.polyCube(name="cityBox", width=1, height=1, depth=1, constructionHistory=False)[0]
    cube = cmds.parent(cube, group)[0]
    for box in layout.boxes:
        node = cmds.ls(cmds.instance(cube, name=box.lot_id)[0], long=True)[0]
        translate, rotate, scale = box_transform(box)
        cmds.setAttr(f"{node}.translate", *translate)
        cmds.setAttr(f"{node}.rotate", *rotate)
        cmds.setAttr(f"{node}.scale", *scale)
        cmds.addAttr(node, longName="lotId", dataType="string")
        cmds.setAttr(f"{node}.lotId", box.lot_id, type="string")
    cmds.setAttr(f"{cube}.visibility", False)  # the cube every box instances
    ground = cmds.createNode("transform", name="cityStreets")
    _ground(ground, layout.blocks)
    cmds.connectAttr(f"{group}.message", f"{city}.boxes")
    cmds.connectAttr(f"{ground}.message", f"{city}.streets")
