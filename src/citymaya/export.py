"""Export USD: the city and its placements as USD layers (USD spec rule 14)."""

from pathlib import Path

import maya.api.OpenMaya as om
from maya import cmds

from citymaya import placements, scene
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
            name=path.split("|")[-1],
            asset=cmds.getAttr(f"{path}.asset"),
            translate=tuple(cmds.getAttr(f"{path}.translate")[0]),
            rotate_y=cmds.getAttr(f"{path}.rotateY"),
            lot_ids=tuple(cmds.getAttr(f"{path}.lotIds") or ()),
            locked=cmds.getAttr(f"{path}.locked"),
            source=path,
        )
        for path in placements.find(city)
    )


def check(city):
    """Refuses while an unlocked placement's lots are gone: the city is stopped on a lost lot."""
    cmds.loadPlugin("mayaUsdPlugin", quiet=True)  # its pxr, which cityusd imports
    from cityusd import LostLot
    from cityusd.lost import check_lots

    try:
        check_lots(scene.layout(city), _records(city))
    except LostLot as error:
        raise CityError(str(error)) from None


def export(city, folder):
    """Writes all four layers into `folder`, after check(). A refusal or a failure writes
    nothing."""
    check(city)
    from cityusd import write_city

    meters_per_unit = om.MDistance(1.0, om.MDistance.uiUnit()).asMeters()
    try:
        write_city(folder, scene.layout(city), scene.params(city), _records(city), meters_per_unit)
    except (OSError, ValueError) as error:  # a missing or broken asset, an unwritable folder
        raise CityError(str(error)) from None
