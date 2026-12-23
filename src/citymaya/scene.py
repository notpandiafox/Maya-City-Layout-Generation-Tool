"""The city's inputs read from the scene, and the Create city and Add center actions."""

import ctypes
from contextlib import contextmanager
from dataclasses import fields

import maya.api.OpenMaya as om
from maya import cmds

from citylayout import LayoutError, PaintedMap, Params, generate
from citylayout.footprint import covered, footprint
from citylayout.geometry import area_centroid, parse_outline, point_in_polygon
from citylayout.model import check_params
from citymaya import draw
from citymaya.rules import (
    CityError,
    combine_map,
    follow,
    leaves,
    lost_lots,
    lot_frame,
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
    shapes = cmds.listConnections(f"{city}.outline", destination=False, shapes=True)
    if not shapes:
        raise CityError("the city's curve was deleted: undo the delete")
    return _sample(_curve(shapes[0]), om.MSpace.kWorld)


def centers(city):
    """The connected centers' positions (x, z), in scene units."""
    plug, found = _plug(city, "centers"), []
    for index in plug.getExistingArrayAttributeIndices():
        x, _, z = cmds.getAttr(f"{city}.centers[{index}]")[0]
        if plug.elementByLogicalIndex(index).isDestination:  # a deleted center leaves its element
            found.append((x, z))
    return found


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
    grid = cmds.getAttr(f"{city}.map_columns") * cmds.getAttr(f"{city}.map_rows")
    if len(colors) != grid:
        raise CityError(
            f"the paint ground's mesh was changed ({len(colors)} vertices, the map grid has "
            f"{grid}): undo that edit, or delete the paint ground and press Paint ground again"
        )
    return [paint_value(None if c.r < 0 else (c.r, c.g, c.b)) for c in colors]


def _map_values(city):
    """The map the paint and image give now, as map_values holds it."""
    return combine_map(_paint(city), cmds.getAttr(f"{city}.map_image_values") or [])


def _store_map(city, values):
    """Rewrites the node's map when it changed. Through OpenMaya: no undo step."""
    if values != (cmds.getAttr(f"{city}.map_values") or []):
        data = om.MFnDoubleArrayData().create(om.MDoubleArray(values))
        _plug(city, "map_values").setMObject(data)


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


def _generate(city, angle, map_values):
    with _refused():
        painted = _map(city, map_values)
        return generate(outline(city), centers(city), params(city), painted, angle)


def _layout(city, angle):
    return _generate(city, angle, _map_values(city))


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

    Raises CityError on bad input, leaving the last good city as it is: everything is read and
    checked before anything is written.
    """
    map_values = _map_values(city)
    layout = _generate(city, cmds.getAttr(f"{city}.grid_angle"), map_values)
    placed = _placed(city)
    unlocked = [(path, lot_ids) for path, locked, lot_ids, _ in placed if not locked]
    lost = lost_lots([(path.split("|")[-1], lot_ids) for path, lot_ids in unlocked], _ids(layout))
    if lost:
        named = "; ".join(f"{name} on {', '.join(lot_ids)}" for name, lot_ids in lost)
        raise CityError(
            f"this edit removes lots under unlocked placements ({named}), so the city stopped: "
            "lock or remove those placements, or undo the edit"
        )
    moves = _moves(placed, layout)
    drawing = draw.ready(city, layout)
    # From here on it only writes.
    _store_map(city, map_values)
    _follow(moves)
    stands = _stands(city, placed)
    hidden = set()
    for _, locked, lot_ids, corners in stands:  # spec req 11
        hidden.update(lot_ids if lot_ids and not locked else covered(corners, layout.boxes))
    draw.update(drawing, layout, hidden)
    shape = parse_outline(outline(city)) if stands else ()
    return _too_small(layout) + _street_warnings(stands, layout, shape)


def layout(city):
    """The layout the city shows: generate() on its inputs, at its stored grid angle."""
    return _layout(city, cmds.getAttr(f"{city}.grid_angle"))


def _ids(layout):
    return {lot.id for lot in layout.lots}


def _placed(city):
    """(long path, locked, lot ids, link index) of each placement. Reading each link's value
    cleans it, so the next lock change dirties the city again."""
    plug = _plug(city, "placements")
    placed = []
    for index in plug.getExistingArrayAttributeIndices():
        link = plug.elementByLogicalIndex(index)
        if link.isDestination:  # a removed placement leaves its element unlinked
            path = om.MFnDagNode(link.source().node()).fullPathName()
            placed.append((path, link.asBool(), cmds.getAttr(f"{path}.lotIds") or [], index))
    return placed


def _stands(city, placed):
    """(name, locked, lot ids, footprint corners) of each placement where it stands now. Reading
    its matrix link cleans it, so the next move dirties the city again."""
    matrices = _plug(city, "placement_matrices")
    stands = []
    for path, locked, lot_ids, index in placed:
        matrices.elementByLogicalIndex(index).asMObject()
        x, _, z = cmds.getAttr(f"{path}.translate")[0]
        corners = footprint(cmds.getAttr(f"{path}.extent"), (x, z), cmds.getAttr(f"{path}.rotateY"))
        stands.append((path.split("|")[-1], locked, lot_ids, corners))
    return stands


def _street_warnings(stands, layout, shape):
    """A warning for each placement reaching past its block or the outline (spec req 15)."""
    here, warnings = _ids(layout), []
    for name, _, lot_ids, corners in stands:
        if lot_ids and here.issuperset(lot_ids):
            center = lot_frame(lot_ids, layout)[:2]
            block = next(b for b in layout.blocks if point_in_polygon(center, b))
            if leaves(corners, block):
                warnings.append(f"{name} leaves its block")
        if leaves(corners, shape):
            warnings.append(f"{name} leaves the outline")
    return warnings


def _moves(placed, layout):
    """(path, new frame, new translate, new rotateY) of each placement whose lots moved; a locked
    one's last two are None. Refuses an unlocked one that can't be moved."""
    here, moves = _ids(layout), []
    for path, locked, lot_ids, _ in placed:
        if not lot_ids or not here.issuperset(lot_ids):
            continue
        old, new = tuple(cmds.getAttr(f"{path}.frame")), lot_frame(lot_ids, layout)
        if old == new:
            continue
        if locked:
            moves.append((path, new, None, None))
            continue
        if not all(cmds.getAttr(f"{path}.{a}", settable=True) for a in ("translate", "rotateY")):
            name = path.split("|")[-1]
            raise CityError(
                f"{name}'s translate or rotateY is locked or connected, so it can't follow its "
                f"lot: free it, or press Lock / Unlock on {name}"
            )
        x, y, z = cmds.getAttr(f"{path}.translate")[0]
        (x, z), turn = follow((x, z), cmds.getAttr(f"{path}.rotateY"), old, new)
        moves.append((path, new, (x, y, z), turn))
    return moves


def _follow(moves):
    """Moves unlocked placements with their lots, keeping the artist's nudge (spec req 12).
    Every placement whose lots are all here then remembers their frame, so a locked one that
    is unlocked later stays where it is and follows from there."""
    with draw._undo_off():
        for path, frame, translate, turn in moves:
            if translate:
                cmds.setAttr(f"{path}.translate", *translate)
                cmds.setAttr(f"{path}.rotateY", turn)
            cmds.setAttr(f"{path}.frame", frame, type="doubleArray")


def refit_grid(city):
    """Turns the grid to the angle the generator picks for the outline now, as one undo step.

    Undo puts grid_angle back; live update then redraws the boxes at it.
    """
    layout = _layout(city, None)
    with _one_undo_step("Refit grid"):
        cmds.setAttr(f"{city}.grid_angle", layout.angle)
    return redraw(city)  # moves unlocked placements too, or stops on a lost lot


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
