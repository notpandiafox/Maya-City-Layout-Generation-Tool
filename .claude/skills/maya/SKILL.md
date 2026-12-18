---
name: maya
description: Drive the real Maya 2027 window for this project - start it, run Python in it, read errors, take screenshots, press UI buttons, quit. Use whenever a change needs checking in Maya, instead of asking the user to test by hand and paste errors back.
---

# Driving Maya

The driver lives in `tools/maya_driver/`. Run everything from the repo root with the venv's Python.

## Start
```bash
.venv/Scripts/python tools/maya_driver/start.py
```
Starts Maya 2027 with a command port on `localhost:7001` and waits (up to 5 minutes) until it answers. If a driver Maya is already running, it reuses it. A Maya the user opens themselves has no port.

If it times out, a dialog is probably waiting. Use computer use (below) to look, and tell the user.

## Run code
```bash
.venv/Scripts/python tools/maya_driver/send.py -c "from maya import cmds; cmds.ls(type='nurbsCurve')"
.venv/Scripts/python tools/maya_driver/send.py path/to/script.py
```
Works like a REPL: printed output comes back, and the value of the last expression is printed. On an error, the traceback goes to stderr and the exit code is 1. Exit code 2 means no Maya is listening.

Each call runs in a fresh namespace, so import what you need every time. Scene state (nodes, selection) persists between calls.

## Errors from UI callbacks
An error raised by a button or a scriptJob doesn't come back through `send.py`. Read the Script Editor log: `out/maya/script_editor.log`.

## Screenshots
```bash
.venv/Scripts/python tools/maya_driver/send.py -c "import maya_side; maya_side.screenshot_viewport(r'out/maya/view.png')"
.venv/Scripts/python tools/maya_driver/send.py -c "import maya_side; maya_side.screenshot_window(r'out/maya/window.png')"
```
Then open the PNG with Read.
- `screenshot_viewport` is the 3D view (a one-frame playblast). Use it to check geometry.
- `screenshot_window` is Maya's own UI: menus, Outliner, Channel Box, the tool's panels. The 3D view is black in it. It never captures other apps.

## Press a button
```bash
.venv/Scripts/python tools/maya_driver/send.py -c "import maya_side; maya_side.click('cityBuildButton')"
```
Finds a Qt widget by object name. The tool's UI gives its widgets object names for this.

## Real mouse and keyboard
For what code can't stand in for (dragging a locator in the viewport, checking how a panel feels), use computer use: `request_access` for "Maya 2027", then `app_screenshot` / `app_click` on `c:\program files\autodesk\maya2027\bin\maya.exe`. It works in the background, without taking over the user's screen. Release with `app_release` when done.

## Quit
```bash
.venv/Scripts/python tools/maya_driver/send.py -c "from maya import cmds; cmds.quit(force=True)"
```
`force=True` discards unsaved scene changes, so only quit a Maya that `start.py` opened.

## Check the driver itself
```bash
.venv/Scripts/python tools/maya_driver/smoke.py
```
Run after any change to `tools/maya_driver/`. It starts Maya, checks every feature above, and quits Maya.
