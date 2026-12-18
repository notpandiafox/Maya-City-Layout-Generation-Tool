"""Registers the cityLayout node. Maya finds this file through citylayout.mod."""

import maya.api.OpenMaya as om

from citymaya.node import NAME, TYPE_ID, CityLayout


def maya_useNewAPI():
    """Tells Maya this plug-in uses the Python API 2.0."""


def initializePlugin(plugin):
    om.MFnPlugin(plugin, "city-tool", "0.1").registerNode(
        NAME, TYPE_ID, CityLayout.creator, CityLayout.initialize
    )


def uninitializePlugin(plugin):
    om.MFnPlugin(plugin).deregisterNode(TYPE_ID)
