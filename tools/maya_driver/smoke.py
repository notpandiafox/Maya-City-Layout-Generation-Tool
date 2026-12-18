"""The Maya driver's own test: starts Maya (or reuses a running one) and checks every feature.

Usage: .venv/Scripts/python tools/maya_driver/smoke.py
"""

import subprocess
import sys
from pathlib import Path

from send import MayaUnreachable, send
from start import OUT_DIR, start, wait_until_closed

HERE = Path(__file__).resolve().parent
failures = []


def check(ok, label):
    print(("PASS " if ok else "FAIL ") + label)
    if not ok:
        failures.append(label)


def main():
    start()

    reply = send("1 + 1")
    check(reply["ok"] and reply["result"] == "2", "1 + 1 comes back as 2")

    reply = send('print("hi")')
    check(reply["ok"] and reply["stdout"] == "hi\n", "printed output comes back in stdout")

    reply = send('raise ValueError("boom")')
    check(
        not reply["ok"] and "ValueError: boom" in reply["traceback"],
        "an error comes back as a traceback",
    )

    cli = subprocess.run(
        [sys.executable, str(HERE / "send.py"), "-c", 'raise ValueError("boom")'],
        capture_output=True,
        text=True,
    )
    check(
        cli.returncode == 1 and "ValueError: boom" in cli.stderr, "send.py exits with 1 on an error"
    )

    reply = send(
        "from maya import cmds\n"
        "cmds.file(new=True, force=True)\n"
        "circle = cmds.circle(normal=(0, 1, 0), radius=10)[0]\n"
        "cmds.listRelatives(circle, shapes=True, type='nurbsCurve')[0]"
    )
    check(
        reply["ok"] and "Shape" in reply["result"], "a NURBS circle is created and its shape found"
    )

    for kind in ("viewport", "window"):
        path = OUT_DIR / f"smoke_{kind}.png"
        path.unlink(missing_ok=True)
        relative = path.relative_to(OUT_DIR.parent.parent).as_posix()
        reply = send(f"import maya_side\nmaya_side.screenshot_{kind}({relative!r})")
        size = path.stat().st_size if path.exists() else 0
        check(reply["ok"] and size > 0, f"{kind} screenshot saved ({path})")
        if not reply["ok"]:
            print(reply["traceback"])

    try:
        send("from maya import cmds\ncmds.quit(force=True)", timeout=10)
    except MayaUnreachable:
        pass
    check(wait_until_closed(timeout=120), "Maya quits when told to")

    print(f"\n{len(failures)} failed" if failures else "\nall passed")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
