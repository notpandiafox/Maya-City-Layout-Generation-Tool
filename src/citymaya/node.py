"""The cityLayout node: one attribute per setting, saved with the scene. It computes nothing.

Its inputs are connected, not copied: the curve's world-space shape into `outline`, each center's
world position into `centers`. `boxes` and `streets` link to what the city drew.
"""

from dataclasses import fields

import maya.api.OpenMaya as om

from citylayout import Params

NAME = "cityLayout"
TYPE_ID = om.MTypeId(0x0007F001)  # 0x0 to 0x7FFFF: Autodesk's ids for local, unregistered nodes
EXTRA = {"fit_tolerance": 0.25, "grid_angle": 0.0}  # the tool's settings beyond Params


def settings():
    """Every setting's name and default: the generator's Params fields, then the tool's own."""
    return {f.name: getattr(Params(), f.name) for f in fields(Params)} | EXTRA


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
        for name in ("boxes", "streets"):
            om.MPxNode.addAttribute(message.create(name, name))
