import math
import os
import re
import subprocess
import sys
from dataclasses import FrozenInstanceError, replace
from pathlib import Path

import pytest

from citylayout import Box, Layout, LayoutError, Lot, PaintedMap, Params
from citylayout.model import check_map, check_params, parse_point

SRC = Path(__file__).resolve().parent.parent / "src"


@pytest.mark.parametrize("package", ["citylayout", "citymaya"])
def test_importing_the_package_imports_no_maya_module(package):
    # citymaya's Maya-only modules (node, scene, ...) are imported on their own, never by it.
    code = (
        f"import sys, {package}; "
        "bad = [m for m in sys.modules if m == 'maya' or m.startswith('maya.')]; "
        "sys.exit(f'maya modules imported: {bad}' if bad else 0)"
    )
    result = subprocess.run(
        [sys.executable, "-c", code],
        env={**os.environ, "PYTHONPATH": str(SRC)},
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0, result.stderr


def test_params_defaults_match_the_spec():
    assert Params() == Params(
        block_size=20.0,
        street_width=6.0,
        lots_per_side=2,
        gap=1.0,
        min_height=3.0,
        max_height=60.0,
        falloff_radius=80.0,
        min_density=0.35,
        height_jitter=0.2,
        seed=0,
    )


def test_layout_types_are_frozen_and_compare_by_value():
    corners = ((0.0, 0.0), (1.0, 0.0), (1.0, 1.0), (0.0, 1.0))
    lot = Lot(id="lot_0_0_0_0", corners=corners, influence=0.5)
    box = Box(lot_id=lot.id, center=(0.5, 0.5), width=1.0, depth=1.0, angle=0.0, height=3.0)
    layout = Layout(angle=0.0, blocks=(corners,), lots=(lot,), boxes=(box,))
    assert layout == Layout(angle=0.0, blocks=(corners,), lots=(lot,), boxes=(box,))
    assert hash(layout) == hash(Layout(angle=0.0, blocks=(corners,), lots=(lot,), boxes=(box,)))
    with pytest.raises(FrozenInstanceError):
        layout.angle = 1.0  # type: ignore[misc]
    assert PaintedMap(origin=(0.0, 0.0), cell_size=1.0, values=((0.0,),)).cell_size == 1.0


def test_layout_error_is_a_value_error():
    assert issubclass(LayoutError, ValueError)


@pytest.mark.parametrize(
    "changes",
    [
        {},
        {"min_height": 60.0},
        {"min_density": 0.0},
        {"min_density": 1.0},
        {"height_jitter": 0.0},
        {"height_jitter": 1.0},
        {"gap": 0.0},
        {"gap": 4.999},
        {"lots_per_side": 1, "gap": 9.999},
    ],
)
def test_check_params_accepts_edge_values(changes):
    check_params(replace(Params(), **changes))


@pytest.mark.parametrize(
    ("changes", "name"),
    [
        ({"block_size": 0.0}, "block_size"),
        ({"block_size": -20.0}, "block_size"),
        ({"block_size": math.inf}, "block_size"),
        ({"street_width": 0.0}, "street_width"),
        ({"falloff_radius": 0.0}, "falloff_radius"),
        ({"falloff_radius": math.nan}, "falloff_radius"),
        ({"min_height": 0.0}, "min_height"),
        ({"max_height": 2.0}, "max_height"),
        ({"lots_per_side": 0}, "lots_per_side"),
        ({"lots_per_side": 1.5}, "lots_per_side"),
        ({"gap": -0.1}, "gap"),
        ({"gap": 5.0}, "gap"),
        ({"gap": math.nan}, "gap"),
        ({"min_density": -0.01}, "min_density"),
        ({"min_density": 1.01}, "min_density"),
        ({"height_jitter": -0.01}, "height_jitter"),
        ({"height_jitter": 1.01}, "height_jitter"),
        ({"seed": 1.5}, "seed"),
    ],
)
def test_check_params_rejects_each_bad_value_by_name(changes, name):
    bad = next(iter(changes.values()))
    with pytest.raises(LayoutError, match=rf"^{name} .*{re.escape(str(bad))}"):
        check_params(replace(Params(), **changes))


def test_check_map_accepts_full_range_and_empty():
    check_map(PaintedMap((0.0, 0.0), 1.0, ((-1.0, 0.0), (0.5, 1.0))))
    check_map(PaintedMap((0.0, 0.0), 1.0, ()))


@pytest.mark.parametrize(
    ("painted_map", "message"),
    [
        (PaintedMap((0.0, 0.0), 1.0, ((0.0, 1.5),)), r"map value 1\.5 at row 0, column 1"),
        (PaintedMap((0.0, 0.0), 1.0, ((0.0,), (-1.01,))), r"map value -1\.01 at row 1, column 0"),
        (PaintedMap((0.0, 0.0), 1.0, ((math.nan,),)), r"map value nan"),
        (PaintedMap((0.0, 0.0), 0.0, ((0.0,),)), r"cell_size .*0\.0"),
        (PaintedMap((0.0, 0.0), 1.0, ((0.0, 0.0), (0.0,))), r"row 1 has 1 values, row 0 has 2"),
    ],
)
def test_check_map_rejects_bad_maps(painted_map, message):
    with pytest.raises(LayoutError, match=message):
        check_map(painted_map)


def test_parse_point_accepts_pairs_of_numbers():
    assert parse_point((1, 2), "center") == (1.0, 2.0)
    assert parse_point([1.5, -2], "center") == (1.5, -2.0)


@pytest.mark.parametrize("value", [(1, 2, 3), (1,), 5, ("a", 1), None])
def test_parse_point_rejects_anything_but_a_pair(value):
    with pytest.raises(LayoutError, match=r"^center .* must be a pair \(x, z\) of numbers"):
        parse_point(value, "center")


@pytest.mark.parametrize("value", [(math.nan, 0.0), (0.0, math.inf), (-math.inf, 1.0)])
def test_parse_point_rejects_nan_and_infinity(value):
    with pytest.raises(LayoutError, match=r"^outline point .* is not finite"):
        parse_point(value, "outline point")


@pytest.mark.parametrize("origin", [(math.nan, 0.0), (0.0, math.inf)])
def test_check_map_rejects_a_bad_origin(origin):
    with pytest.raises(LayoutError, match="^map origin"):
        check_map(PaintedMap(origin, 1.0, ((0.0,),)))
