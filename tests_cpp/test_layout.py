"""The C++ core gives the same layout as Python: the same lot ids and box ids in the same order,
and every number (grid angle, blocks, corners, influence, boxes) within 1e-9."""

import json
import math
from pathlib import Path

import pytest
from cities import as_json, python_layout, random_cities
from helpers import golden_city

from citylayout import LayoutError, PaintedMap

GOLDEN = json.loads((Path(__file__).parent.parent / "tests" / "golden" / "layout.json").read_text())
SQUARE = [(0.0, 0.0), (100.0, 0.0), (100.0, 100.0), (0.0, 100.0)]
L_SHAPE = [(0.0, 0.0), (120.0, 0.0), (120.0, 50.0), (50.0, 50.0), (50.0, 120.0), (0.0, 120.0)]
MAP = PaintedMap((10.0, 10.0), 20.0, ((1.0, -1.0, 0.5), (0.0, 0.25, -0.75)))
EMPTY_ROWS = PaintedMap((10.0, 10.0), 20.0, ((), ()))
NO_ROWS = PaintedMap((10.0, 10.0), 20.0, ())


def _python(city):
    """Python's layout in the CLI's shape, read straight off it: a JSON round trip is slow."""
    layout = python_layout(city)
    return {
        "angle": layout.angle,
        "blocks": layout.blocks,
        "lots": [(lot.id, lot.corners, lot.influence) for lot in layout.lots],
        "boxes": [(b.lot_id, b.center, b.width, b.depth, b.angle, b.height) for b in layout.boxes],
    }


def _same(actual, expected):
    for key in ("lots", "boxes"):
        assert [item[0] for item in actual[key]] == [item[0] for item in expected[key]], key
    for key in ("angle", "blocks", "lots", "boxes"):
        a, b = _flat(actual[key]), _flat(expected[key])
        assert len(a) == len(b), key
        far = [
            (x, y)
            for x, y in zip(a, b, strict=True)
            if not math.isclose(x, y, rel_tol=1e-9, abs_tol=1e-9)
        ]
        assert far == [], key


def _flat(data):
    if isinstance(data, (list, tuple)):
        return [n for item in data for n in _flat(item)]
    return [] if isinstance(data, str) else [data]


def test_the_golden_city(cli):
    (answer,) = cli([as_json(*golden_city())])
    _same(answer, GOLDEN)


@pytest.mark.parametrize(
    "city",
    [
        as_json(SQUARE, angle=0.0),  # edges along the grid
        as_json(SQUARE, angle=-90.0),
        as_json(SQUARE),
        as_json(L_SHAPE, angle=7.0),  # concave
        as_json(SQUARE + [(1e-8, 1e-12)], angle=12.5),  # a closing point a hair past the start
        as_json(SQUARE, [(30.0, 40.0), (90.0, 10.0)], painted_map=MAP),  # map partly over the city
        as_json(SQUARE, [(500.0, 500.0)]),  # a center far outside
        as_json(SQUARE, painted_map=EMPTY_ROWS),  # rows with no values
        as_json(SQUARE, painted_map=NO_ROWS),
    ],
)
def test_hand_made_cities(cli, city):
    (answer,) = cli([city])
    _same(answer, _python(city))


def test_300_random_cities(cli):
    cities = random_cities(300)
    for k, (city, answer) in enumerate(zip(cities, cli(cities), strict=True)):
        try:
            expected = _python(city)
        except LayoutError as error:
            assert answer == {"error": str(error)}, k
        else:
            _same(answer, expected)
