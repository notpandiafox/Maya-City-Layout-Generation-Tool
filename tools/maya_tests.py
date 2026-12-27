"""Run tests_maya/ in Maya's own Python, once per node, measuring coverage of the Maya-only code.

    "C:/Program Files/Autodesk/Maya2027/bin/mayapy.exe" tools/maya_tests.py

Each run is its own mayapy: first with the Python node (CITYLAYOUT_NODE=python), then with the
C++ node, which must be built first (build/plug-ins/cityLayout.mll, see CLAUDE.md). pytest and
coverage come from out/mayadeps (installed once, see CLAUDE.md), so Maya's install is never
changed. The Maya-only files are listed once, as pyproject.toml's coverage `omit`: CI skips
them, and the two runs together must cover exactly them, failing below 100% lines and branches.
"""

import os
import subprocess
import sys
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "out" / "mayadeps"))

import coverage  # noqa: E402
import pytest  # noqa: E402

NODES = ("python", "cpp")
MLL = ROOT / "build" / "plug-ins" / "cityLayout.mll"


def _coverage(maya_only, name):
    data = str(ROOT / "out" / name)
    return coverage.Coverage(config_file=False, branch=True, include=maya_only, data_file=data)


def run(node, maya_only):
    """One run of tests_maya/ on one node, saving its coverage data for main() to combine."""
    os.environ["CITYLAYOUT_NODE"] = node
    cov = _coverage(maya_only, f".coverage-maya.{node}")
    cov.start()
    code = pytest.main(["-q", "-p", "no:cacheprovider", str(ROOT / "tests_maya")])
    cov.stop()
    cov.save()
    return code


def main():
    config = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    maya_only = [str(ROOT / path) for path in config["tool"]["coverage"]["run"]["omit"]]
    if len(sys.argv) > 1:
        sys.exit(run(sys.argv[1], maya_only))
    if not MLL.exists():
        sys.exit(f"build the C++ node first: {MLL} is missing")
    codes = []
    for node in NODES:
        print(f"--- tests_maya/ on the {node} node", flush=True)
        codes.append(subprocess.run([sys.executable, __file__, node]).returncode)
    cov = _coverage(maya_only, ".coverage-maya")
    cov.combine([str(ROOT / "out" / f".coverage-maya.{node}") for node in NODES])
    cov.save()
    percent = cov.report(show_missing=True)
    sys.exit(max(codes) or (1 if percent < 100 else 0))


if __name__ == "__main__":
    main()
