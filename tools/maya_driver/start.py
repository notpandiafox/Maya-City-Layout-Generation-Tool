"""Start Maya 2027 with the driver's command port open, and wait until it answers.

Usage: start.py   (does nothing if a Maya with the port is already running)
Maya's own prefs and userSetup.py are untouched: the port opens only in a Maya started here.
"""

import os
import subprocess
import sys
import time
from pathlib import Path

from send import PORT, MayaUnreachable, send

HERE = Path(__file__).resolve().parent
OUT_DIR = HERE.parent.parent / "out" / "maya"
MAYA = Path("C:/Program Files/Autodesk/Maya2027/bin/maya.exe")
BOOT_MEL = (
    "python(\"import os, sys; sys.path.insert(0, os.environ['MAYA_DRIVER_DIR']); "
    'import maya_side; maya_side.boot()")'
)


def is_up():
    try:
        return send("1", timeout=5)["ok"]
    except MayaUnreachable:
        return False


def start(timeout=300):
    if is_up():
        print(f"Maya is already listening on port {PORT}")
        return
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    env = dict(
        os.environ,
        MAYA_DRIVER_DIR=str(HERE),
        MAYA_DRIVER_PORT=str(PORT),
        MAYA_DRIVER_LOG=str(OUT_DIR / "script_editor.log"),
        # Finds citylayout.mod, so Maya loads the tool's plug-in and package from this repo.
        MAYA_MODULE_PATH=os.pathsep.join(
            filter(None, [str(HERE.parent.parent), os.environ.get("MAYA_MODULE_PATH")])
        ),
    )
    with open(OUT_DIR / "maya_output.log", "w") as log:
        subprocess.Popen(
            [str(MAYA), "-command", BOOT_MEL],
            env=env,
            stdout=log,
            stderr=subprocess.STDOUT,
            creationflags=subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP,
        )
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if is_up():
            print(f"Maya is listening on port {PORT}")
            return
        time.sleep(3)
    raise SystemExit(
        f"Maya didn't open port {PORT} within {timeout} s. A dialog may be waiting on screen; "
        f"see {OUT_DIR / 'maya_output.log'}"
    )


def wait_until_closed(timeout=120):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if not is_up():
            return True
        time.sleep(2)
    return False


if __name__ == "__main__":
    start()
    sys.exit(0)
