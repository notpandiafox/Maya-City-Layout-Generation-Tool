"""Regenerate an exported city from its saved Maya scene, with no window (USD spec rules 15-18).

    "C:/Program Files/Autodesk/Maya2027/bin/mayapy.exe" tools/regenerate.py <scene> <folder>

Writes layout.usda and streets.usda, plus city.usda if it's missing; reads placements.usda and
never writes it. If an unlocked placement would lose its lot, writes nothing and exits with 1.
"""

import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def regenerate(scene_path, folder):
    """Writes the city the saved scene generates into `folder`."""
    import maya.api.OpenMaya as om
    from maya import cmds

    from citylayout import generate
    from citymaya import scene
    from citymaya.rules import CityError
    from cityusd import read_placements, write_layout

    cmds.loadPlugin("cityLayoutPlugin", quiet=True)
    cmds.file(str(scene_path), open=True, force=True)
    cities = cmds.ls(type="cityLayout")
    if not cities:
        raise CityError(f"no city in {scene_path}")
    city = cities[0]
    angle = cmds.getAttr(f"{city}.grid_angle")
    layout = generate(scene.outline(city), scene.centers(city), scene.params(city), angle=angle)
    meters_per_unit = om.MDistance(1.0, om.MDistance.uiUnit()).asMeters()
    placements = read_placements(folder)
    write_layout(folder, layout, scene.params(city), placements, meters_per_unit)


def main(argv):
    """Returns the exit code: 0, or 1 with the reason on stderr."""
    from citylayout import LayoutError
    from citymaya.rules import CityError
    from cityusd import LostLot

    scene_path, folder = argv
    try:
        regenerate(scene_path, Path(folder))
    except (CityError, LayoutError, LostLot) as error:
        print(f"regenerate: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":  # pragma: no cover  (mayapy runs it; the tests call main())
    os.environ["MAYA_MODULE_PATH"] = os.pathsep.join(
        filter(None, [str(ROOT), os.environ.get("MAYA_MODULE_PATH")])
    )
    import maya.standalone

    maya.standalone.initialize()
    code = main(sys.argv[1:])
    maya.standalone.uninitialize()
    sys.exit(code)
