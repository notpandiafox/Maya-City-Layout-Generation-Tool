"""The city's inputs read from the scene, and the Create city and Add center actions."""

import ctypes
from contextlib import contextmanager
from dataclasses import fields

import maya.api.OpenMaya as om
from maya import cmds

from citylayout import Box, Layout, LayoutError, Lot, PaintedMap, Params, generate
from citylayout.footprint import covered
from citylayout.geometry import area_centroid, parse_outline
from citylayout.model import check_params
from citymaya import draw, placed, undo
from citymaya.rules import (
    CityError,
    combine_map,
    lost_lots,
    paint_grid,
    paint_value,
    sample_image,
    sample_params,
)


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
    shapes = cmds.listConnections(f"{city}.outline", destination=False, shapes=True)
    if not shapes:
        raise CityError("the city's curve was deleted: undo the delete")
    return _sample(_curve(shapes[0]), om.MSpace.kWorld)


def centers(city):
    """The connected centers' positions (x, z), in scene units."""
    plug, found = draw.plug(city, "centers"), []
    for index in plug.getExistingArrayAttributeIndices():
        x, _, z = cmds.getAttr(f"{city}.centers[{index}]")[0]
        if plug.elementByLogicalIndex(index).isDestination:  # a deleted center leaves its element
            found.append((x, z))
    return found


def params(city):
    """The node's settings, as the generator's Params."""
    return Params(**{f.name: cmds.getAttr(f"{city}.{f.name}") for f in fields(Params)})


def _paint(city):
    """Map values from the paint ground's colors, vertex by vertex; [] with no paint ground.
    Refuses a deleted one: the paint lives on it, so only undo brings it back (spec req 4)."""
    plug = draw.plug(city, "ground")
    if not plug.isDestination:
        if cmds.attributeQuery("has_ground", node=city, exists=True):
            raise CityError("the city's paint ground was deleted: undo the delete")
        return []
    plug.asMObject()  # reading the plug cleans it: live update's cue
    shape = cmds.listConnections(f"{city}.ground", destination=False, shapes=True)[0]
    colors = om.MFnMesh(om.MSelectionList().add(shape).getDagPath(0)).getVertexColors()
    grid = cmds.getAttr(f"{city}.map_columns") * cmds.getAttr(f"{city}.map_rows")
    if len(colors) != grid:
        raise CityError(
            f"the paint ground's mesh was changed ({len(colors)} vertices, the map grid has "
            f"{grid}): undo that edit"
        )
    return [paint_value(None if c.r < 0 else (c.r, c.g, c.b)) for c in colors]


def _map_values(city):
    """The map the paint and image give now, as map_values holds it."""
    return combine_map(_paint(city), cmds.getAttr(f"{city}.map_image_values") or [])


def _store_map(city, values):
    """Rewrites the node's map when it changed. Through OpenMaya: no undo step."""
    if values != (cmds.getAttr(f"{city}.map_values") or []):
        data = om.MFnDoubleArrayData().create(om.MDoubleArray(values))
        draw.plug(city, "map_values").setMObject(data)


def painted_map(city):
    """The painted map stored on the node, or None when nothing is stored."""
    return _map(city, cmds.getAttr(f"{city}.map_values") or [])


def _map(city, values):
    if not values:
        return None
    columns = cmds.getAttr(f"{city}.map_columns")
    origin = (cmds.getAttr(f"{city}.map_origin_x"), cmds.getAttr(f"{city}.map_origin_z"))
    rows = tuple(tuple(values[i : i + columns]) for i in range(0, len(values), columns))
    return PaintedMap(origin, cmds.getAttr(f"{city}.map_cell"), rows)


def _cpp(city):
    """True when the city is the C++ node, whose outputs hold its layout."""
    return cmds.attributeQuery("ok", node=city, exists=True)


def _pairs(values):
    return tuple(zip(values[0::2], values[1::2], strict=True))


def _computed(city):
    """The layout the C++ node computed. Reading `ok` runs its compute, which reads every input
    and so cleans them: live update's cue, as outline() is for the Python node."""
    if not cmds.getAttr(f"{city}.ok"):
        raise CityError(cmds.getAttr(f"{city}.error_message"))

    def get(name):
        return cmds.getAttr(f"{city}.{name}") or []  # an empty array reads as None

    angle = cmds.getAttr(f"{city}.angle")
    corners, blocks = _pairs(get("lot_corners")), _pairs(get("blocks"))
    lots = zip(get("lot_ids"), get("lot_influence"), strict=True)
    boxes = zip(
        get("box_lot_ids"),
        _pairs(get("box_centers")),
        get("box_widths"),
        get("box_depths"),
        get("box_heights"),
        strict=True,
    )
    return Layout(
        angle,
        tuple(blocks[i : i + 4] for i in range(0, len(blocks), 4)),
        tuple(Lot(lot_id, corners[4 * k : 4 * k + 4], f) for k, (lot_id, f) in enumerate(lots)),
        tuple(Box(lot_id, c, w, d, angle, h) for lot_id, c, w, d, h in boxes),
    )


def _layout(city, map_values):
    """The layout for this map at the city's stored grid angle: the C++ node's outputs, or
    generate(). The stored map stays as it was: only redraw changes it, after its checks."""
    if _cpp(city):
        stored = cmds.getAttr(f"{city}.map_values") or []
        _store_map(city, map_values)  # the C++ node reads the map from itself
        try:
            return _computed(city)
        finally:
            _store_map(city, stored)
    return _generate(city, map_values, cmds.getAttr(f"{city}.grid_angle"))


def _generate(city, map_values, angle):
    with _refused():
        painted = _map(city, map_values)
        return generate(outline(city), centers(city), params(city), painted, angle)


def _fit_angle(city):
    """The grid angle generate() picks for the outline now."""
    if _cpp(city):
        layout(city)  # refuses bad input as generate() does
        return cmds.getAttr(f"{city}.fit_angle")
    return _generate(city, _map_values(city), None).angle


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
        size = f"{Params().block_size:g}"
        warnings.append(
            f"the scene unit is {unit}; sizes are read in scene units and the defaults suit "
            f"meters (block_size {size} is {size} {unit} here)"
        )
    with undo.one_step("Create city"):
        city = cmds.createNode("cityLayout", name="city")
        cmds.setAttr(f"{city}.grid_angle", layout.angle)
        cmds.connectAttr(f"{shapes[0]}.worldSpace[0]", f"{city}.outline")
        _connect_center(city, middle)
        draw.create(city, layout)
        _fit_cameras(params(city).block_size)
    return city, warnings


def middle(city):
    """The outline's middle (x, z), refusing an outline the generator can't use."""
    with _refused():
        return area_centroid(parse_outline(outline(city)))


def add_center(city):
    """A new center at the outline's middle, connected to the city, as one undo step."""
    at = middle(city)
    with undo.one_step("Add center"):
        return _connect_center(city, at)


def redraw(city):
    """Redraws the city from its inputs and settings, adding no undo step. Returns warnings.

    Raises CityError on bad input, leaving the last good city as it is: everything is read and
    checked before anything is written.
    """
    placed.lock_stages()
    map_values = _map_values(city)
    layout = _layout(city, map_values)
    stands = placed.read(city)
    copies = placed.copies(stands)
    relinked = placed.relinks(stands)
    lost = lost_lots([(p.name, p.lot_ids) for p in stands if not p.locked], _ids(layout))
    if lost:
        named = "; ".join(f"{name} on {', '.join(lot_ids)}" for name, lot_ids in lost)
        raise CityError(
            f"this edit removes lots under unlocked placements ({named}), so the city stopped: "
            "lock or remove those placements, or undo the edit"
        )
    moves = placed.frame_moves(stands, layout)
    drawing = draw.ready(city, layout)
    # From here on it only writes.
    _store_map(city, map_values)
    if moves or copies or relinked:
        with undo.off():
            for relink in relinked:
                placed.relink(*relink)
            for copy in copies:  # before a frame moves with one inside
                placed.join(city, copy.path, stands)
            for frame, place in moves:
                draw.stand(frame, place)
        stands = placed.read(city)
    hidden = set()
    for p in stands:  # spec req 11
        on_lots = p.lot_ids and not p.locked
        hidden.update(p.lot_ids if on_lots else covered(p.corners, layout.boxes))
    copied_boxes = draw.update(drawing, layout, hidden)
    shape = parse_outline(outline(city)) if stands else ()
    streets = placed.street_warnings(stands, layout, shape)
    return _too_small(layout) + copied_boxes + streets + placed.left_behind(stands)


def layout(city):
    """The layout the city shows: generate() on its inputs, at its stored grid angle."""
    return _layout(city, _map_values(city))


def _ids(layout):
    return {lot.id for lot in layout.lots}


def refit_grid(city):
    """Turns the grid to the angle the generator picks for the outline now, as one undo step.

    Undo puts grid_angle back; live update then redraws the boxes at it.
    """
    angle = _fit_angle(city)
    with undo.one_step("Refit grid"):
        cmds.setAttr(f"{city}.grid_angle", angle)
    return redraw(city)  # moves unlocked placements too, or stops on a lost lot


def _grid(city, image_keeps=True):
    """The map grid: the stored one while a paint ground or (if `image_keeps`) an image uses it,
    so the two line up vertex for vertex; otherwise a new one over the outline. Refuses bad
    settings."""
    with _refused():
        check_params(params(city))
    image = image_keeps and cmds.getAttr(f"{city}.map_image_values")
    if draw.plug(city, "ground").isDestination or image:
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
    if draw.plug(city, "ground").isDestination:
        raise CityError("this city already has a paint ground; delete it to make a new one")
    grid = _grid(city)
    with undo.one_step("Paint ground"):
        shape = draw.paint_ground(grid)
        _store_grid(city, grid)
        cmds.connectAttr(f"{shape}.outMesh", f"{city}.ground")
        if not cmds.attributeQuery("has_ground", node=city, exists=True):  # after a deleted one
            cmds.addAttr(city, longName="has_ground", attributeType="message")  # undo takes it
    return cmds.listRelatives(shape, parent=True, fullPath=True)[0]


def load_map_image(city, path):
    """Lays an image over the map grid, top toward -Z, as one undo step. Its values are kept on
    the city, so the scene doesn't need the file again."""
    grid = _grid(city, image_keeps=False)  # a new image fits the outline as it is now (spec req 7)
    image = om.MImage()
    try:
        image.readFromFile(path)  # any format Maya reads, as 8-bit RGBA, bottom row first
    except RuntimeError:
        raise CityError(f"Maya can't read {path} as an image") from None
    width, height = image.getSize()
    pixels = (ctypes.c_ubyte * (width * height * 4)).from_address(image.pixels())
    values = sample_image(pixels, width, height, grid[2], grid[3])
    with undo.one_step("Load map image"):
        _store_grid(city, grid)
        cmds.setAttr(f"{city}.map_image", path, type="string")
        cmds.setAttr(f"{city}.map_image_values", values, type="doubleArray")
