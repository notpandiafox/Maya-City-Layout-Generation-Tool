"""The City Layout window. Buttons only trigger actions; all state lives in the scene."""

from maya import cmds

from citymaya import scene
from citymaya.rules import CityError

WINDOW = "cityLayoutWindow"


def _create_city(*_):
    selected = cmds.ls(selection=True, long=True)
    try:
        if len(selected) != 1:
            raise CityError("select one closed NURBS curve")
        _city, warnings = scene.create_city(selected[0])
    except CityError as error:
        cmds.warning(str(error))
        return
    for warning in warnings:
        cmds.warning(warning)


def _add_center(*_):
    cities = cmds.ls(type="cityLayout")
    if not cities:
        cmds.warning("make a city first: select a closed curve and press Create city")
        return
    cmds.select(scene.add_center(cities[0]))


BUTTONS = [("Create city", _create_city), ("Add center", _add_center)]


def show():  # pragma: no cover  (needs Maya's GUI: checked through the Maya driver)
    cmds.loadPlugin("cityLayoutPlugin", quiet=True)
    if cmds.window(WINDOW, exists=True):
        cmds.deleteUI(WINDOW)
    cmds.window(WINDOW, title="City Layout")
    cmds.columnLayout(adjustableColumn=True, rowSpacing=4)
    for label, action in BUTTONS:
        cmds.button(f"cityLayout{label.title().replace(' ', '')}", label=label, command=action)
    cmds.showWindow(WINDOW)
