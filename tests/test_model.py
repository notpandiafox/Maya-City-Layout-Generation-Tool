import os
import subprocess
import sys
from dataclasses import FrozenInstanceError
from pathlib import Path

import pytest

from citylayout import Box, Layout, LayoutError, Lot, PaintedMap, Params

SRC = Path(__file__).resolve().parent.parent / "src"


def test_importing_citylayout_imports_no_maya_module():
    code = (
        "import sys, citylayout; "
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
