"""The city's inputs read from the scene, and the Create city and Add center actions."""

import ctypes
from contextlib import contextmanager
from dataclasses import fields

import maya.api.OpenMaya as om
from maya import cmds

from citylayout import LayoutError, PaintedMap, Params, generate
from citylayout.geometry import area_centroid, parse_outline
from citylayout.model import check_params
from citymaya import draw
from citymaya.rules import (
    CityError,
    combine_map,
    paint_grid,
    paint_value,
    sample_image,
    sample_params,
)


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


def _plug(city, name):
    return om.MFnDependencyNode(om.MSelectionList().add(city).getDependNode(0)).findPlug(
        name, False
    )


def _paint(city):
    """Map values from the paint ground's colors, vertex by vertex; [] with no paint ground."""
    plug = _plug(city, "ground")
    if not plug.isDestination:
        return []
    plug.asMObject()  # reading the plug cleans it: live update's cue
    shape = cmds.listConnections(f"{city}.ground", destination=False, shapes=True)[0]
    colors = om.MFnMesh(om.MSelectionList().add(shape).getDagPath(0)).getVertexColors()
    return [paint_value(None if c.r < 0 else (c.r, c.g, c.b)) for c in colors]


def _store_map(city):
    """Rewrites the node's map when the paint or image changed. Through OpenMaya: no undo step."""
    values = combine_map(_paint(city), cmds.getAttr(f"{city}.map_image_values") or [])
    if values != (cmds.getAttr(f"{city}.map_values") or []):
        data = om.MFnDoubleArrayData().create(om.MDoubleArray(values))
        _plug(city, "map_values").setMObject(data)


def painted_map(city):
    """The painted map stored on the node, or None when nothing is stored."""
    values = cmds.getAttr(f"{city}.map_values") or []
    if not values:
        return None
    columns = cmds.getAttr(f"{city}.map_columns")
    origin = (cmds.getAttr(f"{city}.map_origin_x"), cmds.getAttr(f"{city}.map_origin_z"))
    rows = tuple(tuple(values[i : i + columns]) for i in range(0, len(values), columns))
    return PaintedMap(origin, cmds.getAttr(f"{city}.map_cell"), rows)


def _layout(city, angle):
    _store_map(city)
    with _refused():
        return generate(outline(city), centers(city), params(city), painted_map(city), angle)


def _connect_center(city, position):
    locator = cmds.spaceLocator(name="cityCenter1")[0]
    cmds.move(position[0], 0, position[1], locator, absolute=True)
    shape = cmds.listRelatives(locator, shapes=True, fullPath=True)[0]
    index = max(cmds.getAttr(f"{city}.centers", multiIndices=True) or [], default=-1) + 1
    cmds.connectAttr(f"{shape}.worldPosition[0]", f"{city}.centers[{index}]")
    return locator


def _fit_cameras(block_size):
    """Raises perspective cameras' clip planes to see a whole city with clean depth.

    A meters scene's cameras see 1 mm to 100 m: past 100 m the city is cut off, and from across
    it faces fight for depth. Near goes to at least block_size / 200, far to block_size * 1000.
    """
    for camera in cmds.ls(type="camera"):
        if not cmds.getAttr(f"{camera}.orthographic"):
            for plane, least in (
                ("nearClipPlane", block_size / 200),
                ("farClipPlane", block_size * 1000),
            ):
                if cmds.getAttr(f"{camera}.{plane}") < least:
                    cmds.setAttr(f"{camera}.{plane}", least)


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
        _fit_cameras(params(city).block_size)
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
    draw.update(city, layout, _hidden(city))
    return _too_small(layout)


def layout(city):
    """The layout the city shows: generate() on its inputs, at its stored grid angle."""
    return _layout(city, cmds.getAttr(f"{city}.grid_angle"))


def _hidden(city):
    """Lots whose boxes an unlocked placement stands in for (spec req 11)."""
    lots = set()
    for placement in cmds.listConnections(f"{city}.placements", destination=False) or []:
        if not cmds.getAttr(f"{placement}.locked"):
            lots.update(cmds.getAttr(f"{placement}.lotIds") or [])
    return lots


def refit_grid(city):
    """Turns the grid to the angle the generator picks for the outline now, as one undo step.

    Undo puts grid_angle back; live update then redraws the boxes at it.
    """
    layout = _layout(city, None)
    with _one_undo_step("Refit grid"):
        cmds.setAttr(f"{city}.grid_angle", layout.angle)
        draw.update(city, layout)
    return _too_small(layout)


def _grid(city):
    """The map grid: the stored one while a paint ground or an image uses it, so the two line up
    vertex for vertex; otherwise a new one over the outline. Refuses bad settings."""
    with _refused():
        check_params(params(city))
    if _plug(city, "ground").isDestination or cmds.getAttr(f"{city}.map_image_values"):
        origin = (cmds.getAttr(f"{city}.map_origin_x"), cmds.getAttr(f"{city}.map_origin_z"))
        cell = cmds.getAttr(f"{city}.map_cell")
        return origin, cell, cmds.getAttr(f"{city}.map_columns"), cmds.getAttr(f"{city}.map_rows")
    return paint_grid(outline(city), params(city).block_size)


def _store_grid(city, grid):
    (x, z), cell, columns, rows = grid
    for name, value in (("origin_x", x), ("origin_z", z), ("cell", cell)):
        cmds.setAttr(f"{city}.map_{name}", value)
    cmds.setAttr(f"{city}.map_columns", columns)
    cmds.setAttr(f"{city}.map_rows", rows)


def paint_ground(city):
    """A ground plane on the map grid to paint the map on, connected to the city, as one undo
    step. Returns its transform."""
    if _plug(city, "ground").isDestination:
        raise CityError("this city already has a paint ground; delete it to make a new one")
    grid = _grid(city)
    with _one_undo_step("Paint ground"):
        shape = draw.paint_ground(grid)
        _store_grid(city, grid)
        cmds.connectAttr(f"{shape}.outMesh", f"{city}.ground")
    return cmds.listRelatives(shape, parent=True, fullPath=True)[0]


def load_map_image(city, path):
    """Lays an image over the map grid, top toward -Z, as one undo step. Its values are kept on
    the city, so the scene doesn't need the file again."""
    grid = _grid(city)
    image = om.MImage()
    try:
        image.readFromFile(path)  # any format Maya reads, as 8-bit RGBA, bottom row first
    except RuntimeError:
        raise CityError(f"Maya can't read {path} as an image") from None
    width, height = image.getSize()
    pixels = (ctypes.c_ubyte * (width * height * 4)).from_address(image.pixels())
    values = sample_image(pixels, width, height, grid[2], grid[3])
    with _one_undo_step("Load map image"):
        _store_grid(city, grid)
        cmds.setAttr(f"{city}.map_image", path, type="string")
        cmds.setAttr(f"{city}.map_image_values", values, type="doubleArray")
