"""streets.usda: the street ground, the same faces the Maya tool draws (USD spec rule 7)."""

from pxr import Gf, Usd, UsdGeom, Vt

from citylayout.geometry import ground_faces
from cityusd.stage import city_layer


def streets_layer(layout, meters_per_unit=1.0):
    """One face per block, facing up; the gaps between them read as streets."""
    layer = city_layer("streets.usda", meters_per_unit)
    stage = Usd.Stage.Open(layer)
    points, counts, connects = ground_faces(layout.blocks)
    mesh = UsdGeom.Mesh.Define(stage, "/City/Streets/Ground")
    points = Vt.Vec3fArray([Gf.Vec3f(*point) for point in points])
    mesh.CreatePointsAttr(points)
    mesh.CreateFaceVertexCountsAttr(Vt.IntArray(counts))
    mesh.CreateFaceVertexIndicesAttr(Vt.IntArray(connects))
    mesh.CreateOrientationAttr(UsdGeom.Tokens.rightHanded)
    mesh.CreateSubdivisionSchemeAttr(UsdGeom.Tokens.none)  # flat ground, never smoothed
    if len(points):  # no blocks, no extent: not an inverted FLT_MAX box
        mesh.CreateExtentAttr(UsdGeom.PointBased.ComputeExtent(points))
    return layer
