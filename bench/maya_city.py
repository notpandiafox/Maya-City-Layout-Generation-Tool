"""bench_generate's city, made in Maya: bench_maya and bench_window both time it."""

from bench_generate import CENTERS, OUTLINE
from maya import cmds


def make():
    """A new meters scene with the city. Returns (city node, its curve, its center locators)."""
    from citymaya import scene

    cmds.file(new=True, force=True)
    cmds.currentUnit(linear="m")
    curve = cmds.curve(degree=1, point=[(x, 0.0, z) for x, z in OUTLINE])
    cmds.closeCurve(curve, preserveShape=0, replaceOriginal=True, constructionHistory=False)
    city, _ = scene.create_city(curve)
    locators = [cmds.listConnections(f"{city}.centers", destination=False)[0]]
    locators += [scene.add_center(city) for _ in CENTERS[1:]]
    for locator, (x, z) in zip(locators, CENTERS, strict=True):
        cmds.move(x, 0, z, locator, absolute=True)
    return city, curve, locators
