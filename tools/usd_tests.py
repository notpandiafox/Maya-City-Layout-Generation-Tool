"""Run tests_usd/ in Maya's own Python, on the USD that mayaUSD ships, measuring cityusd.

    "C:/Program Files/Autodesk/Maya2027/bin/mayapy.exe" tools/usd_tests.py

CI runs the same tests on usd-core from pip (Python 3.13). Here they run on Maya's own pxr,
without starting Maya: its USD folders only need to be on PATH and PYTHONPATH, which this sets
for these tests and the subprocesses they start. Fails below 100% lines and branches of cityusd.
"""

import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
# shortcut: one mayaUSD version, the one installed with Maya 2027; update it when mayaUSD updates.
MAYA_USD = Path("C:/Program Files/Autodesk/MayaUSD/Maya2027/0.38.0/mayausd/USD")

os.environ["PATH"] = os.pathsep.join(
    [str(MAYA_USD / "lib"), str(MAYA_USD / "bin"), os.environ.get("PATH", "")]
)
os.environ["PYTHONPATH"] = os.pathsep.join(
    filter(None, [str(MAYA_USD / "lib" / "python"), os.environ.get("PYTHONPATH")])
)
sys.path[:0] = [str(ROOT / "out" / "mayadeps"), str(MAYA_USD / "lib" / "python")]

import coverage  # noqa: E402
import pytest  # noqa: E402


def main():
    cov = coverage.Coverage(
        config_file=False,
        branch=True,
        source=["cityusd"],
        data_file=str(ROOT / "out" / ".coverage-usd"),
    )
    cov.start()
    code = pytest.main(["-q", "-p", "no:cacheprovider", str(ROOT / "tests_usd")])
    cov.stop()
    if code:  # a failed run may have measured nothing, so there's no report to give
        sys.exit(code)
    cov.save()
    percent = cov.report(show_missing=True)
    sys.exit(1 if percent < 100 else 0)


if __name__ == "__main__":
    main()
