"""The cityLayout node: one attribute per setting, saved with the scene. It computes nothing.

Its inputs are connected, not copied: the curve's world-space shape into `outline`, each center's
world position into `centers`, the paint ground's mesh into `ground`. `boxes`, `streets` and
`cube` link to what the city drew (`cube` to the shape every box shares), `placement_group` to the
group of placements. Each placement's `locked` feeds one of `placements`, and its world matrix the
same element of `placement_matrices`, so linking, unlinking, locking, unlocking or moving one, or
a parent of it, dirties the city.
The map is stored as `map_origin_x`, `map_origin_z`, `map_cell`, `map_columns`, `map_rows` and
`map_values` (row by row along z), so a compute node can read it as is. A loaded map image keeps
its file path in `map_image` and its values in `map_image_values`. `road_block`, `road_street` and
so on, one per road shape, hold the USD file the artist swapped it for.
"""

from dataclasses import fields

import maya.api.OpenMaya as om

from citylayout import Params
from citylayout.roads import KIT_SHAPES, RoadParams

NAME = "cityLayout"
TYPE_ID = om.MTypeId(0x0007F001)  # 0x0 to 0x7FFFF: Autodesk's ids for local, unregistered nodes
EXTRA = {"fit_tolerance": 0.25, "grid_angle": 0.0}  # the tool's settings beyond Params


def settings():
    """Every setting's name and default: the generator's Params fields, the tool's own, then the
    road settings."""
    return (
        {f.name: getattr(Params(), f.name) for f in fields(Params)}
        | EXTRA
        | {f.name: getattr(RoadParams(), f.name) for f in fields(RoadParams)}
    )


class CityLayout(om.MPxNode):
    @staticmethod
    def creator():
        return CityLayout()

    @staticmethod
    def initialize():
        numeric = om.MFnNumericAttribute()
        for name, default in settings().items():
            kind = om.MFnNumericData.kInt if isinstance(default, int) else om.MFnNumericData.kDouble
            attribute = numeric.create(name, name, kind, default)
            numeric.storable = True
            numeric.keyable = True
            om.MPxNode.addAttribute(attribute)
        typed = om.MFnTypedAttribute()
        om.MPxNode.addAttribute(typed.create("outline", "outline", om.MFnData.kNurbsCurve))
        om.MPxNode.addAttribute(typed.create("ground", "ground", om.MFnData.kMesh))
        for name in ("map_values", "map_image_values"):
            om.MPxNode.addAttribute(typed.create(name, name, om.MFnData.kDoubleArray))
        for name in ("map_image", *(f"road_{shape}" for shape in KIT_SHAPES)):
            om.MPxNode.addAttribute(typed.create(name, name, om.MFnData.kString))
        for name in ("map_origin_x", "map_origin_z", "map_cell"):
            om.MPxNode.addAttribute(numeric.create(name, name, om.MFnNumericData.kDouble, 0.0))
        for name in ("map_columns", "map_rows"):
            om.MPxNode.addAttribute(numeric.create(name, name, om.MFnNumericData.kInt, 0))
        unit, compound = om.MFnUnitAttribute(), om.MFnCompoundAttribute()
        axes = [
            unit.create(f"center{a}", f"center{a}", om.MFnUnitAttribute.kDistance) for a in "XYZ"
        ]
        centers = compound.create("centers", "centers")
        for axis in axes:
            compound.addChild(axis)
        compound.array = True
        om.MPxNode.addAttribute(centers)
        message = om.MFnMessageAttribute()
        for name in ("boxes", "streets", "cube", "placement_group"):
            om.MPxNode.addAttribute(message.create(name, name))
        placements = numeric.create("placements", "placements", om.MFnNumericData.kBoolean, False)
        numeric.array = True
        om.MPxNode.addAttribute(placements)
        matrix = om.MFnMatrixAttribute()
        om.MPxNode.addAttribute(matrix.create("placement_matrices", "placement_matrices"))
        matrix.array = True
