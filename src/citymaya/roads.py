"""Shows the roads: one mayaUSD shape, cityRoads, on a stage that lives only in memory.

The stage has a PointInstancer per shape, which repeats its mesh wherever the layout needs it.
Writing to a stage adds no undo step.

The stage is turned to the grid, and an instancer picks from its mesh at four quarter turns. Its own
rotations won't do: `orientations` are half floats, off by 14 mm at a street's end, and Maya draws
pieces with `orientationsf` black.

A stage set on the shape itself would be the shape's to save: mayaUSD asks where to, or writes a
USD file next to the scene. So the stage is the value of an attribute of cityStreets, which Maya
never saves, and the shape gets it through a connection.

A shape the artist swapped has a second set of quarter turns, `swap_0` to `swap_3`, which show their
file. Its path is on the city node, in `road_street` and so on.

pxr and mayaUsd are imported inside the functions: importing mayaUsd before its plug-in is loaded
crashes Maya.
"""

from pathlib import Path

import maya.api.OpenMaya as om
from maya import cmds

from citylayout.road_kit import kit
from citylayout.roads import KIT_SHAPES, fit_roads, pieces
from citymaya import assets, draw
from citymaya.rules import CityError, road_fit_warnings

STAGE = "mayaUsdProxyShape"
NAME = "cityRoads"
ROOT = "/Roads"


def load():
    cmds.loadPlugin("mayaUsdPlugin", quiet=True)


def create(city):
    """The roads' shape, linked to the city, with nothing on it yet. Needs load() first."""
    streets = cmds.createNode("transform", name="cityStreets", skipSelect=True)
    draw.lock(streets)
    cmds.addAttr(
        streets, longName="roadStage", dataType="pxrUsdStageData", storable=False, hidden=True
    )
    shape = cmds.createNode(STAGE, name=NAME, parent=streets, skipSelect=True)
    shape = cmds.ls(shape, long=True)[0]
    cmds.connectAttr(f"{streets}.roadStage", f"{shape}.inStageData")
    cmds.connectAttr(f"{shape}.message", f"{city}.streets")


def linked(city):
    """The city's roads shape. Refuses a deleted one, and a scene from before the roads."""
    shape = draw._linked(city, "streets")
    if cmds.nodeType(shape) != STAGE:
        raise CityError(
            "this city was made before roads: delete it and what it drew, then select its curve "
            "and press Create city"
        )
    return shape


def swaps(city):
    """{shape: the artist's USD file} of the swapped road shapes. Reads every one: live update's
    cue."""
    files = {shape: cmds.getAttr(f"{city}.road_{shape}") for shape in KIT_SHAPES}
    return {shape: file for shape, file in files.items() if file}


def swap(city, shape, asset):
    """Shows a USD file in place of every piece of a road shape, as one undo step."""
    assets.read(asset, reload=True)  # refuses one the city can't use
    # The same file again may have changed: the next redraw measures it again.
    prim = _stage(linked(city)).GetPrimAtPath(f"{ROOT}/{shape}")
    prim.ClearCustomDataByKey("city:swap")
    cmds.setAttr(f"{city}.road_{shape}", asset, type="string")


def reset(city, shape):
    """Shows the generated road shape again, as one undo step."""
    cmds.setAttr(f"{city}.road_{shape}", "", type="string")


def refresh(city):
    """Reads every swapped shape's file again, not marking the scene as changed. Returns a warning
    for each it can't use. The next redraw shows them as they are now."""
    changed = cmds.file(query=True, modified=True)
    errors = [
        _write_swap(_stage(linked(city)), shape, asset) for shape, asset in swaps(city).items()
    ]
    cmds.file(modified=changed)  # writing on the stage marks it
    return [error for error in errors if error]


def _plug(node, attribute):
    return om.MFnDagNode(draw._path(node)).findPlug(attribute, False)


def _stage(shape):
    """The shape's stage, or a new one when it has none, as in a scene just opened."""
    from mayaUsd import ufe
    from pxr import Usd, UsdGeom, UsdUtils

    stage = ufe.getStage(shape)
    if stage and stage.GetRootLayer().GetDisplayName() == NAME:
        return stage
    stage = Usd.Stage.CreateInMemory(NAME)
    UsdGeom.SetStageUpAxis(stage, UsdGeom.Tokens.y)
    UsdGeom.SetStageMetersPerUnit(stage, 0.01)  # mayaUSD shows a stage unit as a centimeter
    root = UsdGeom.Xform.Define(stage, ROOT)
    root.AddRotateYOp(UsdGeom.XformOp.PrecisionDouble)
    root.AddScaleOp()
    root.GetPrim().SetMetadata("mayaSelectability", "off")
    _add_instancers(stage)
    # Python can't make the attribute's value, so a shape that lives only here does.
    cache = UsdUtils.StageCache.Get()
    streets = cmds.listRelatives(shape, parent=True, fullPath=True)[0]
    with draw._undo_off():
        maker = cmds.createNode("transform", skipSelect=True)
        made = cmds.createNode(STAGE, parent=maker, skipSelect=True)
        cmds.setAttr(f"{made}.stageCacheId", cache.Insert(stage).ToLongInt())
        _plug(streets, "roadStage").setMObject(_plug(made, "outStageData").asMObject())
        cmds.delete(maker)
    cache.Erase(stage)
    settle(shape)
    return stage


def settle(shape):
    """Computes a stage shape now. Left to a viewport, it marks the scene as changed."""
    cmds.dgeval(f"{shape}.outStageData")


def _add_turn(stage, path, quarter):
    from pxr import UsdGeom

    turn = UsdGeom.Xform.Define(stage, path)
    turn.AddRotateYOp(UsdGeom.XformOp.PrecisionDouble).Set(-90.0 * quarter)


def _add_instancers(stage):
    """Each shape's instancer, picking from its mesh at four quarter turns. No mesh yet."""
    from pxr import Sdf, UsdGeom

    for shape in KIT_SHAPES:
        instancer = UsdGeom.PointInstancer.Define(stage, f"{ROOT}/{shape}")
        turned = [f"{ROOT}/{shape}/turn_{quarter}" for quarter in range(4)]
        for quarter, path in enumerate(turned):
            _add_turn(stage, path, quarter)
            mesh = UsdGeom.Mesh.Define(stage, f"{path}/Mesh").GetPrim()
            if quarter:
                mesh.GetReferences().SetReferences([Sdf.Reference(primPath=f"{turned[0]}/Mesh")])
        instancer.CreatePrototypesRel()
        instancer.CreateProtoIndicesAttr()
        instancer.CreatePositionsAttr()


def _build(stage, params, roads):
    """Writes every shape's mesh, unless they were built from the same settings."""
    from pxr import Sdf, Usd

    from cityusd import streets

    root = stage.GetPrimAtPath(ROOT)
    key = repr((params.block_size, params.street_width, fit_roads(roads, params)))
    if root.GetCustomDataByKey("city:kit") == key:
        return
    scratch = Usd.Stage.CreateInMemory()  # Maya would react to each write to a stage it shows
    meshes = kit(params, roads)
    for shape, mesh in meshes.items():
        streets.write_mesh(scratch, f"/{shape}", mesh)
    with Sdf.ChangeBlock():
        for shape in meshes:
            path = f"{ROOT}/{shape}/turn_0/Mesh"
            Sdf.CopySpec(scratch.GetRootLayer(), f"/{shape}", stage.GetRootLayer(), path)
        root.SetCustomDataByKey("city:kit", key)


def _swap_key(asset):
    return repr((asset, assets.meters_per_unit())) if asset else ""


def _write_swap(stage, shape, asset):
    """Writes the prims that show `asset` in place of a road shape, or removes them with none.
    Reads the asset's file, so redraws run it only when the swap changes. Returns why the file
    can't be used, or ""."""
    from pxr import Sdf, Usd, Vt

    from cityusd.placements import road_asset

    prim, layer = stage.GetPrimAtPath(f"{ROOT}/{shape}"), stage.GetRootLayer()
    size, error = None, ""
    if asset:
        try:
            size = assets.read(asset, reload=True)
        except CityError as refusal:
            error = str(refusal)
    scratch = Usd.Stage.CreateInMemory()
    names = [f"swap_{quarter}" for quarter in range(4)]
    if size:
        for quarter, name in enumerate(names):
            _add_turn(scratch, f"/{name}", quarter)
            road_asset(scratch, f"/{name}/Asset", asset, assets.meters_per_unit())
    file = Sdf.Reference(Path(asset).absolute().as_posix())
    with Sdf.ChangeBlock():
        for name in names:
            path = f"{ROOT}/{shape}/{name}"
            if size:
                Sdf.CopySpec(scratch.GetRootLayer(), f"/{name}", layer, path)
                layer.GetPrimAtPath(f"{path}/Asset").referenceList.Prepend(file)
            elif layer.GetPrimAtPath(path):
                del layer.GetPrimAtPath(f"{ROOT}/{shape}").nameChildren[name]
    prim.SetCustomDataByKey("city:swapError", error)
    prim.SetCustomDataByKey("city:swapExtent", Vt.DoubleArray(size.extent if size else ()))
    prim.SetCustomDataByKey("city:swap", _swap_key(asset))
    return error


def _update_swaps(stage, swaps):
    """Shows each swapped shape's file. Returns the shapes shown that way, and warnings."""
    shown, warnings = set(), []
    for shape in KIT_SHAPES:
        prim, asset = stage.GetPrimAtPath(f"{ROOT}/{shape}"), swaps.get(shape, "")
        if (prim.GetCustomDataByKey("city:swap") or "") != _swap_key(asset):
            _write_swap(stage, shape, asset)
        if not asset:
            continue
        error = prim.GetCustomDataByKey("city:swapError")
        if error:
            warnings.append(f"the generated {shape} is shown: {error}")
            continue
        shown.add(shape)
        x0, x1, z0, z1, _ = prim.GetCustomDataByKey("city:swapExtent")
        # From the layer: a shape out of use has no prims on the stage.
        mesh = stage.GetRootLayer().GetAttributeAtPath(f"{prim.GetPath()}/turn_0/Mesh.extent")
        low, high = mesh.default
        wanted = (high[0] - low[0], high[2] - low[2])
        warnings += road_fit_warnings(shape, Path(asset).name, (x1 - x0, z1 - z0), wanted)
    return shown, warnings


def show(shape, layout, params, roads, swaps):
    """Puts every road piece of the layout on the shape's stage, with the artist's files in place
    of the swapped shapes. Returns warnings."""
    from pxr import Gf, Sdf, UsdGeom, Vt

    stage = _stage(shape)
    _build(stage, params, roads)
    swapped, warnings = _update_swaps(stage, swaps)
    places = {prim.GetName(): [] for prim in stage.GetPrimAtPath(ROOT).GetAllChildren()}
    for piece in pieces(layout, params):
        places[piece.shape].append(piece)
    for name, found in places.items():  # an instancer with no copies logs a warning when drawn
        prim = stage.GetPrimAtPath(f"{ROOT}/{name}")
        if prim.IsActive() != bool(found):
            prim.SetActive(bool(found))
    # The generator's angle turns +X toward +Z; USD's rotateY turns it the other way.
    to_grid = Gf.Matrix4d().SetRotate(Gf.Rotation(Gf.Vec3d(0, 1, 0), layout.angle))
    scale = om.MDistance.uiToInternal(1.0)
    with Sdf.ChangeBlock():  # Maya hears of all of it at once
        root = stage.GetPrimAtPath(ROOT)
        root.GetAttribute("xformOp:rotateY").Set(-layout.angle)
        root.GetAttribute("xformOp:scale").Set(Gf.Vec3f(scale))
        for name, found in places.items():
            if found:
                instancer = UsdGeom.PointInstancer(stage.GetPrimAtPath(f"{ROOT}/{name}"))
                quarters = [round((piece.turn - layout.angle) / 90) for piece in found]
                centers = [to_grid.Transform(Gf.Vec3d(p.center[0], 0, p.center[1])) for p in found]
                used = sorted(set(quarters))  # Maya logs a warning for each turn nothing uses
                kind = "swap" if name in swapped else "turn"
                turned = [Sdf.Path(f"{ROOT}/{name}/{kind}_{quarter}") for quarter in used]
                if instancer.GetPrototypesRel().GetTargets() != turned:
                    instancer.GetPrototypesRel().SetTargets(turned)
                indices = [used.index(quarter) for quarter in quarters]
                instancer.GetProtoIndicesAttr().Set(Vt.IntArray(indices))
                instancer.GetPositionsAttr().Set(Vt.Vec3fArray([Gf.Vec3f(c) for c in centers]))
    return warnings
