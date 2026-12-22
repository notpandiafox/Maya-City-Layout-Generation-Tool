"""The C++ core lays out the same grid as Python: the grid angle, the blocks, and the lots' ids,
in the same order, and corners, every number within 1e-9."""

import json
import math
from pathlib import Path

import pytest
from cities import as_json, python_layout, random_cities
from helpers import golden_city

from citylayout import LayoutError

GOLDEN = json.loads((Path(__file__).parent.parent / "tests" / "golden" / "layout.json").read_text())
SQUARE = [(0.0, 0.0), (100.0, 0.0), (100.0, 100.0), (0.0, 100.0)]
L_SHAPE = [(0.0, 0.0), (120.0, 0.0), (120.0, 50.0), (50.0, 50.0), (50.0, 120.0), (0.0, 120.0)]


def _grid(data):
    """The parts of a layout the grid makes: angle, blocks, lot ids and corners."""
    return {
        "angle": data["angle"],
        "blocks": data["blocks"],
        "lots": [lot[:2] for lot in data["lots"]],
    }


def _python_grid(city):
    """_grid() of Python's layout, read straight off it: no JSON round trip, which is slow."""
    layout = python_layout(city)
    lots = [(lot.id, lot.corners) for lot in layout.lots]
    return {"angle": layout.angle, "blocks": layout.blocks, "lots": lots}


def _same_grid(actual, expected):
    assert [lot[0] for lot in actual["lots"]] == [lot[0] for lot in expected["lots"]]
    for key in ("angle", "blocks", "lots"):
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
    _same_grid(answer, _grid(GOLDEN))


@pytest.mark.parametrize(
    "city",
    [
        as_json(SQUARE, angle=0.0),  # edges along the grid
        as_json(SQUARE, angle=-90.0),
        as_json(SQUARE),
        as_json(L_SHAPE, angle=7.0),  # concave
        as_json(SQUARE + [(1e-8, 1e-12)], angle=12.5),  # a closing point a hair past the start
    ],
)
def test_hand_made_cities(cli, city):
    (answer,) = cli([city])
    _same_grid(answer, _python_grid(city))


def test_300_random_cities(cli):
    cities = random_cities(300)
    for k, (city, answer) in enumerate(zip(cities, cli(cities), strict=True)):
        try:
            expected = _python_grid(city)
        except LayoutError as error:
            assert answer == {"error": str(error)}, k
        else:
            _same_grid(answer, expected)
