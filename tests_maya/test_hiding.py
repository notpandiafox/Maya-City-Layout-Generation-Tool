"""M10: hiding under free and locked placements, fit and street warnings (spec reqs 11, 14, 15)."""

import math

import pytest
from drawn import assert_drawn, layout, usda
from maya import cmds

from citylayout.footprint import covered, footprint
from citymaya import live, placements, scene, ui
from citymaya.rules import lot_numbers, lot_rectangle


@pytest.fixture(params=["m", "cm"])
def city(request):
    cmds.currentUnit(linear=request.param)
    curve = cmds.circle(normal=(0, 1, 0), radius=150, sections=16, constructionHistory=False)[0]
    city, _ = scene.create_city(curve)
    live.tick()
    return city


@pytest.fixture
def asset(tmp_path):
    """An asset maker, its size given in scene units whatever the scene's unit."""
    unit = 1.0 if cmds.currentUnit(query=True, linear=True) == "m" else 0.01
    count = iter(range(100))
    return lambda size: usda(tmp_path / f"asset{next(count)}.usda", size, unit)


@pytest.fixture
def warnings(monkeypatch):
    shown = []
    monkeypatch.setattr(live.cmds, "warning", shown.append)
    return shown


def _near_middle(city, picks):
    """Boxes (layout records) for lots (a, b) in `picks` of the block nearest the origin."""
    by_numbers = {lot_numbers(box.lot_id): box for box in layout(city).boxes}
    blocks = [[by_numbers.get((i, j, a, b)) for a, b in picks] for i, j, _, _ in by_numbers]
    return min((f for f in blocks if all(f)), key=lambda f: math.hypot(*f[0].center))


def _nodes(city, boxes):
    drawn = scene.draw.boxes(city)
    return [drawn[box.lot_id] for box in boxes]


def _hidden_by(placement, drawn):
    """The boxes the placement's footprint overlaps, by the shared rule CI tests."""
    x, _, z = cmds.getAttr(f"{placement}.translate")[0]
    corners = footprint(
        cmds.getAttr(f"{placement}.extent"), (x, z), cmds.getAttr(f"{placement}.rotateY")
    )
    return covered(corners, drawn.boxes)


def test_a_free_placement_hides_the_boxes_it_overlaps_until_it_moves_away(city, asset, warnings):
    left, right = _near_middle(city, [(0, 0), (1, 0)])
    (x0, z0), (x1, z1) = left.center, right.center
    across = asset((math.hypot(x1 - x0, z1 - z0), 1.0, 5.0))  # center to center
    placement = placements.place(city, across)
    cmds.setAttr(f"{placement}.translate", (x0 + x1) / 2, 0, (z0 + z1) / 2)
    cmds.setAttr(f"{placement}.rotateY", -layout(city).angle)
    live.tick()
    assert_drawn(city, layout(city), hidden=[left.lot_id, right.lot_id])
    assert warnings == []
    cmds.setAttr(f"{placement}.translateX", 10000.0)  # far out of town
    live.tick()
    assert_drawn(city, layout(city))
    (warning,) = warnings
    assert warning.endswith(f"{placement.split('|')[-1]} leaves the outline")
    cmds.undo()
    live.tick()
    assert_drawn(city, layout(city), hidden=[left.lot_id, right.lot_id])


def test_a_locked_placement_hides_what_it_overlaps_not_its_old_lot(city, asset):
    box = min(layout(city).boxes, key=lambda b: abs(math.hypot(*b.center) - 60))
    (placement,) = placements.swap(city, _nodes(city, [box]), asset((4.0, 2.0, 30.0)))
    placements.toggle_lock([placement])
    placement = placement.split("|")[-1]  # its path changed: it left its lot frame
    live.tick()
    assert_drawn(city, layout(city), hidden=[box.lot_id])  # standing over its own box
    cmds.setAttr(f"{city}.grid_angle", cmds.getAttr(f"{city}.grid_angle") + 20)  # lots move ~20
    live.tick()
    drawn = layout(city)
    hidden = _hidden_by(placement, drawn)
    assert box.lot_id not in hidden
    assert_drawn(city, drawn, hidden=hidden)


def test_a_swap_warns_when_the_asset_doesnt_fit_its_box(city, asset):
    (box,) = _near_middle(city, [(0, 0)])
    nodes = _nodes(city, [box])
    tight = asset((box.width * 1.24, box.depth * 0.76, box.height * 1.24))
    (placement,) = placements.swap(city, nodes, tight)
    assert placements.fit_warnings(city, [placement]) == []
    placements.remove([placement])
    loose = asset((box.width * 1.26, box.depth, box.height))
    (placement,) = placements.swap(city, nodes, loose)
    (warning,) = placements.fit_warnings(city, [placement])
    assert warning.startswith(f"{placement.split('|')[-1]}'s width") and "the box's" in warning


def test_one_building_is_measured_against_its_rectangle_and_tallest_box(city, asset):
    boxes = _near_middle(city, [(0, 0), (1, 0)])
    lots, _, width, depth = lot_rectangle([b.lot_id for b in boxes], layout(city))
    tallest = max(b.height for b in boxes)
    tower = asset((width, depth, tallest * 1.3))
    (building,) = placements.swap(city, _nodes(city, boxes), tower, one_building=True)
    (warning,) = placements.fit_warnings(city, [building])
    assert " height " in warning and "the tallest box's" in warning


def test_a_placement_warns_just_over_its_blocks_edge_not_just_under(city, asset, warnings):
    """The lot (1, 0) ends where its block does, half a lot right of its center."""
    (box,) = _near_middle(city, [(1, 0)])
    (placement,) = placements.swap(city, _nodes(city, [box]), asset((4.0, 2.0, 10.0)))
    live.tick()
    half_lot = cmds.getAttr(f"{city}.block_size") / cmds.getAttr(f"{city}.lots_per_side") / 2
    to_edge = half_lot - 2.0  # the asset is 4 wide
    cmds.move(to_edge - 0.001, 0, 0, placement, relative=True, objectSpace=True)
    live.tick()
    assert warnings == []
    cmds.move(0.002, 0, 0, placement, relative=True, objectSpace=True)
    live.tick()
    (warning,) = warnings
    assert warning.endswith(f"{placement.split('|')[-1]} leaves its block")


def test_the_swap_button_shows_fit_warnings(city, asset, monkeypatch):
    (box,) = _near_middle(city, [(0, 0)])
    small = asset((box.width / 2, box.depth, box.height))
    monkeypatch.setattr(cmds, "fileDialog2", lambda **_: [small])
    shown = []
    monkeypatch.setattr(ui.cmds, "warning", shown.append)
    cmds.select(_nodes(city, [box]))
    dict(ui.BUTTONS)["Swap"]()
    (warning,) = shown
    assert "width" in warning and "fit_tolerance" in warning
