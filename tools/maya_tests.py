"""Run tests_maya/ in Maya's own Python, measuring coverage of the Maya-only code.

    "C:/Program Files/Autodesk/Maya2027/bin/mayapy.exe" tools/maya_tests.py

pytest and coverage come from out/mayadeps (installed once, see CLAUDE.md), so Maya's install is
never changed. The Maya-only files are listed once, as pyproject.toml's coverage `omit`: CI skips
them, and this run measures exactly them, failing below 100% lines and branches.
"""

import sys
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "out" / "mayadeps"))

import coverage  # noqa: E402
import pytest  # noqa: E402


def main():
    config = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    maya_only = [str(ROOT / path) for path in config["tool"]["coverage"]["run"]["omit"]]
    cov = coverage.Coverage(
        config_file=False,
        branch=True,
        include=maya_only,
        data_file=str(ROOT / "out" / ".coverage-maya"),
    )
    cov.start()
    code = pytest.main(["-q", "-p", "no:cacheprovider", str(ROOT / "tests_maya")])
    cov.stop()
    cov.save()
    percent = cov.report(show_missing=True)
    sys.exit(code or (1 if percent < 100 else 0))


if __name__ == "__main__":
    main()
