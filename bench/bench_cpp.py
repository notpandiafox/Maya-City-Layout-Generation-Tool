"""Speed check for the C++ core: bench_generate's city at about 500 lots in under 2 ms, and at
about 5,000 lots (smaller blocks) in under 20 ms. Build citylayout_cli in Release first (CLAUDE.md):

.venv/Scripts/python bench/bench_cpp.py

Times generate() inside the CLI, so process start and JSON don't count. Exits with 1 if a median
of 200 runs is over its limit, or a city has fewer lots than the check needs.
"""

import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "bench"), str(ROOT / "tests_cpp")]

from bench_generate import CENTERS, MAP, OUTLINE  # noqa: E402
from cities import as_json  # noqa: E402
from conftest import cli_path  # noqa: E402

from citylayout import Params  # noqa: E402

RUNS = 200
CHECKS = (  # (least lots, settings, limit in ms)
    (500, Params(), 2.0),
    (5000, Params(block_size=6.2, street_width=2.0, gap=0.3), 20.0),
)


def main():
    failed = False
    for least, params, limit in CHECKS:
        city = json.dumps(as_json(OUTLINE, CENTERS, params, MAP))
        result = subprocess.run(
            [str(cli_path()), "bench", str(RUNS)],
            input=city + "\n",
            capture_output=True,
            text=True,
            check=True,
        )
        lots, boxes, median, fastest, slowest = result.stdout.split()
        print(f"{lots} lots, {boxes} boxes: median {float(median):.2f} ms, "
              f"fastest {float(fastest):.2f} ms, slowest {float(slowest):.2f} ms")  # fmt: skip
        if int(lots) < least:
            print(f"FAIL: only {lots} lots, the check needs at least {least}")
            failed = True
        elif float(median) >= limit:
            print(f"FAIL: median {float(median):.2f} ms is not under {limit:.0f} ms")
            failed = True
    print("FAIL" if failed else "PASS")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
