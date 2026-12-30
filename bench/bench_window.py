"""Speed check: live update stays under 100 ms in the Maya window while a 500-lot city grows.

.venv/Scripts/python bench/bench_window.py

Starts Maya through the driver (tools/maya_driver), or uses the one it already started, in a new
scene. A timer grows the outline by half over 5 s while live update redraws by itself, once with
the generated roads and once with every road shape swapped for bench/box.usda. Exits with 1 if
either run's median update is 100 ms or more. Adding boxes costs far more here than headless, so
bench_maya.py can't stand in for this.
"""

import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools" / "maya_driver"))

from send import MayaUnreachable, send  # noqa: E402
from start import is_up, start, wait_until_closed  # noqa: E402

LIMIT_MS = 100.0
SECONDS = 5.0

# Runs inside Maya, which must keep drawing: a timer grows the outline, and the results wait in
# sys.city_bench for a later send() to read.
GROW = """
import sys, time
sys.path.insert(0, {bench!r})
from maya import cmds
import maya.api.OpenMaya as om
import maya.api.OpenMayaUI as omui
from PySide6 import QtCore

cmds.loadPlugin("cityLayoutPlugin", quiet=True)
import maya_city
from citylayout.roads import KIT_SHAPES, pieces
from citymaya import live, roads, scene

city, curve, _ = maya_city.make()
if {swapped}:
    for shape in KIT_SHAPES:
        roads.swap(city, shape, {bench!r} + "/box.usda")
live.tick()
panel = next(p for p in cmds.getPanel(type="modelPanel") if p in cmds.getPanel(visiblePanels=True))
cmds.modelEditor(panel, edit=True, displayAppearance="smoothShaded", displayLights="default")
cmds.viewFit(all=True)
cmds.select(clear=True)
cmds.refresh(force=True)


def count():
    layout = scene.layout(city)
    return len(layout.lots), len(pieces(layout, scene.params(city)))


bench = sys.city_bench = dict(before=count(), updates=[], done=False)
frames, redraw = [], scene.redraw


def timed(node):
    start = time.perf_counter()
    try:
        return redraw(node)
    finally:
        bench["updates"].append((time.perf_counter() - start) * 1000)


drawn = omui.MUiMessage.add3dViewPostRenderMsgCallback(
    panel, lambda *_: frames.append(time.perf_counter())
)
scene.redraw = timed
begun, timer = time.perf_counter(), QtCore.QTimer()


def step():
    share = (time.perf_counter() - begun) / {seconds}
    cmds.setAttr(curve + ".scaleX", 1 + 0.5 * min(share, 1.0))
    if share >= 1:
        timer.stop()
        scene.redraw = redraw
        om.MMessage.removeCallback(drawn)
        live.tick()
        bench.update(after=count(), frames=len(frames), done=True)


timer.timeout.connect(step)
timer.start(15)
bench["timer"] = timer  # kept, or Python would delete it
"""
READ = """
import json, sys
json.dumps({k: v for k, v in sys.city_bench.items() if k != "timer"})
"""


def _in_maya(code):
    reply = send(code)
    if not reply["ok"]:
        raise SystemExit(f"FAIL: Maya refused the check:\n{reply['traceback']}")
    return reply["result"]


def grow(swapped):
    """Grows the city once in Maya's window. Returns what GROW measured."""
    bench = str(ROOT / "bench").replace("\\", "/")
    _in_maya(GROW.format(bench=bench, swapped=swapped, seconds=SECONDS))
    deadline = time.monotonic() + 60
    while time.monotonic() < deadline:
        time.sleep(SECONDS / 2)
        found = json.loads(_in_maya(READ))
        if found["done"]:
            return found
    raise SystemExit("FAIL: the outline didn't finish growing within 60 s")


def report(name, found):
    """Prints one run's results. Returns whether it met the target."""
    updates, frames = sorted(found["updates"]), found["frames"]
    (lots, road_pieces), (more_lots, more_pieces) = found["before"], found["after"]
    print(f"{name}: {lots} to {more_lots} lots, {road_pieces} to {more_pieces} road pieces")
    if lots < 500 or more_lots < 1.4 * lots or len(updates) < 10 or frames < 10:
        print(f"FAIL: {len(updates)} updates, {frames} frames: too few, or the city didn't grow")
        return False
    median = updates[len(updates) // 2]
    over = sum(ms >= LIMIT_MS for ms in updates)
    print(
        f"  median update {median:.1f} ms, slowest {updates[-1]:.1f} ms, {over} of {len(updates)} "
        f"over {LIMIT_MS:.0f} ms, {frames / SECONDS:.0f} frames per second"
    )
    return median < LIMIT_MS


def main():
    ours = not is_up()
    start()
    try:
        grow(False)  # not counted: a Maya just started is still loading, and draws a few frames
        runs = {"generated roads": grow(False), "every road shape swapped": grow(True)}
    finally:
        if ours:  # one that was open already stays open
            try:
                send("from maya import cmds\ncmds.quit(force=True)", timeout=10)
            except MayaUnreachable:  # it quits before it answers
                pass
            wait_until_closed()
    met = [report(name, found) for name, found in runs.items()]
    print("PASS" if all(met) else f"FAIL: over {LIMIT_MS:.0f} ms, or not measured")
    return 0 if all(met) else 1


if __name__ == "__main__":
    sys.exit(main())
