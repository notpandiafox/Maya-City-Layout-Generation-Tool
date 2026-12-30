"""Speed check: one live update of a 500-lot city (generate plus redraw) in under 100 ms.

"C:/Program Files/Autodesk/Maya2027/bin/mayapy.exe" bench/bench_maya.py

With a paint ground, a map image and 20 boxes swapped for bench/box.usda, times the update live
update runs, roads, map and placements included, after each of four kinds of change: a center moved
or a stroke painted, a road setting, the first again with every road shape swapped, and a drag that
adds a row of lots (without the swapped boxes, whose lots it would lose). Exits with 1 if any
kind's median of 30 updates is 100 ms or more. Headless, so viewport drawing isn't counted:
bench_window.py times that.
"""

import ctypes
import math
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
import maya_city  # noqa: E402
from bench_generate import CENTERS  # noqa: E402
from maya import cmds  # noqa: E402

LIMIT_MS = 100.0
RUNS = 30
DRAG_ROWS = 10  # in one drag. Growing the outline by half adds about 8
BOX = str(ROOT / "bench" / "box.usda")


def painted_city():
    """The city in a new scene, with a paint ground and a map image, drawn. Returns (city node, its
    curve, its center locators, its paint ground)."""
    from citymaya import live, scene

    city, curve, locators = maya_city.make()
    ground = scene.paint_ground(city)
    with tempfile.TemporaryDirectory() as folder:  # a 256 x 256 gradient, darker downward
        image = om.MImage()
        image.create(256, 256)
        pixels = (ctypes.c_ubyte * (256 * 256 * 4)).from_address(image.pixels())
        pixels[:] = [v for row in range(256) for _ in range(256) for v in (row,) * 3 + (255,)]
        image.writeToFile(os.path.join(folder, "map.png"), "png")
        scene.load_map_image(city, os.path.join(folder, "map.png"))
    live.tick()
    return city, curve, locators, ground


def main():
    cmds.loadPlugin("cityLayoutPlugin")
    from citylayout.roads import KIT_SHAPES, pieces
    from citymaya import draw, live, placements, roads, scene

    city, curve, locators, ground = painted_city()
    vertices = cmds.polyEvaluate(ground, vertex=True)
    tallest = sorted(scene.layout(city).boxes, key=lambda box: -box.height)[:20]
    boxes = draw.boxes(city)
    placements.swap(city, [boxes[box.lot_id] for box in tallest], BOX)
    live.tick()

    def center_or_stroke(run):
        if run % 2:  # a stroke: a band of 200 vertices, lighter or darker each time
            first = (run * 997) % (vertices - 200)
            grey = 0.2 if run % 4 == 1 else 0.8
            cmds.polyColorPerVertex(f"{ground}.vtx[{first}:{first + 199}]", rgb=(grey,) * 3)
        else:
            x = CENTERS[0][0] + (run % 5 + 1) * 4.0
            cmds.move(x, 0, CENTERS[0][1], locators[0], absolute=True)

    def road_setting(run):
        cmds.setAttr(f"{city}.curb_height", 0.1 + 0.01 * (run % 10))

    def new_row(run):
        """Slides the outline and its centers one block along the grid: the city keeps its size,
        and every update adds a row of lots it never had."""
        params, angle = scene.params(city), math.radians(scene.layout(city).angle)
        pitch = params.block_size + params.street_width
        step = (pitch * math.cos(angle), 0, pitch * math.sin(angle))
        cmds.move(*step, curve, *locators, relative=True)

    def timed(change, runs=RUNS):
        """The time of each live update after change(run), in ms."""
        times = []
        for run in range(runs):
            change(run)
            start = time.perf_counter()
            live.tick()
            times.append((time.perf_counter() - start) * 1000)
        return times

    layout = scene.layout(city)
    lots, placed = len(layout.lots), len(placements.find(city))
    shown = sum(cmds.getAttr(f"{node}.visibility") for node in draw.boxes(city).values())
    road_pieces = len(pieces(layout, scene.params(city)))
    node = "C++" if cmds.attributeQuery("ok", node=city, exists=True) else "Python"
    print(f"{lots} lots, {shown} boxes shown, {road_pieces} road pieces, {placed} placements")
    print(f"{vertices} paint vertices, the {node} node")

    results = {
        "a center or a stroke": timed(center_or_stroke),
        "a road setting": timed(road_setting),
    }
    for shape in KIT_SHAPES:
        roads.swap(city, shape, BOX)
    live.tick()
    assert set(roads.swaps(city)) == set(KIT_SHAPES)
    results["every road shape swapped"] = timed(center_or_stroke)
    drag, added = [], 0
    for _ in range(RUNS // DRAG_ROWS):
        city, curve, locators, _ = painted_city()
        before = len(draw.boxes(city))
        drag += timed(new_row, DRAG_ROWS)
        added += len(draw.boxes(city)) - before
    results["a drag that adds a row"] = drag
    added /= len(drag)
    print(f"the drag added {added:.0f} new boxes an update, {len(scene.layout(city).lots)} lots")

    failed = lots < 500 or added < 5
    if failed:
        print("FAIL: the check needs at least 500 lots, and new boxes in every drag update")
    for name, times in results.items():
        median = statistics.median(times)
        failed |= median >= LIMIT_MS
        print(
            f"{'FAIL' if median >= LIMIT_MS else 'ok':4} {name}: median {median:.1f} ms, "
            f"fastest {min(times):.1f} ms, slowest {max(times):.1f} ms"
        )
    print(f"FAIL: over {LIMIT_MS:.0f} ms" if failed else "PASS")
    return int(failed)


if __name__ == "__main__":
    sys.exit(main())
