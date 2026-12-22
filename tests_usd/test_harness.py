"""U1: these tests run on the USD that Maya ships, and cityusd stays free of Maya."""

import os
import subprocess
import sys
from pathlib import Path

from pxr import Usd

import cityusd

SRC = Path(__file__).resolve().parent.parent / "src"


def test_usd_is_the_version_maya_ships():
    assert Usd.GetVersion() == (0, 25, 11)


def test_cityusd_is_the_package_in_this_repo():
    assert Path(cityusd.__file__).parent == SRC / "cityusd"


def test_importing_cityusd_imports_no_maya_module_and_nothing_of_the_maya_tool():
    code = (
        "import sys, cityusd; "
        "bad = [m for m in sys.modules if m.split('.')[0] in ('maya', 'citymaya')]; "
        "sys.exit(f'maya modules imported: {bad}' if bad else 0)"
    )
    path = os.pathsep.join(filter(None, [str(SRC), os.environ.get("PYTHONPATH")]))
    result = subprocess.run(
        [sys.executable, "-c", code],
        env={**os.environ, "PYTHONPATH": path},
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0, result.stderr
