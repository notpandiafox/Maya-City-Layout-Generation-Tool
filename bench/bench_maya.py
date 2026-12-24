"""Speed check: one live update of a 500-lot city (generate plus redraw) in under 100 ms.

"C:/Program Files/Autodesk/Maya2027/bin/mayapy.exe" bench/bench_maya.py

With a paint ground, a map image and 20 boxes swapped for bench/box.usda, alternately moves a
center and paints a stroke, then times the update live update runs for it, map and placements
included. Exits with 1 if the median of 30 updates is
100 ms or more. Headless, so viewport drawing isn't counted.
"""

import ctypes
import os
import statistics
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
os.environ["MAYA_MODULE_PATH"] = os.pathsep.join(
    filter(None, [str(ROOT), os.environ.get("MAYA_MODULE_PATH")])
)
sys.path.insert(0, str(ROOT / "bench"))

import maya.standalone  # noqa: E402

maya.standalone.initialize()

import maya.api.OpenMaya as om  # noqa: E402
from bench_generate import CENTERS, OUTLINE  # noqa: E402
from maya import cmds  # noqa: E402

LIMIT_MS = 100.0
RUNS = 30


def main():
    cmds.loadPlugin("cityLayoutPlugin")
    from citylayout import generate
    from citymaya import draw, live, placements, scene

    cmds.currentUnit(linear="m")
    points = [(x, 0.0, z) for x, z in OUTLINE]
    curve = cmds.curve(degree=1, point=points)
    cmds.closeCurve(curve, preserveShape=0, replaceOriginal=True, constructionHistory=False)
    city, _ = scene.create_city(curve)
    locators = [cmds.listConnections(f"{city}.centers", destination=False)[0]]
    locators += [scene.add_center(city) for _ in CENTERS[1:]]
    for locator, (x, z) in zip(locators, CENTERS, strict=True):
        cmds.move(x, 0, z, locator, absolute=True)
    ground = scene.paint_ground(city)
    with tempfile.TemporaryDirectory() as folder:  # a 256 x 256 gradient, darker downward
        image = om.MImage()
        image.create(256, 256)
        pixels = (ctypes.c_ubyte * (256 * 256 * 4)).from_address(image.pixels())
        pixels[:] = [v for row in range(256) for _ in range(256) for v in (row,) * 3 + (255,)]
        image.writeToFile(os.path.join(folder, "map.png"), "png")
        scene.load_map_image(city, os.path.join(folder, "map.png"))
    vertices = cmds.polyEvaluate(ground, vertex=True)
    live.tick()
    tallest = sorted(scene.layout(city).boxes, key=lambda box: -box.height)[:20]
    boxes = draw.boxes(city)
    placements.swap(city, [boxes[box.lot_id] for box in tallest], str(ROOT / "bench" / "box.usda"))
    live.tick()
    times = []
    for run in range(RUNS):
        if run % 2:  # a stroke: a band of 200 vertices, lighter or darker each time
            first = (run * 997) % (vertices - 200)
            grey = 0.2 if run % 4 == 1 else 0.8
            cmds.polyColorPerVertex(f"{ground}.vtx[{first}:{first + 199}]", rgb=(grey,) * 3)
        else:
            x = CENTERS[0][0] + (run % 5 + 1) * 4.0
            cmds.move(x, 0, CENTERS[0][1], locators[0], absolute=True)
        start = time.perf_counter()
        live.tick()
        times.append((time.perf_counter() - start) * 1000)
    angle = cmds.getAttr(f"{city}.grid_angle")
    lots = len(generate(scene.outline(city), scene.centers(city), angle=angle).lots)
    shown = sum(cmds.getAttr(f"{node}.visibility") for node in draw.boxes(city).values())
    median = statistics.median(times)
    placed = len(placements.find(city))
    node = "C++" if cmds.attributeQuery("ok", node=city, exists=True) else "Python"
    print(f"{lots} lots, {shown} boxes shown, {vertices} paint vertices, {placed} placements")
    print(f"the {node} node")
    print(f"median {median:.1f} ms, fastest {min(times):.1f} ms, slowest {max(times):.1f} ms")
    if lots < 500:
        print(f"FAIL: only {lots} lots, the check needs at least 500")
        return 1
    if median >= LIMIT_MS:
        print(f"FAIL: median {median:.1f} ms is not under {LIMIT_MS:.0f} ms")
        return 1
    print("PASS")
    return 0


if __name__ == "__main__":
    sys.exit(main())
