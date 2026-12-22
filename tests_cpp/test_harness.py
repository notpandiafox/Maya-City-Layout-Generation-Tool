"""The C++ test harness: the CLI answers each city, and a missing CLI stops the run."""

import os
import subprocess
import sys
from pathlib import Path

from cities import as_json

SQUARE = [(0.0, 0.0), (10.0, 0.0), (10.0, 10.0), (0.0, 10.0)]


def test_one_answer_per_city(cli):
    bad = as_json(SQUARE[:2])
    answers = cli([bad, as_json(SQUARE), bad])
    assert len(answers) == 3
    assert answers[0] == answers[2] != answers[1]


def test_a_missing_cli_fails_the_run():
    env = os.environ | {"CITYLAYOUT_CLI": str(Path(__file__).parent / "missing")}
    result = subprocess.run(
        [sys.executable, "-m", "pytest", "-p", "no:cacheprovider", __file__, "-k", "one_answer"],
        env=env,
        capture_output=True,
        text=True,
    )
    assert result.returncode == 4  # pytest's usage error: not skipped, not passed
    assert "citylayout_cli isn't built" in result.stderr
