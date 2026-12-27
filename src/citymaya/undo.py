"""Undo for the city's writes: a button action is one step, a redraw adds none (spec req 21)."""

from contextlib import contextmanager

from maya import cmds


@contextmanager
def one_step(name):
    """Everything inside is one undo step, named `name`."""
    cmds.undoInfo(openChunk=True, chunkName=name)
    try:
        yield
    finally:
        cmds.undoInfo(closeChunk=True)


@contextmanager
def off():
    """Nothing inside goes into the undo queue, which keeps what came before it."""
    was = cmds.undoInfo(query=True, state=True)
    cmds.undoInfo(stateWithoutFlush=False)
    try:
        yield
    finally:
        cmds.undoInfo(stateWithoutFlush=was)
