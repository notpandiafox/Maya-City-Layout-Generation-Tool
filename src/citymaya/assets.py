"""Reads the artist's USD files for the city."""

import maya.api.OpenMaya as om
from maya import cmds

from citymaya.rules import CityError


def meters_per_unit():
    """The scene's unit, in meters."""
    return om.MDistance(1.0, om.MDistance.uiUnit()).asMeters()


def read(asset, reload=False):
    """The asset's units and size (cityusd.assets), refusing a file the city can't use."""
    cmds.loadPlugin("mayaUsdPlugin", quiet=True)  # its pxr, which cityusd imports
    from cityusd.assets import read_asset

    try:
        return read_asset(asset, meters_per_unit(), reload)
    except (OSError, ValueError) as error:
        raise CityError(str(error)) from None
