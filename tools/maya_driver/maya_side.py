"""Loaded inside Maya by start.py. Opens the command port and does the work send.py asks for."""

import ast
import base64
import contextlib
import io
import json
import os
import traceback
from pathlib import Path

from maya import cmds


def boot():
    port = os.environ["MAYA_DRIVER_PORT"]
    log = os.environ["MAYA_DRIVER_LOG"]
    cmds.scriptEditorInfo(historyFilename=log, writeHistory=True)
    name = f"localhost:{port}"
    if not cmds.commandPort(name, query=True):
        cmds.commandPort(name=name, sourceType="python")


def run(encoded):
    """Run base64-encoded code like a REPL: the last expression's value comes back as `result`."""
    code = base64.b64decode(encoded).decode("utf-8")
    namespace = {"__name__": "__maya_driver__"}
    stdout = io.StringIO()
    reply = {"ok": True, "stdout": "", "result": None, "traceback": ""}
    try:
        tree = ast.parse(code)
        last = tree.body.pop() if tree.body and isinstance(tree.body[-1], ast.Expr) else None
        with contextlib.redirect_stdout(stdout):
            exec(compile(tree, "<maya_driver>", "exec"), namespace)
            if last is not None:
                value = eval(
                    compile(ast.Expression(last.value), "<maya_driver>", "eval"), namespace
                )
                reply["result"] = None if value is None else str(value)
    except BaseException:
        reply["ok"] = False
        reply["traceback"] = traceback.format_exc()
    reply["stdout"] = stdout.getvalue()
    return json.dumps(reply)


def _repo_path(path):
    """Relative paths are taken from the repo root, not from Maya's working folder."""
    path = Path(path)
    if not path.is_absolute():
        path = Path(os.environ["MAYA_DRIVER_DIR"]).parents[1] / path
    path.parent.mkdir(parents=True, exist_ok=True)
    return str(path)


def screenshot_viewport(path, width=1280, height=720):
    path = _repo_path(path)
    cmds.playblast(
        completeFilename=path,
        format="image",
        compression="png",
        frame=[cmds.currentTime(query=True)],
        viewer=False,
        showOrnaments=True,
        percent=100,
        widthHeight=(width, height),
        forceOverwrite=True,
    )
    return path


def _main_window():
    from maya import OpenMayaUI
    from PySide6 import QtWidgets
    from shiboken6 import wrapInstance

    return wrapInstance(int(OpenMayaUI.MQtUtil.mainWindow()), QtWidgets.QWidget)


def screenshot_window(path):
    """Render Maya's main window into a PNG. It never reads the screen, so other apps never show."""
    path = _repo_path(path)
    if not _main_window().grab().save(path, "PNG"):
        raise RuntimeError(f"could not save {path}")
    return path


def click(object_name):
    from PySide6 import QtWidgets

    for widget in QtWidgets.QApplication.allWidgets():
        if widget.objectName() == object_name and hasattr(widget, "click"):
            widget.click()
            return True
    raise LookupError(f"no clickable widget named {object_name!r}")
