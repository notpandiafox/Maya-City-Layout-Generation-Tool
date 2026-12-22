"""Each rule in the generator spec's "Bad input": the C++ core refuses it with Python's message."""

import math

from cities import as_json, python_error

from citylayout import PaintedMap, Params

SQUARE = [(0.0, 0.0), (100.0, 0.0), (100.0, 100.0), (0.0, 100.0)]
TINY = Params(block_size=0.5, street_width=0.1, gap=0.1)
TINY_2 = Params(block_size=0.005, street_width=0.005, gap=0.0001)
MAP = PaintedMap((0.0, 0.0), 10.0, ((0.0, 0.5), (-0.5, 1.0)))


def _map(origin=(0.0, 0.0), cell_size=10.0, values=((0.0, 0.5), (-0.5, 1.0))):
    return PaintedMap(origin, cell_size, values)


BAD = {
    # parameters out of range
    **{
        f"{name} {value}": as_json(SQUARE, params=Params(**{name: value}))
        for name in ("block_size", "street_width", "falloff_radius", "min_height")
        for value in (0.0, -1.0, math.inf, math.nan)
    },
    "max_height under min_height": as_json(SQUARE, params=Params(min_height=10.0, max_height=5.0)),
    "max_height inf": as_json(SQUARE, params=Params(max_height=math.inf)),
    "lots_per_side 0": as_json(SQUARE, params=Params(lots_per_side=0)),
    "lots_per_side -3": as_json(SQUARE, params=Params(lots_per_side=-3)),
    "gap below 0": as_json(SQUARE, params=Params(gap=-0.5)),
    "gap half a lot": as_json(SQUARE, params=Params(gap=5.0)),
    "gap nan": as_json(SQUARE, params=Params(gap=math.nan)),
    "min_density below 0": as_json(SQUARE, params=Params(min_density=-0.1)),
    "min_density nan": as_json(SQUARE, params=Params(min_density=math.nan)),
    "height_jitter above 1": as_json(SQUARE, params=Params(height_jitter=1.5)),
    # the map
    "map origin nan": as_json(SQUARE, painted_map=_map(origin=(math.nan, 0.0))),
    "map cell_size 0": as_json(SQUARE, painted_map=_map(cell_size=0.0)),
    "map cell_size inf": as_json(SQUARE, painted_map=_map(cell_size=math.inf)),
    "map ragged rows": as_json(SQUARE, painted_map=_map(values=((0.0, 0.5), (0.1,)))),
    "map value above 1": as_json(SQUARE, painted_map=_map(values=((0.0, 1.5),))),
    "map value below -1": as_json(SQUARE, painted_map=_map(values=((0.0,), (-1.0001,)))),
    "map value nan": as_json(SQUARE, painted_map=_map(values=((math.nan,),))),
    # the outline
    "outline of 2 points": as_json([(0.0, 0.0), (1.0, 0.0)]),
    "outline of 3 with a repeat": as_json([(0.0, 0.0), (5.0, 0.0), (5.0, 1e-12)]),
    "outline closed on its start": as_json([(0.0, 0.0), (5.0, 0.0), (0.0, 0.0)]),
    "outline crosses itself": as_json([(0.0, 0.0), (10.0, 10.0), (10.0, 0.0), (0.0, 10.0)]),
    "outline touches itself": as_json(
        [(0.0, 0.0), (10.0, 0.0), (5.0, 5.0), (10.0, 10.0), (0.0, 10.0), (5.0, 0.0)]
    ),  # fmt: skip
    "outline doubles back along itself": as_json(
        [
            (0.0, 0.0),
            (10.0, 0.0),
            (10.0, 10.0),
            (6.0, 10.0),
            (6.0, 0.0),
            (4.0, 0.0),
            (4.0, 10.0),
            (0.0, 10.0),
        ]
    ),  # fmt: skip
    "outline on one line": as_json([(0.0, 0.0), (5.0, 0.0), (10.0, 0.0)]),
    "outline too large": as_json([(-1e200, -1e200), (1e200, -1e200), (1e200, 1e200)]),
    "outline point nan": as_json([(0.0, 0.0), (math.nan, 1.0), (1.0, 1.0)]),
    "outline point inf": as_json([(0.0, 0.0), (1.0, -math.inf), (1.0, 1.0)]),
    # centers and the angle
    "center nan": as_json(SQUARE, centers=[(1.0, 2.0), (3.0, math.nan)]),
    "angle nan": as_json(SQUARE, angle=math.nan),
    "angle -inf": as_json(SQUARE, angle=-math.inf),
    # the grid's size: more than 100,000 lots, then so many it overflows
    "too many lots": as_json(SQUARE, params=TINY, angle=30.0),
    "too many lots to count": as_json(
        [(0.0, 0.0), (1.3e154, 0.0), (0.0, 1.3e154)], params=TINY_2, angle=0.0
    ),  # fmt: skip
}


def test_bad_input_gets_pythons_message(cli):
    expected = {label: python_error(city) for label, city in BAD.items()}
    assert None not in expected.values()  # every case is bad input in Python too
    answers = cli(BAD.values())
    assert {label: a.get("error") for label, a in zip(BAD, answers, strict=True)} == expected


def test_good_input_gets_past_the_checks(cli):
    """Until C4 lays out lots, a city that passes every check gets "not built"."""
    good = [
        as_json(SQUARE, [(50.0, 50.0)], painted_map=MAP, angle=-90.0),
        as_json(SQUARE + [(1e-8, 1e-12)], angle=12.5),  # a closing point a hair past the start
        as_json(SQUARE),
    ]
    assert all(python_error(city) is None for city in good)
    assert [a["error"] for a in cli(good)] == ["not built"] * 3
