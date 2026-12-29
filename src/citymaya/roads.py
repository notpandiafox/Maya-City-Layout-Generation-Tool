"""Shows the roads: one mayaUSD shape, cityRoads, on a stage that lives only in memory.

The stage has a PointInstancer per shape, which repeats its mesh wherever the layout needs it.
Writing to a stage adds no undo step.

The stage is turned to the grid, and an instancer picks from its mesh at four quarter turns. Its own
rotations won't do: `orientations` are half floats, off by 14 mm at a street's end, and Maya draws
pieces with `orientationsf` black.

A stage set on the shape itself would be the shape's to save: mayaUSD asks where to, or writes a
USD file next to the scene. So the stage is the value of an attribute of cityStreets, which Maya
never saves, and the shape gets it through a connection.

pxr and mayaUsd are imported inside the functions: importing mayaUsd before its plug-in is loaded
crashes Maya.
"""

import maya.api.OpenMaya as om
from maya import cmds

from citylayout.road_kit import kit
from citylayout.roads import SHAPES, fit_roads, pieces
from citymaya import draw
from citymaya.rules import CityError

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


def _add_instancers(stage):
    """Each shape's instancer, picking from its mesh at four quarter turns. No mesh yet."""
    from pxr import Sdf, UsdGeom

    for shape in ("block", "street", *SHAPES):
        instancer = UsdGeom.PointInstancer.Define(stage, f"{ROOT}/{shape}")
        turned = [f"{ROOT}/{shape}/turn_{quarter}" for quarter in range(4)]
        for quarter, path in enumerate(turned):
            turn = UsdGeom.Xform.Define(stage, path)
            turn.AddRotateYOp(UsdGeom.XformOp.PrecisionDouble).Set(-90.0 * quarter)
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


def show(shape, layout, params, roads):
    """Puts every road piece of the layout on the shape's stage."""
    from pxr import Gf, Sdf, UsdGeom, Vt

    stage = _stage(shape)
    _build(stage, params, roads)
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
                turned = [Sdf.Path(f"{ROOT}/{name}/turn_{quarter}") for quarter in used]
                if instancer.GetPrototypesRel().GetTargets() != turned:
                    instancer.GetPrototypesRel().SetTargets(turned)
                indices = [used.index(quarter) for quarter in quarters]
                instancer.GetProtoIndicesAttr().Set(Vt.IntArray(indices))
                instancer.GetPositionsAttr().Set(Vt.Vec3fArray([Gf.Vec3f(c) for c in centers]))
