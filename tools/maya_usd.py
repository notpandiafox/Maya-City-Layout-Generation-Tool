"""The USD mayaUSD ships, for mayapy scripts that import pxr without starting Maya."""

import os
import sys
from pathlib import Path

# shortcut: one mayaUSD version, the one installed with Maya 2027; update it when mayaUSD updates.
MAYA_USD = Path("C:/Program Files/Autodesk/MayaUSD/Maya2027/0.38.0/mayausd/USD")


def use():
    """Puts mayaUSD's pxr on PATH and sys.path, and on PYTHONPATH for subprocesses."""
    os.environ["PATH"] = os.pathsep.join(
        [str(MAYA_USD / "lib"), str(MAYA_USD / "bin"), os.environ.get("PATH", "")]
    )
    os.environ["PYTHONPATH"] = os.pathsep.join(
        filter(None, [str(MAYA_USD / "lib" / "python"), os.environ.get("PYTHONPATH")])
    )
    sys.path.insert(0, str(MAYA_USD / "lib" / "python"))
