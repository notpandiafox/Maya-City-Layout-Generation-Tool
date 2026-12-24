"""Gives Maya the cityLayout node and starts live update. Found through citylayout.mod.

The node is the C++ one, build/plug-ins/cityLayout.mll, when it's built, and the Python one
otherwise or with CITYLAYOUT_NODE=python. A saved scene names the plug-in that registered its
node, so with the C++ node this plug-in marks itself required too: the scene then opens with
whichever of the two is there.
"""

import os
from pathlib import Path

import maya.api.OpenMaya as om
from maya import cmds

from citymaya import live
from citymaya.node import NAME, TYPE_ID, CityLayout

_loaded = []  # "cpp" or "python": which node this plug-in gave Maya, undone when it unloads


def maya_useNewAPI():
    """Tells Maya this plug-in uses the Python API 2.0."""


def initializePlugin(plugin):
    fn = om.MFnPlugin(plugin, "city-tool", "0.1")
    mll = Path(fn.loadPath()).parent / "build" / "plug-ins" / "cityLayout.mll"  # no __file__ here
    if mll.exists() and os.environ.get("CITYLAYOUT_NODE") != "python":
        cmds.loadPlugin(str(mll), quiet=True)
        cmds.pluginInfo(fn.name(), edit=True, writeRequires=True)
        _loaded.append("cpp")
    else:
        fn.registerNode(NAME, TYPE_ID, CityLayout.creator, CityLayout.initialize)
        _loaded.append("python")
    live.start()


def uninitializePlugin(plugin):
    live.stop()
    if _loaded.pop() == "cpp":
        cmds.unloadPlugin("cityLayout")
    else:
        om.MFnPlugin(plugin).deregisterNode(TYPE_ID)
