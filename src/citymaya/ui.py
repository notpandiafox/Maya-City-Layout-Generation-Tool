"""The City Layout window. Buttons only trigger actions; all state lives in the scene."""

from maya import cmds

from citylayout.roads import KIT_SHAPES
from citymaya import export, placements, roads, scene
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


def _asset_file(caption):
    """A USD file picked in a dialog, or None when cancelled."""
    path = cmds.fileDialog2(
        fileMode=1,
        caption=caption,
        fileFilter="USD (*.usd *.usda *.usdc *.usdz);;All files (*.*)",
    )
    return path[0] if path else None


def _swap():
    city = _the_city()
    selected = cmds.ls(selection=True, long=True)
    placements.selected_lots(city, selected)  # refuse before asking for a file
    asset = _asset_file("Swap boxes for a USD asset")
    if asset:
        made = placements.swap(city, selected, asset, one_building=options["one_building"])
        return placements.fit_warnings(city, made) + placements.transform_warnings(asset)
    return []


def _place():
    city = _the_city()
    asset = _asset_file("Place a USD asset")
    if asset:
        placements.place(city, asset)
        return placements.transform_warnings(asset)
    return []


def _lock():
    placements.toggle_lock(cmds.ls(selection=True, long=True))
    return []


def _remove():
    placements.remove(cmds.ls(selection=True, long=True))
    return []


def _shape_label(shape):
    return shape.replace("_", " ")


def _swap_shape():
    city, shape = _the_city(), options["road_shape"]
    roads.linked(city)  # refuse before asking for a file
    asset = _asset_file(f"Swap the {_shape_label(shape)} for a USD asset")
    if asset:
        roads.swap(city, shape, asset)
        return placements.transform_warnings(asset)
    return []


def _reset_shape():
    roads.reset(_the_city(), options["road_shape"])
    return []


def _export_usd():
    city = _the_city()
    export.check(city)  # refuse before asking for a folder
    start = export.default_folder()
    try:
        start.mkdir(parents=True, exist_ok=True)  # Maya's dialog opens elsewhere if it's missing
    except OSError:  # a read-only folder, or a file named usd: the artist picks another
        start = start.parent.parent  # the scene's own folder
    folder = cmds.fileDialog2(fileMode=3, caption="Export USD", startingDirectory=str(start))
    if folder:
        export.export(city, folder[0])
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


# The window's check box and list of road shapes, kept here so tests can set them.
options = {"one_building": False, "road_shape": KIT_SHAPES[0]}

BUTTONS = [
    ("Create city", _button(lambda: scene.create_city(_selected_curve())[1])),
    ("Refit grid", _button(lambda: scene.refit_grid(_the_city()))),
    ("Add center", _button(_add_center)),
    ("Paint ground", _button(_paint_ground)),
    ("Load map image", _button(_load_map_image)),
    ("Swap", _button(_swap)),
    ("Place", _button(_place)),
    ("Lock / Unlock", _button(_lock)),
    ("Remove", _button(_remove)),
    ("Swap shape", _button(_swap_shape)),
    ("Reset shape", _button(_reset_shape)),
    ("Export USD", _button(_export_usd)),
]


def show():  # pragma: no cover  (needs Maya's GUI: checked through the Maya driver)
    cmds.loadPlugin("cityLayoutPlugin", quiet=True)
    if cmds.window(WINDOW, exists=True):
        cmds.deleteUI(WINDOW)
    cmds.window(WINDOW, title="City Layout")
    cmds.columnLayout(adjustableColumn=True, rowSpacing=4)
    for label, action in BUTTONS:
        if label == "Swap shape":
            cmds.optionMenu(
                "cityLayoutRoadShape",
                label="Road shape",
                changeCommand=lambda picked: options.update(
                    road_shape=picked.lower().replace(" ", "_")
                ),
            )
            for shape in KIT_SHAPES:
                cmds.menuItem(label=_shape_label(shape).capitalize())
            picked = _shape_label(options["road_shape"]).capitalize()
            cmds.optionMenu("cityLayoutRoadShape", edit=True, value=picked)
        name = "".join(filter(str.isalnum, label.title()))
        cmds.button(f"cityLayout{name}", label=label, command=action)
        if label == "Swap":
            cmds.checkBox(
                "cityLayoutOneBuilding",
                label="One building",
                value=options["one_building"],
                changeCommand=lambda on: options.update(one_building=bool(on)),
            )
    cmds.showWindow(WINDOW)
