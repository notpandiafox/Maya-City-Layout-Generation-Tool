"""Speed check: exporting a 500-lot city with 20 placements to USD in under 2 s.

"C:/Program Files/Autodesk/Maya2027/bin/mayapy.exe" bench/bench_usd.py

Writes all four layers (write_city) of bench_generate's city, with 15 unlocked placements on lots
and 5 locked ones, all of a cm, Z-up asset. Runs on Maya's own pxr without starting Maya, like
tools/usd_tests.py. Exits with 1 if the median of 10 exports is 2 s or more.
"""

import os
import statistics
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
# shortcut: one mayaUSD version, as in tools/usd_tests.py; update both when mayaUSD updates.
MAYA_USD = Path("C:/Program Files/Autodesk/MayaUSD/Maya2027/0.38.0/mayausd/USD")
os.environ["PATH"] = os.pathsep.join(
    [str(MAYA_USD / "lib"), str(MAYA_USD / "bin"), os.environ.get("PATH", "")]
)
sys.path[:0] = [str(MAYA_USD / "lib" / "python"), str(ROOT / "src"), str(ROOT / "bench")]

from bench_generate import CENTERS, MAP, OUTLINE  # noqa: E402

from citylayout import Params, generate  # noqa: E402
from cityusd import Placement, write_city  # noqa: E402
from cityusd.layout import lot_center  # noqa: E402

LIMIT_S = 2.0
RUNS = 10
ASSET = str(ROOT / "tests_usd" / "assets" / "tower_cm_zup.usda")


def placements(layout):
    """20 placements on lots spread over the city: the first 15 unlocked, the last 5 locked."""
    lots = layout.lots[:: len(layout.lots) // 20][:20]
    return tuple(
        Placement(f"tower{k}", ASSET, (x, 0.0, z), 15.0, (lot.id,), locked=k >= 15)
        for k, (lot, (x, z)) in enumerate((lot, lot_center(lot)) for lot in lots)
    )


def main():
    params = Params()
    layout = generate(OUTLINE, CENTERS, params, MAP)
    placed = placements(layout)
    times = []
    with tempfile.TemporaryDirectory() as folder:
        for _ in range(RUNS):
            start = time.perf_counter()
            write_city(folder, layout, params, placed)
            times.append(time.perf_counter() - start)
    median = statistics.median(times)
    print(f"{len(layout.lots)} lots, {len(layout.boxes)} boxes, {len(placed)} placements")
    print(f"median {median:.3f} s, fastest {min(times):.3f} s, slowest {max(times):.3f} s")
    if len(layout.lots) < 500 or len(placed) < 20:
        print("FAIL: the check needs at least 500 lots and 20 placements")
        return 1
    if median >= LIMIT_S:
        print(f"FAIL: median {median:.3f} s is not under {LIMIT_S:.0f} s")
        return 1
    print("PASS")
    return 0


if __name__ == "__main__":
    sys.exit(main())
