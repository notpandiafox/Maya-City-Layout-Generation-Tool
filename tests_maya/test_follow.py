"""M9 and M15: follow by lot frames, lock, lost lot (Maya tool spec reqs 12 and 16)."""

import math
import re

import pytest
from drawn import assert_drawn, layout, usda, where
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


@pytest.fixture
def warnings(monkeypatch):
    shown = []
    monkeypatch.setattr(live.cmds, "warning", shown.append)
    return shown


def _names(made):
    """The placements' own names, which stay when Lock / Unlock changes their paths."""
    return [path.split("|")[-1] for path in made]


def _frames():
    group = cmds.listConnections("city.placement_group", destination=False)[0]
    children = cmds.listRelatives(group, children=True) or []
    return [node for node in children if node.endswith("Frame")]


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
    live.tick()
    cmds.move(1.5, 0, -0.75, placement, relative=True)  # the artist's nudge
    cmds.rotate(0, 12, 0, placement, relative=True)
    nudged = where(placement)
    nudge = cmds.getAttr(f"{placement}.translate")[0], cmds.getAttr(f"{placement}.rotateY")
    live.tick()
    assert where(placement) == pytest.approx(nudged)  # nothing moved its lots: it stays put
    _turn_grid(city, 10)
    assert where(placement) == pytest.approx(_turned(nudged, 10))
    assert (
        cmds.getAttr(f"{placement}.translate")[0],
        cmds.getAttr(f"{placement}.rotateY"),
    ) == nudge
    assert_drawn(city, layout(city), hidden=_hidden(city))


def test_two_undos_before_an_update_put_an_asset_back_exactly(city, asset):
    """Council finding 4: the undone nudge used to land in the frame of the undone setting."""
    (placement,) = placements.swap(city, _near_middle(city, [(0, 0)]), asset)
    live.tick()
    start = where(placement)
    cmds.setAttr(f"{placement}.translate", 3, 0, -2)
    live.tick()
    nudged = where(placement)
    _turn_grid(city, 10)
    turned = where(placement)
    cmds.undo()  # the turn
    cmds.undo()  # the nudge
    live.tick()
    assert where(placement) == pytest.approx(start)
    cmds.redo()
    live.tick()
    assert where(placement) == pytest.approx(nudged)
    cmds.redo()
    live.tick()
    assert where(placement) == pytest.approx(turned)


def test_an_unlocked_asset_with_a_moved_pivot_follows_exactly(city, asset):
    (placement,) = placements.swap(city, _near_middle(city, [(0, 0)]), asset)
    live.tick()
    cmds.xform(placement, rotatePivot=(9, 0, 4))
    cmds.setAttr(f"{placement}.rotateY", 40)
    before = where(placement)
    _turn_grid(city, 10)
    assert where(placement) == pytest.approx(_turned(before, 10))


@pytest.mark.parametrize("channel", ["translateX", "rotateY"])
def test_an_asset_with_a_locked_channel_still_follows(city, asset, warnings, channel):
    (placement,) = placements.swap(city, _near_middle(city, [(0, 0)]), asset)
    live.tick()
    cmds.setAttr(f"{placement}.{channel}", lock=True)
    before = where(placement)
    _turn_grid(city, 5)
    assert where(placement) == pytest.approx(_turned(before, 5))
    assert warnings == []


def test_a_lot_frame_cant_be_moved_by_hand(city, asset):
    placements.swap(city, _near_middle(city, [(0, 0)]), asset)
    (frame,) = _frames()
    for attribute in ("translateX", "rotateY", "scaleZ", "shearXY", "rotatePivotX"):
        with pytest.raises(RuntimeError, match="locked"):
            cmds.setAttr(f"{frame}.{attribute}", 3)


def test_frames_survive_save_and_reopen(city, asset, tmp_path):
    (placement,) = placements.swap(city, _near_middle(city, [(0, 0)]), asset)
    cmds.setAttr(f"{placement}.translate", 1, 0, 2)
    live.tick()
    before, path = where(placement), str(tmp_path / "town.ma")
    cmds.file(rename=path)
    cmds.file(save=True, type="mayaAscii")
    cmds.file(new=True, force=True)
    cmds.file(path, open=True, force=True)
    live.tick()
    assert where(placement) == pytest.approx(before)
    _turn_grid(city, 10)
    assert where(placement) == pytest.approx(_turned(before, 10))


def test_a_locked_placement_never_moves_and_unlocking_leaves_it_where_it_is(city, asset):
    (placement,) = _names(placements.swap(city, _near_middle(city, [(0, 0)]), asset))
    live.tick()
    cmds.xform(placement, translation=(2, 1, -3), rotatePivot=(4, 0, 1))
    cmds.setAttr(f"{placement}.rotateY", 15)
    stood = where(placement)
    assert placements.toggle_lock([placement]) is True
    assert where(placement) == pytest.approx(stood)
    assert _frames() == []
    assert cmds.ls(selection=True) == [placement]
    _turn_grid(city, 5)
    assert where(placement) == pytest.approx(stood)
    assert placements.toggle_lock([placement]) is False
    assert len(_frames()) == 1
    live.tick()
    assert where(placement) == pytest.approx(stood)
    assert_drawn(city, layout(city), hidden=_hidden(city))
    _turn_grid(city, 5)  # unlocked again: it follows from where it was left
    assert where(placement) == pytest.approx(_turned(stood, 5))
    for frames in (1, 0, 0, 1):  # undo the turn, the unlock, the first turn, the lock
        cmds.undo()
        live.tick()
        assert len(_frames()) == frames
        assert where(placement) == pytest.approx(stood)


@pytest.mark.parametrize(
    "pin",
    [
        lambda p: cmds.setAttr(f"{p}.translateX", lock=True),
        lambda p: cmds.setKeyframe(p, attribute="rotateY"),
        lambda p: cmds.connectAttr(f"{cmds.spaceLocator()[0]}.translate", f"{p}.translate"),
    ],
    ids=["locked", "animated", "connected"],
)
def test_lock_refuses_an_asset_it_couldnt_keep_in_place(city, asset, pin):
    (placement,) = placements.swap(city, _near_middle(city, [(0, 0)]), asset)
    live.tick()
    pin(placement)
    stood = where(placement)
    with pytest.raises(CityError, match="hall's translate or rotateY is locked, connected or anim"):
        placements.toggle_lock([placement])
    assert where(placement) == stood
    assert cmds.getAttr(f"{placement}.locked") is False


def test_unlock_refuses_an_asset_whose_lots_are_gone(city, asset):
    (placement,) = _names(placements.swap(city, _near_middle(city, [(1, 0)]), asset))
    (lot_id,) = cmds.getAttr(f"{placement}.lotIds")
    placements.toggle_lock([placement])
    cmds.setAttr(f"{city}.lots_per_side", 1)
    live.tick()
    with pytest.raises(CityError, match=f"{placement} can't be unlocked.*{lot_id}"):
        placements.toggle_lock([placement])
    assert cmds.getAttr(f"{placement}.locked") is True


def test_a_free_asset_unlocks_and_locks_where_it_is(city, asset):
    placement = placements.place(city, asset)
    stood = where(placement)
    assert placements.toggle_lock([placement]) is False
    _turn_grid(city, 5)
    assert placements.toggle_lock([placement]) is True
    assert where(placement) == stood
    assert _frames() == []


def test_remove_takes_the_frame_but_not_what_the_artist_put_in_it(city, asset):
    a, b = placements.swap(city, _near_middle(city, [(0, 0), (1, 1)]), asset)
    lamp = cmds.createNode("transform", name="lamp", parent=b.rsplit("|", 1)[0])
    placements.remove([a, b])
    assert cmds.objExists(lamp)
    assert _frames() == ["hall1Frame"]
    cmds.undo()
    assert sorted(placements.find(city)) == sorted([a, b])


def test_lock_unlock_locks_all_unless_all_are_locked_as_one_undo_step(city, asset):
    a, b = _names(placements.swap(city, _near_middle(city, [(0, 0), (1, 1)]), asset))
    locked = lambda: [cmds.getAttr(f"{p}.locked") for p in (a, b)]  # noqa: E731
    placements.toggle_lock([a])
    assert locked() == [True, False]
    shape = cmds.listRelatives(b, allDescendents=True, type="mayaUsdProxyShape", fullPath=True)
    placements.toggle_lock([a] + shape)  # a part of a placement stands for it
    assert locked() == [True, True]
    placements.toggle_lock([a, b])
    assert locked() == [False, False] and len(_frames()) == 2
    cmds.undo()
    assert locked() == [True, True]
    with pytest.raises(CityError, match="select one or more placements to lock or unlock"):
        placements.toggle_lock(_near_middle(city, [(0, 0)]))


@pytest.mark.parametrize("resume", ["lock", "remove", "undo"])
def test_a_lost_lot_stops_the_city_until_its_placement_is_locked_or_removed_or_the_edit_undone(
    city, asset, warnings, resume
):
    keep, lose = made = placements.swap(city, _near_middle(city, [(0, 0), (1, 0)]), asset)
    kept_lot, lost_lot = (cmds.getAttr(f"{p}.lotIds")[0] for p in made)
    live.tick()
    before, stood = layout(city), [where(p) for p in made]
    cmds.setAttr(f"{city}.lots_per_side", 1)  # lots (a, b) = (1, 0) are gone
    live.tick()
    (warning,) = warnings
    named = set(re.findall(r"\w+", warning))  # hall1 isn't hall
    assert {lose.split("|")[-1], lost_lot} <= named
    assert not {keep.split("|")[-1], kept_lot} & named
    assert sorted(placements.find(city)) == sorted(made)  # nothing deleted
    assert [where(p) for p in made] == stood  # unmoved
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


def _take_out_of_its_frame(placement):
    cmds.parent(placement, world=True)


@pytest.mark.parametrize(
    ("break_it", "message"),
    [
        (_delete_streets, "street ground was deleted"),
        (_take_out_of_its_frame, "hall1 isn't under its lot frame"),
    ],
    ids=["deleted streets", "out of its frame"],
)
def test_a_refused_redraw_moves_no_placement_and_no_box(city, asset, warnings, break_it, message):
    made = _names(placements.swap(city, _near_middle(city, [(0, 0), (1, 0)]), asset))
    live.tick()
    stood = [where(p) for p in made]
    boxes = {n: cmds.getAttr(f"{n}.matrix") for n in scene.draw.boxes(city).values()}
    break_it(made[1])  # the first could move, and must not
    for _ in range(3):  # each redraw used to move them further
        _turn_grid(city, 2)
    assert len(warnings) == 1 and message in warnings[0]
    assert sum((where(p) for p in made), ()) == pytest.approx(sum(stood, ()))
    assert {n: cmds.getAttr(f"{n}.matrix") for n in boxes} == boxes


@pytest.mark.parametrize("to", [{"world": True}, {}], ids=["world", "placements group"])
def test_locking_an_asset_taken_out_of_its_frame_lets_the_city_go_on(city, asset, warnings, to):
    (placement,) = _names(placements.swap(city, _near_middle(city, [(0, 0)]), asset))
    live.tick()
    stood = where(placement)
    cmds.parent(placement, *([] if to else ["cityPlacements"]), **to)
    _turn_grid(city, 5)
    assert len(warnings) == 1
    placements.toggle_lock([placement])  # what the warning says to do
    live.tick()
    assert where(placement) == pytest.approx(stood)
    box = next(iter(scene.draw.boxes(city).values()))
    assert cmds.getAttr(f"{box}.rotateY") == pytest.approx(-cmds.getAttr(f"{city}.grid_angle"))


def _editable_layers(placement):
    from mayaUsd import ufe

    (shape,) = cmds.ls(placement, dag=True, type="mayaUsdProxyShape", long=True)
    return [layer for layer in ufe.getStage(shape).GetLayerStack() if layer.permissionToEdit]


def _stop(city, asset):
    """Stops the city on a lost lot: an unlocked swap on lot (1, 0), which lots_per_side 1 drops.
    Returns that placement's name."""
    (lost,) = _names(placements.swap(city, _near_middle(city, [(1, 0)]), asset))
    cmds.setAttr(f"{city}.lots_per_side", 1)
    live.tick()
    return lost


def test_a_stopped_city_reopened_keeps_its_assets_layers_locked(city, asset, tmp_path, warnings):
    lost = _stop(city, asset)
    path = str(tmp_path / "stopped.ma")
    cmds.file(rename=path)
    cmds.file(save=True, type="mayaAscii")
    cmds.file(new=True, force=True)
    cmds.file(path, open=True, force=True)
    live.tick()
    assert any(lost in warning for warning in warnings)  # still stopped
    assert _editable_layers(lost) == []


def test_a_swap_while_the_city_is_stopped_has_its_layers_locked(city, asset, tmp_path, warnings):
    _stop(city, asset)
    unit = 1.0 if cmds.currentUnit(query=True, linear=True) == "m" else 0.01
    tower = usda(tmp_path / "tower.usda", (4.0, 4.0, 20.0), unit)  # a layer of its own
    (made,) = placements.swap(city, _near_middle(city, [(0, 0)]), tower)
    live.tick()
    assert _editable_layers(made) == []
