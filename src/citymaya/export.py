"""Export USD: the city and its placements as USD layers (USD spec rule 14)."""

from pathlib import Path

import maya.api.OpenMaya as om
from maya import cmds

from citymaya import placed, placements, scene
from citymaya.rules import CityError


def default_folder():
    """usd/<scene name>/ next to the saved scene. Refuses an unsaved scene."""
    saved = cmds.file(query=True, sceneName=True)
    if not saved:
        raise CityError(
            "save the scene first: the export goes next to it, where a regenerate reads it"
        )
    path = Path(saved)
    return path.parent / "usd" / path.stem


def _records(city):
    """The city's placements as cityusd records, where each stands now."""
    from cityusd import Placement

    return tuple(
        Placement(
            name=p.name,
            asset=cmds.getAttr(f"{p.path}.asset"),
            translate=p.translate,
            rotate_y=p.turn,
            lot_ids=p.lot_ids,
            locked=p.locked,
            source=p.path,
        )
        for p in placed.read(city)
    )


def check(city):
    """Brings the city up to date, refusing with its warning while it's stopped (spec req 22), so
    each asset is written where it is about to stand; a lost lot is one such refusal. Then reads
    the assets' files again, refusing one the city can't use."""
    cmds.loadPlugin("mayaUsdPlugin", quiet=True)  # its pxr, which cityusd imports
    scene.redraw(city)
    broken = placements.refresh(city)
    if broken:
        raise CityError("; ".join(broken))


def export(city, folder):
    """Writes all four layers into `folder`, after check(). A refusal or a failure writes
    nothing."""
    check(city)
    from cityusd import write_city

    meters_per_unit = om.MDistance(1.0, om.MDistance.uiUnit()).asMeters()
    try:
        write_city(folder, scene.layout(city), scene.params(city), _records(city), meters_per_unit)
    except (OSError, ValueError) as error:  # an unwritable folder, an asset gone since
        raise CityError(str(error)) from None
