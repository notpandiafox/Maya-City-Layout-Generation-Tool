"""Registers the cityLayout node and starts live update. Found through citylayout.mod."""

import maya.api.OpenMaya as om

from citymaya import live
from citymaya.node import NAME, TYPE_ID, CityLayout


def maya_useNewAPI():
    """Tells Maya this plug-in uses the Python API 2.0."""


def initializePlugin(plugin):
    om.MFnPlugin(plugin, "city-tool", "0.1").registerNode(
        NAME, TYPE_ID, CityLayout.creator, CityLayout.initialize
    )
    live.start()


def uninitializePlugin(plugin):
    live.stop()
    om.MFnPlugin(plugin).deregisterNode(TYPE_ID)
