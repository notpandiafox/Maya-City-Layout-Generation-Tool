"""The City Layout window. Buttons only trigger actions; all state lives in the scene."""

from maya import cmds

from citymaya import scene
from citymaya.rules import CityError

WINDOW = "cityLayoutWindow"


def _selected_curve():
    selected = cmds.ls(selection=True, long=True)
    if len(selected) != 1:
        raise CityError("select one closed NURBS curve")
    return selected[0]


def _the_city():
    cities = cmds.ls(type="cityLayout")
    if not cities:
        raise CityError("make a city first: select a closed curve and press Create city")
    return cities[0]


def _add_center():
    cmds.select(scene.add_center(_the_city()))
    return []


def _paint_ground():
    cmds.select(scene.paint_ground(_the_city()))  # ready for Mesh Display > Paint Vertex Color
    return []


def _load_map_image():
    city = _the_city()
    path = cmds.fileDialog2(
        fileMode=1,
        caption="Load map image",
        fileFilter="Images (*.png *.jpg *.jpeg *.tif *.tiff *.exr *.iff *.bmp);;All files (*.*)",
    )
    if path:  # None when cancelled
        scene.load_map_image(city, path[0])
    return []


def _button(action):
    """A button's command: runs the action and shows its warnings, or why it was refused."""

    def command(*_):
        try:
            warnings = action()
        except CityError as error:
            warnings = [str(error)]
        for warning in warnings:
            cmds.warning(warning)

    return command


BUTTONS = [
    ("Create city", _button(lambda: scene.create_city(_selected_curve())[1])),
    ("Refit grid", _button(lambda: scene.refit_grid(_the_city()))),
    ("Add center", _button(_add_center)),
    ("Paint ground", _button(_paint_ground)),
    ("Load map image", _button(_load_map_image)),
]


def show():  # pragma: no cover  (needs Maya's GUI: checked through the Maya driver)
    cmds.loadPlugin("cityLayoutPlugin", quiet=True)
    if cmds.window(WINDOW, exists=True):
        cmds.deleteUI(WINDOW)
    cmds.window(WINDOW, title="City Layout")
    cmds.columnLayout(adjustableColumn=True, rowSpacing=4)
    for label, action in BUTTONS:
        cmds.button(f"cityLayout{label.title().replace(' ', '')}", label=label, command=action)
    cmds.showWindow(WINDOW)
