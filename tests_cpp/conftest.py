"""The C++ tests drive the built citylayout_cli. A missing CLI fails the run: it never skips."""

import json
import os
import subprocess
from pathlib import Path

import pytest

BUILT = Path(__file__).resolve().parent.parent / "build" / "bin" / "citylayout_cli"


def cli_path():
    """CITYLAYOUT_CLI if set, else the CMake build's CLI (with .exe on Windows)."""
    if "CITYLAYOUT_CLI" in os.environ:
        return Path(os.environ["CITYLAYOUT_CLI"])
    return BUILT.with_suffix(".exe") if os.name == "nt" else BUILT


def pytest_configure(config):
    path = cli_path()
    if not path.is_file():
        raise pytest.UsageError(f"citylayout_cli isn't built at {path}: build it (CLAUDE.md)")


def run_cli(args, lines):
    """The CLI's output lines for these input lines."""
    result = subprocess.run(
        [str(cli_path()), *args],
        input="".join(line + "\n" for line in lines),
        capture_output=True,
        text=True,
        check=True,
    )
    return result.stdout.splitlines()


@pytest.fixture
def cli():
    """Runs the CLI on cities given as dicts, one per line. Returns one answer dict per city."""
    return lambda cities: [json.loads(line) for line in run_cli([], map(json.dumps, cities))]


@pytest.fixture
def calc():
    """Runs one of the CLI's number functions, e.g. calc("wrap", [[x], ...]): one row per call.

    Numbers go both ways as float.hex(), so they cross exactly, signed zeros and all.
    """

    def text(arg):
        return arg.hex() if isinstance(arg, float) else str(arg)

    def run(function, rows):
        lines = (" ".join(map(text, row)) for row in rows)
        return [line.split() for line in run_cli([function], lines)]

    return run
