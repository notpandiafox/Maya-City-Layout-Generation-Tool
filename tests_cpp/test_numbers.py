"""Numbers the C++ core must give to the bit: the per-lot random draws, the grid angle's wrap,
degree and radian conversion, and Python's float text for error messages."""

import math
import random
import struct

from citylayout.geometry import wrap_angle
from citylayout.rng import lot_stream

RANDOM = random.Random(2027)


def _lot_id():
    def num(k):
        return f"m{-k}" if k < 0 else str(k)

    i, j = RANDOM.randint(-60, 60), RANDOM.randint(-60, 60)
    return f"lot_{num(i)}_{num(j)}_{RANDOM.randint(0, 3)}_{RANDOM.randint(0, 3)}"


def _any_double():
    """Any finite double, from random bits: every exponent turns up."""
    while True:
        x = struct.unpack("<d", RANDOM.getrandbits(64).to_bytes(8, "little"))[0]
        if math.isfinite(x):
            return x


def _same(a, b):
    """Equal to the bit (so -0.0 isn't 0.0), with nan equal to nan."""
    return (math.isnan(a) and math.isnan(b)) or a.hex() == b.hex()


EDGES = [0.0, -0.0, 1.0, -7.25, 20.0, 0.1, 1 / 3, 2.5, 100.0, 1e-5, 1e-4, 0.0001234, 1e15,
         9999999999999998.0, 1e16, 1.5e16, 123456789012345678.0, 1e22, 5e-324,
         1.7976931348623157e308, -1e-300, math.inf, -math.inf, math.nan]  # fmt: skip


def test_draws_match_python(calc):
    seeds = [0, 7, -1, 2**62, -(2**62)] + [RANDOM.randint(-(10**9), 10**9) for _ in range(995)]
    cases = [(seed, _lot_id()) for seed in seeds]
    for (seed, lot_id), answer in zip(cases, calc("draws", cases), strict=True):
        stream = lot_stream(seed, lot_id)
        assert [float.fromhex(a) for a in answer] == [next(stream), next(stream)], (seed, lot_id)


def test_wrap_angle_matches_python(calc):
    xs = EDGES[:-3] + [-90.0, -1e-20, 89.9999999999, 90.0, 450.0, -45.5, 1e300]
    xs += [RANDOM.uniform(-1e4, 1e4) for _ in range(1000)]
    for x, (answer,) in zip(xs, calc("wrap", [[x] for x in xs]), strict=True):
        assert _same(float.fromhex(answer), wrap_angle(x)), x


def test_angle_conversions_match_python(calc):
    xs = EDGES + [RANDOM.uniform(-720, 720) for _ in range(1000)]
    for function, python in (("radians", math.radians), ("degrees", math.degrees)):
        for x, (answer,) in zip(xs, calc(function, [[x] for x in xs]), strict=True):
            assert _same(float.fromhex(answer), python(x)), (function, x)


def test_repr_matches_python(calc):
    xs = EDGES + [_any_double() for _ in range(1000)]
    for x, (answer,) in zip(xs, calc("repr", [[x] for x in xs]), strict=True):
        assert answer == repr(x), x
