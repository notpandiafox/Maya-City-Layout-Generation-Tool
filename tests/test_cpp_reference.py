"""What the C++ node must match: a golden layout of one fixed city, and arithmetic it can copy.

To save a new golden layout on purpose, after a change that is meant to move the numbers:
    WRITE_GOLDEN=1 python -m pytest tests/test_cpp_reference.py
"""

import ast
import json
import os
from pathlib import Path

import pytest
from helpers import as_data, golden_city

from citylayout import generate

GOLDEN = Path(__file__).parent / "golden" / "layout.json"
SOURCE = Path(__file__).parent.parent / "src" / "citylayout"
# Python adds these up with extra precision; a plain C++ loop or std::hypot rounds differently.
NOT_COPYABLE = {"sum", "math.dist", "math.hypot", "math.fsum"}


def _numbers(data):
    if isinstance(data, list):
        return [n for item in data for n in _numbers(item)]
    if isinstance(data, dict):
        return [n for key in sorted(data) for n in _numbers(data[key])]
    return [] if isinstance(data, str) else [data]


def test_the_city_matches_the_golden_layout():
    actual = as_data(generate(*golden_city()))
    if os.environ.get("WRITE_GOLDEN"):
        GOLDEN.parent.mkdir(exist_ok=True)
        GOLDEN.write_text(json.dumps(actual, indent=1) + "\n", encoding="utf-8")
    golden = json.loads(GOLDEN.read_text(encoding="utf-8"))
    # Which lots exist and which get boxes, in order, must be equal; numbers to the last 1e-9.
    assert [lot[0] for lot in actual["lots"]] == [lot[0] for lot in golden["lots"]]
    assert [box[0] for box in actual["boxes"]] == [box[0] for box in golden["boxes"]]
    assert _numbers(actual) == pytest.approx(_numbers(golden), rel=1e-9, abs=1e-9)


def test_the_generator_uses_only_arithmetic_cpp_can_copy():
    found = [
        f"{path.name}:{node.lineno} {ast.unparse(node.func)}"
        for path in sorted(SOURCE.glob("*.py"))
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8")))
        if isinstance(node, ast.Call) and ast.unparse(node.func) in NOT_COPYABLE
    ]
    assert found == []
