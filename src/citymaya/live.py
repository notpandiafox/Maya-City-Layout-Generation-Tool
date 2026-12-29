"""Live update: a city redraws itself when its curve, centers or settings change.

A dirty callback on each city node marks the city; a timer redraws the marked cities. Measured
with a real mouse drag in Maya 2027: the timer fires during a drag (idle events don't), and boxes
changed from a timer show, while boxes changed before a viewport draw don't. A dirty callback
fires only when a clean plug turns dirty; the redraw reads every input, which cleans them again.
"""

import time

import maya.api.OpenMaya as om
from maya import cmds

from citymaya import placed, placements, scene
from citymaya.node import NAME
from citymaya.rules import CityError, Unseen

STAGE = "mayaUsdProxyShape"
PERIOD = 0.03  # seconds between timer checks
RETRY = 1.0  # seconds between retries of a city stopped by an Unseen refusal

_callbacks = []  # the plug-in's own callback ids, removed by stop()
_watched = {}  # MObjectHandle hash code: (handle, its callback ids), one per city node
_pending = set()  # hash codes of cities waiting for a redraw
_warned = {}  # hash code: the last warning shown for that city
_retry = {}  # hash code: when to redraw that city again, its fix being Unseen
_clock = time.monotonic


def _watch(node, *_):
    handle = om.MObjectHandle(node)
    key = handle.hashCode()
    if key not in _watched:  # an undo or redo can add the same node again
        ids = [
            om.MNodeMessage.addNodeDirtyPlugCallback(node, lambda *_: _pending.add(key)),
            om.MNodeMessage.addNodeDestroyedCallback(node, lambda *_: _forget(key)),
        ]
        _watched[key] = (handle, ids)
        _pending.add(key)  # opening a scene dirties nothing, but its assets' stages need locking


def _forget(key):
    """A freed node's hash code can come back for a new node, so its entry must go with it."""
    _, ids = _watched.pop(key)
    om.MMessage.removeCallbacks(ids)
    _pending.discard(key)
    _warned.pop(key, None)
    _retry.pop(key, None)


def _added(node, *_):
    """An asset copied with Ctrl+D dirties no city: it isn't linked to one yet."""
    if om.MFnDependencyNode(node).typeName == STAGE:
        _pending.update(_watched)


def _removed(node, *_):
    """An undo of a copy, or of Create city, leaves links no other undo step will cut."""
    fn = om.MFnDependencyNode(node)
    if fn.typeName == NAME or fn.hasAttribute("lotFrame"):
        placed.cut_links(node)
        _pending.update(_watched)


def _opened(*_):
    """An asset's file can have changed since the scene was saved."""
    for city in cmds.ls(type=NAME):
        for warning in placements.refresh(city):
            cmds.warning(f"{city}: {warning}")


def _redraw(city, key):
    _retry.pop(key, None)
    try:
        message = "; ".join(scene.redraw(city))
    except Unseen as error:
        message = str(error)
        _retry[key] = _clock() + RETRY
    except CityError as error:
        message = str(error)
    except Exception as error:  # the timer's only boundary: a traceback here would repeat
        message = f"the update failed ({type(error).__name__}: {error})"
    if message and message != _warned.get(key):
        cmds.warning(f"{city}: {message}")
    _warned[key] = message


def tick(*_):
    """Redraws every city whose inputs changed since the last tick, or whose retry is due. Maya's
    timer calls this."""
    _pending.update(key for key, due in _retry.items() if due <= _clock())
    while _pending:
        key = _pending.pop()
        handle, _ = _watched[key]
        if handle.isValid():  # a deleted city waits in the undo queue: skip it
            changed = cmds.file(query=True, modified=True)
            _redraw(om.MFnDependencyNode(handle.object()).name(), key)
            cmds.file(modified=changed)  # only an edit asks to be saved, not the redraw after it
            _pending.discard(key)  # the redraw stored the painted map on the city: not a change


def start():
    """Watches every city node made from now on. The plug-in calls this when it loads."""
    _callbacks.append(om.MDGMessage.addNodeAddedCallback(_watch, NAME))
    _callbacks.append(om.MSceneMessage.addCallback(om.MSceneMessage.kAfterOpen, _opened))
    # By a type Maya always has: mayaUSD may not be loaded yet.
    _callbacks.append(om.MDGMessage.addNodeAddedCallback(_added, "surfaceShape"))
    _callbacks.append(om.MDGMessage.addNodeRemovedCallback(_removed, "dependNode"))
    _callbacks.append(om.MTimerMessage.addTimerCallback(PERIOD, tick))


def stop():
    """Removes the plug-in's callbacks. The plug-in calls this when it unloads.

    Maya won't unload it while any city exists, even one in the undo queue, so by now every
    city's own callbacks went with its node.
    """
    om.MMessage.removeCallbacks(_callbacks)
    _callbacks.clear()
