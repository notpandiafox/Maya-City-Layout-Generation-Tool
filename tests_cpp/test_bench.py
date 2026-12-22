"""The CLI's bench mode: it lays out one city many times and reports its size and timings."""

import json

from cities import as_json, python_layout
from conftest import run_cli

SQUARE = [(0.0, 0.0), (100.0, 0.0), (100.0, 100.0), (0.0, 100.0)]


def test_bench_reports_the_city_and_its_timings():
    city = as_json(SQUARE, angle=10.0)
    (line,) = run_cli(["bench", "5"], [json.dumps(city)])
    lots, boxes, median, fastest, slowest = line.split()
    layout = python_layout(city)
    assert (int(lots), int(boxes)) == (len(layout.lots), len(layout.boxes))
    assert 0 <= float(fastest) <= float(median) <= float(slowest)
