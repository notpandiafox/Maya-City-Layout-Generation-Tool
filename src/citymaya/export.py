"""Export USD: the city and its placements as USD layers (USD spec rule 14)."""

from pathlib import Path

import maya.api.OpenMaya as om
from maya import cmds

from citymaya import placements, roads, scene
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
            name=placed.name,
            asset=cmds.getAttr(f"{placed.path}.asset"),
            translate=placed.translate,
            rotate_y=placed.turn,
            lot_ids=placed.lot_ids,
            locked=placed.locked,
            source=placed.path,
        )
        for placed in scene.placed(city)
    )


def check(city):
    """Reads the files of the assets and the swapped road shapes again, refusing one the city can't
    use, and refuses a bad road setting, or while an unlocked placement's lots are gone: the city is
    stopped on a lost lot."""
    cmds.loadPlugin("mayaUsdPlugin", quiet=True)  # its pxr, which cityusd imports
    broken = placements.refresh(city) + roads.refresh(city)
    if broken:
        raise CityError("; ".join(broken))
    scene.roads(city)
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
        write_city(
            folder,
            scene.layout(city),
            scene.params(city),
            _records(city),
            meters_per_unit,
            scene.roads(city),
            roads.swaps(city),
        )
    except (OSError, ValueError) as error:  # an unwritable folder, an asset gone since
        raise CityError(str(error)) from None
