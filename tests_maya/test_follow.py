"""M9: Follow, lock, lost lot (Maya tool spec reqs 12 and 16)."""

import math
import re

import pytest
from drawn import assert_drawn, layout, usda
from maya import cmds

from citymaya import live, placements, scene
from citymaya.rules import CityError, lot_numbers


@pytest.fixture(params=["m", "cm"])
def city(request):
    cmds.currentUnit(linear=request.param)
    curve = cmds.circle(normal=(0, 1, 0), radius=150, sections=16, constructionHistory=False)[0]
    city, _ = scene.create_city(curve)
    live.tick()
    assert cmds.getAttr(f"{city}.grid_angle") < 80  # so the tests' turns never wrap past 90
    return city


@pytest.fixture
def asset(tmp_path):
    """8 x 8 x 20 scene units, in proportion to the city in a meters or centimeters scene."""
    unit = 1.0 if cmds.currentUnit(query=True, linear=True) == "m" else 0.01
    return usda(tmp_path / "hall.usda", (8.0, 8.0, 20.0), unit)


def _near_middle(city, picks):
    """Box nodes for lots (a, b) in `picks` of the block nearest the origin that has them all."""
    by_numbers = {lot_numbers(box.lot_id): box for box in layout(city).boxes}
    blocks = [[by_numbers.get((i, j, a, b)) for a, b in picks] for i, j, _, _ in by_numbers]
    found = min((f for f in blocks if all(f)), key=lambda f: math.hypot(*f[0].center))
    boxes = scene.draw.boxes(city)
    return [boxes[box.lot_id] for box in found]


def _where(placement):
    (x, y, z), turn = (
        cmds.getAttr(f"{placement}.translate")[0],
        cmds.getAttr(f"{placement}.rotateY"),
    )
    return x, y, z, turn


def _turn_grid(city, degrees):
    cmds.setAttr(f"{city}.grid_angle", cmds.getAttr(f"{city}.grid_angle") + degrees)
    live.tick()


def _turned(where, degrees):
    """Where a placement stands after its frame turns about the origin by `degrees` of grid
    angle, carrying it along: (x, z) turn as the generator turns +X toward +Z."""
    x, y, z, turn = where
    c, s = math.cos(math.radians(degrees)), math.sin(math.radians(degrees))
    return x * c - z * s, y, x * s + z * c, turn - degrees


def _hidden(city):
    """Lots of unlocked placements: their boxes are hidden."""
    return [
        lot_id
        for placement in placements.find(city)
        if not cmds.getAttr(f"{placement}.locked")
        for lot_id in cmds.getAttr(f"{placement}.lotIds")
    ]


@pytest.mark.parametrize("picks", [[(0, 0)], [(0, 0), (1, 1)]], ids=["one lot", "one building"])
def test_an_unlocked_placement_follows_its_lots_with_its_nudge_kept(city, asset, picks):
    boxes = _near_middle(city, picks)
    (placement,) = placements.swap(city, boxes, asset, one_building=len(boxes) > 1)
    cmds.move(1.5, 0, -0.75, placement, relative=True)  # the artist's nudge
    cmds.rotate(0, 12, 0, placement, relative=True)
    nudged = _where(placement)
    live.tick()
    assert _where(placement) == pytest.approx(nudged)  # nothing moved its lots: it stays put
    _turn_grid(city, 10)
    assert _where(placement) == pytest.approx(_turned(nudged, 10))
    assert_drawn(city, layout(city), hidden=_hidden(city))


def test_a_locked_placement_never_moves_and_unlocking_leaves_it_where_it_is(city, asset):
    (placement,) = placements.swap(city, _near_middle(city, [(0, 0)]), asset)
    assert placements.toggle_lock([placement]) is True
    where = _where(placement)
    _turn_grid(city, 5)
    assert _where(placement) == pytest.approx(where)
    assert placements.toggle_lock([placement]) is False
    live.tick()
    assert _where(placement) == pytest.approx(where)
    assert_drawn(city, layout(city), hidden=_hidden(city))
    _turn_grid(city, 5)  # unlocked again: it follows from where it was left
    assert _where(placement) == pytest.approx(_turned(where, 5))


def test_lock_unlock_locks_all_unless_all_are_locked_as_one_undo_step(city, asset):
    a, b = placements.swap(city, _near_middle(city, [(0, 0), (1, 1)]), asset)
    locked = lambda: [cmds.getAttr(f"{p}.locked") for p in (a, b)]  # noqa: E731
    placements.toggle_lock([a])
    assert locked() == [True, False]
    shape = cmds.listRelatives(b, allDescendents=True, type="mayaUsdProxyShape", fullPath=True)
    placements.toggle_lock([a] + shape)  # a part of a placement stands for it
    assert locked() == [True, True]
    placements.toggle_lock([a, b])
    assert locked() == [False, False]
    cmds.undo()
    assert locked() == [True, True]
    with pytest.raises(CityError, match="select one or more placements to lock or unlock"):
        placements.toggle_lock(_near_middle(city, [(0, 0)]))


@pytest.fixture
def warnings(monkeypatch):
    shown = []
    monkeypatch.setattr(live.cmds, "warning", shown.append)
    return shown


@pytest.mark.parametrize("resume", ["lock", "remove", "undo"])
def test_a_lost_lot_stops_the_city_until_its_placement_is_locked_or_removed_or_the_edit_undone(
    city, asset, warnings, resume
):
    keep, lose = made = placements.swap(city, _near_middle(city, [(0, 0), (1, 0)]), asset)
    kept_lot, lost_lot = (cmds.getAttr(f"{p}.lotIds")[0] for p in made)
    live.tick()
    before, where = layout(city), [_where(p) for p in made]
    cmds.setAttr(f"{city}.lots_per_side", 1)  # lots (a, b) = (1, 0) are gone
    live.tick()
    (warning,) = warnings
    named = set(re.findall(r"\w+", warning))  # hall1 isn't hall
    assert {lose.split("|")[-1], lost_lot} <= named
    assert not {keep.split("|")[-1], kept_lot} & named
    assert sorted(placements.find(city)) == sorted(made)  # nothing deleted
    assert [v for p in made for v in _where(p)] == pytest.approx(sum(where, ()))  # unmoved
    assert_drawn(city, before, hidden=[kept_lot, lost_lot])  # the last good city stays
    {
        "lock": lambda: placements.toggle_lock([lose]),
        "remove": lambda: placements.remove([lose]),
        "undo": cmds.undo,
    }[resume]()
    live.tick()
    assert_drawn(city, layout(city), hidden=_hidden(city))
    assert cmds.getAttr(f"{city}.lots_per_side") == (2 if resume == "undo" else 1)


def test_one_lost_lot_of_a_building_stops_the_city_naming_only_that_lot(city, asset, warnings):
    (building,) = placements.swap(
        city, _near_middle(city, [(0, 0), (1, 0)]), asset, one_building=True
    )
    kept_lot, lost_lot = sorted(cmds.getAttr(f"{building}.lotIds"))
    cmds.setAttr(f"{city}.lots_per_side", 1)
    live.tick()
    (warning,) = warnings
    assert building.split("|")[-1] in warning and lost_lot in warning and kept_lot not in warning


def _delete_streets(_):
    cmds.delete("cityStreets")


def _lock_a_channel(channel):
    return lambda placement: cmds.setAttr(f"{placement}.{channel}", lock=True)


@pytest.mark.parametrize(
    ("break_it", "message"),
    [
        (_delete_streets, "street ground was deleted"),
        (_lock_a_channel("translateX"), "hall1's translate or rotateY is locked or connected"),
        (_lock_a_channel("rotateY"), "hall1's translate or rotateY is locked or connected"),
    ],
    ids=["deleted streets", "locked translateX", "locked rotateY"],
)
def test_a_refused_redraw_moves_no_placement_and_no_box(city, asset, warnings, break_it, message):
    made = placements.swap(city, _near_middle(city, [(0, 0), (1, 0)]), asset)
    live.tick()
    where = [_where(p) for p in made]
    boxes = {n: cmds.getAttr(f"{n}.matrix") for n in scene.draw.boxes(city).values()}
    break_it(made[1])  # the first could move, and must not
    for _ in range(3):  # each redraw used to move them further
        _turn_grid(city, 2)
    assert len(warnings) == 1 and message in warnings[0]
    assert [_where(p) for p in made] == where
    assert {n: cmds.getAttr(f"{n}.matrix") for n in boxes} == boxes


def test_locking_a_placement_whose_channel_is_locked_lets_the_city_go_on(city, asset, warnings):
    (placement,) = placements.swap(city, _near_middle(city, [(0, 0)]), asset)
    live.tick()
    where = _where(placement)
    cmds.setAttr(f"{placement}.rotateY", lock=True)
    _turn_grid(city, 5)
    assert len(warnings) == 1
    placements.toggle_lock([placement])  # what the warning says to do
    live.tick()
    assert _where(placement) == where
    box = next(iter(scene.draw.boxes(city).values()))
    assert cmds.getAttr(f"{box}.rotateY") == pytest.approx(-cmds.getAttr(f"{city}.grid_angle"))
