"""Starts Maya once for these tests, with this repo's module file on Maya's module path.

Run them with: "C:/Program Files/Autodesk/Maya2027/bin/mayapy.exe" tools/maya_tests.py
"""

import os
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
os.environ["MAYA_MODULE_PATH"] = os.pathsep.join(
    filter(None, [str(ROOT), os.environ.get("MAYA_MODULE_PATH")])
)

import maya.standalone  # noqa: E402  (Maya must see the module path before it starts)

maya.standalone.initialize()

from maya import cmds  # noqa: E402


@pytest.fixture(autouse=True)
def new_scene():
    cmds.file(new=True, force=True)
    cmds.loadPlugin("cityLayoutPlugin", quiet=True)


def pytest_unconfigure(config):
    maya.standalone.uninitialize()
