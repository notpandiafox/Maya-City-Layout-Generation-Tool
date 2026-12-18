"""The city's inputs read from the scene, and the Create city and Add center actions."""

from contextlib import contextmanager
from dataclasses import fields

import maya.api.OpenMaya as om
from maya import cmds

from citylayout import LayoutError, Params, generate
from citylayout.geometry import area_centroid, parse_outline
from citymaya import draw
from citymaya.rules import CityError, sample_params


@contextmanager
def _one_undo_step(name):
    cmds.undoInfo(openChunk=True, chunkName=name)
    try:
        yield
    finally:
        cmds.undoInfo(closeChunk=True)


@contextmanager
def _refused():
    """The generator's refusals, as the tool's."""
    try:
        yield
    except LayoutError as error:
        raise CityError(str(error)) from None


def _too_small(layout):
    return [] if layout.lots else ["the outline is too small for any lot: lower block_size"]


def _sample(curve, space):
    """200 points (x, z) along a closed curve, in scene units. The API works in centimeters."""
    if curve.form == om.MFnNurbsCurve.kOpen:
        raise CityError("the curve must be closed (Curves > Open/Close)")
    to_ui = om.MDistance.internalToUI
    points = (curve.getPointAtParam(t, space) for t in sample_params(*curve.knotDomain))
    return [(to_ui(p.x), to_ui(p.z)) for p in points]


def _curve(shape):
    return om.MFnNurbsCurve(om.MSelectionList().add(shape).getDagPath(0))


def outline(city):
    """The curve connected to the city, sampled in world space: the outline generate() gets."""
    node = om.MFnDependencyNode(om.MSelectionList().add(city).getDependNode(0))
    node.findPlug("outline", False).asMObject()  # reading the plug cleans it: live update's cue
    shape = cmds.listConnections(f"{city}.outline", destination=False, shapes=True)[0]
    return _sample(_curve(shape), om.MSpace.kWorld)


def centers(city):
    """The connected centers' positions (x, z), in scene units."""
    indices = cmds.getAttr(f"{city}.centers", multiIndices=True) or []
    return [(x, z) for x, _, z in (cmds.getAttr(f"{city}.centers[{i}]")[0] for i in indices)]


def params(city):
    """The node's settings, as the generator's Params."""
    return Params(**{f.name: cmds.getAttr(f"{city}.{f.name}") for f in fields(Params)})


def _layout(city, angle):
    with _refused():
        return generate(outline(city), centers(city), params(city), angle=angle)


def _connect_center(city, position):
    locator = cmds.spaceLocator(name="cityCenter1")[0]
    cmds.move(position[0], 0, position[1], locator, absolute=True)
    shape = cmds.listRelatives(locator, shapes=True, fullPath=True)[0]
    index = max(cmds.getAttr(f"{city}.centers", multiIndices=True) or [], default=-1) + 1
    cmds.connectAttr(f"{shape}.worldPosition[0]", f"{city}.centers[{index}]")
    return locator


def create_city(curve):
    """The city for a closed NURBS curve, made as one undo step. Returns (city, warnings).

    Raises CityError, drawing nothing, when the curve or the layout can't be used.
    """
    if cmds.ls(type="cityLayout"):
        raise CityError("this scene already has a city: one city per scene")
    shapes = cmds.ls(curve, dag=True, type="nurbsCurve", noIntermediate=True, long=True)
    if len(shapes) != 1:
        raise CityError("select one closed NURBS curve")
    sampled = _sample(_curve(shapes[0]), om.MSpace.kWorld)
    with _refused():
        middle = area_centroid(parse_outline(sampled))
        layout = generate(sampled, (middle,))
    warnings = _too_small(layout)
    unit = cmds.currentUnit(query=True, linear=True)
    if unit != "m":
        warnings.append(
            f"the scene unit is {unit}; the tool's sizes are in meters (block_size 20 = 20 m)"
        )
    with _one_undo_step("Create city"):
        city = cmds.createNode("cityLayout", name="city")
        cmds.setAttr(f"{city}.grid_angle", layout.angle)
        cmds.connectAttr(f"{shapes[0]}.worldSpace[0]", f"{city}.outline")
        _connect_center(city, middle)
        draw.create(city, layout)
    return city, warnings


def add_center(city):
    """A new center at the outline's middle, connected to the city, as one undo step."""
    with _refused():
        middle = area_centroid(parse_outline(outline(city)))
    with _one_undo_step("Add center"):
        return _connect_center(city, middle)


def redraw(city):
    """Redraws the city from its inputs and settings, adding no undo step. Returns warnings.

    Raises CityError on bad input, leaving the last good city as it is.
    """
    layout = _layout(city, cmds.getAttr(f"{city}.grid_angle"))
    draw.update(city, layout)
    return _too_small(layout)


def refit_grid(city):
    """Turns the grid to the angle the generator picks for the outline now, as one undo step.

    Undo puts grid_angle back; live update then redraws the boxes at it.
    """
    layout = _layout(city, None)
    with _one_undo_step("Refit grid"):
        cmds.setAttr(f"{city}.grid_angle", layout.angle)
        draw.update(city, layout)
    return _too_small(layout)
