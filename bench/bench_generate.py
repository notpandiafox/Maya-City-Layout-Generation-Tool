"""Speed check: a 500-lot city must generate in under 50 ms. Run in Maya's Python:

"C:/Program Files/Autodesk/Maya2027/bin/mayapy.exe" bench/bench_generate.py

Exits with 1 if the median of 50 runs is 50 ms or more.
"""

import math
import statistics
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from citylayout import PaintedMap, Params, generate  # noqa: E402

LIMIT_MS = 50.0
RUNS = 50

# A 200-point blob (an ellipse with a wobble), turned 17 degrees: a curve an artist might draw.
OUTLINE = tuple(
    (
        (205 + 12 * math.sin(5 * t)) * math.cos(t) * math.cos(0.3)
        - 150 * math.sin(t) * math.sin(0.3),
        (205 + 12 * math.sin(5 * t)) * math.cos(t) * math.sin(0.3)
        + 150 * math.sin(t) * math.cos(0.3),
    )
    for t in (2 * math.pi * k / 200 for k in range(200))
)
CENTERS = ((40.0, 10.0), (-90.0, -30.0), (100.0, 60.0))
MAP = PaintedMap(
    (-250.0, -250.0),
    25.0,
    tuple(tuple(math.sin(r / 3) * math.cos(c / 4) * 0.5 for c in range(21)) for r in range(21)),
)


def main():
    params = Params()
    layout = generate(OUTLINE, CENTERS, params, MAP)
    times = []
    for _ in range(RUNS):
        start = time.perf_counter()
        generate(OUTLINE, CENTERS, params, MAP)
        times.append((time.perf_counter() - start) * 1000)
    median = statistics.median(times)
    print(f"Python {sys.version.split()[0]}: {len(layout.lots)} lots, {len(layout.boxes)} boxes")
    print(f"median {median:.1f} ms, fastest {min(times):.1f} ms, slowest {max(times):.1f} ms")
    if len(layout.lots) < 500:
        print(f"FAIL: only {len(layout.lots)} lots, the check needs at least 500")
        return 1
    if median >= LIMIT_MS:
        print(f"FAIL: median {median:.1f} ms is not under {LIMIT_MS:.0f} ms")
        return 1
    print("PASS")
    return 0


if __name__ == "__main__":
    sys.exit(main())
