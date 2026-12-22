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


@pytest.fixture
def cli():
    """Runs the CLI on cities given as dicts, one per line. Returns one answer dict per city."""

    def run(cities):
        result = subprocess.run(
            [str(cli_path())],
            input="".join(json.dumps(city) + "\n" for city in cities),
            capture_output=True,
            text=True,
            check=True,
        )
        return [json.loads(line) for line in result.stdout.splitlines()]

    return run
