"""streets.usda: the road kit, and a piece of it for each block, street and intersection."""

import dataclasses

from pxr import Gf, Sdf, Usd, UsdGeom, Vt

from citylayout.road_kit import COLORS, kit
from citylayout.roads import pieces
from cityusd.stage import city_layer

KIT = "/City/Streets/Kit"
_GROUPS = {"block": "Blocks", "street": "Roads"}  # every other shape is an intersection


def _normals(mesh):
    """A normal per face corner, smooth over the road and around the curb, sharp between the curb
    and the rest. Without them, Maya shades every edge as if it were round. In plain floats: a drag
    of a road setting runs this on every update, and Gf's vectors take twice as long."""
    corners, start, sums = [], 0, {}
    for part, count in zip(mesh.parts, mesh.counts, strict=True):
        keys = [(k, part == "curb") for k in mesh.connects[start : start + count]]
        start += count
        (x0, y0, z0), *others = [mesh.points[k] for k, _ in keys]
        edges = [(x - x0, y - y0, z - z0) for x, y, z in others]
        nx = ny = nz = 0.0
        for (ax, ay, az), (bx, by, bz) in zip(edges, edges[1:], strict=False):
            nx += ay * bz - az * by
            ny += az * bx - ax * bz
            nz += ax * by - ay * bx
        for key in keys:
            total = sums.setdefault(key, [0.0, 0.0, 0.0])
            total[0] += nx
            total[1] += ny
            total[2] += nz
        corners += keys
    unit = {key: Gf.Vec3f(Gf.Vec3d(*total).GetNormalized()) for key, total in sums.items()}
    return Vt.Vec3fArray([unit[key] for key in corners])


def write_mesh(stage, path, mesh):
    """A KitMesh as a USD Mesh: a color per face, and a subset per part to bind materials to."""
    prim = UsdGeom.Mesh.Define(stage, path)
    points = Vt.Vec3fArray(mesh.points)
    prim.CreatePointsAttr(points)
    prim.CreateFaceVertexCountsAttr(Vt.IntArray(mesh.counts))
    prim.CreateFaceVertexIndicesAttr(Vt.IntArray(mesh.connects))
    prim.CreateOrientationAttr(UsdGeom.Tokens.rightHanded)
    prim.CreateSubdivisionSchemeAttr(UsdGeom.Tokens.none)  # curbs keep their edges
    prim.CreateExtentAttr(UsdGeom.PointBased.ComputeExtent(points))
    prim.CreateNormalsAttr(_normals(mesh))
    prim.SetNormalsInterpolation(UsdGeom.Tokens.faceVarying)
    prim.CreateDisplayColorPrimvar(UsdGeom.Tokens.uniform).Set(
        Vt.Vec3fArray([COLORS[part] for part in mesh.parts])
    )
    for name in COLORS:
        faces = [k for k, part in enumerate(mesh.parts) if part == name]
        if faces:
            UsdGeom.Subset.CreateGeomSubset(
                prim,
                name,
                UsdGeom.Tokens.face,
                Vt.IntArray(faces),
                "materialBind",
                UsdGeom.Tokens.partition,
            )


def streets_layer(layout, params, roads, meters_per_unit=1.0):
    """Each shape in use once, as a class under Kit, and the pieces as instances of them."""
    layer = city_layer("streets.usda", meters_per_unit)
    stage = Usd.Stage.Open(layer)
    streets = stage.GetPrimAtPath("/City/Streets")
    streets.SetCustomDataByKey("city:roads", dataclasses.asdict(roads))
    UsdGeom.Scope.Define(stage, KIT)
    for group in ("Blocks", "Roads", "Intersections"):
        UsdGeom.Xform.Define(stage, f"/City/Streets/{group}")

    found = pieces(layout, params)
    used = {piece.shape for piece in found}
    for shape, mesh in kit(params, roads).items():
        if shape in used:
            prim = UsdGeom.Xform.Define(stage, f"{KIT}/{shape}").GetPrim()
            write_mesh(stage, f"{KIT}/{shape}/Mesh", mesh)
            prim.SetSpecifier(Sdf.SpecifierClass)  # drawn only through its pieces
    for piece in found:
        group = _GROUPS.get(piece.shape, "Intersections")
        xform = UsdGeom.Xform.Define(stage, f"/City/Streets/{group}/{piece.name}")
        xform.AddTranslateOp().Set(Gf.Vec3d(piece.center[0], 0, piece.center[1]))
        # The generator's angle turns +X toward +Z; USD's rotateY turns it the other way.
        xform.AddRotateYOp(UsdGeom.XformOp.PrecisionDouble).Set(-piece.turn)
        xform.GetPrim().GetReferences().AddInternalReference(f"{KIT}/{piece.shape}")
        xform.GetPrim().SetInstanceable(True)
    return layer
