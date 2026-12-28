"""M16: the city's own nodes are the ones linked to it. Copied assets join, copied boxes don't."""

import pytest
from drawn import assert_drawn, layout, usda, where
from maya import cmds

from citylayout.footprint import covered
from citymaya import draw, export, live, placed, placements, scene
from citymaya.rules import CityError


@pytest.fixture(params=["m", "cm"])
def city(request):
    cmds.currentUnit(linear=request.param)
    curve = cmds.circle(normal=(0, 1, 0), radius=150, sections=16, constructionHistory=False)[0]
    city, _ = scene.create_city(curve)
    live.tick()
    return city


@pytest.fixture
def warnings(monkeypatch):
    shown = []
    monkeypatch.setattr(cmds, "warning", shown.append)
    return shown


@pytest.fixture
def tower(tmp_path):
    size = 1 if cmds.currentUnit(query=True, linear=True) == "m" else 0.01
    return usda(tmp_path / "tower.usda", (4.0, 2.0, 10.0), size)


def _tallest(city, count):
    boxes = sorted(layout(city).boxes, key=lambda b: -b.height)[:count]
    return [(box, draw.boxes(city)[box.lot_id]) for box in boxes]


@pytest.fixture
def swapped(city, tower):
    """An unlocked tower on the tallest box's lot, nudged by the artist."""
    (placement,) = placements.swap(city, [_tallest(city, 1)[0][1]], tower)
    cmds.move(1, 0, 2, placement, relative=True, objectSpace=True)
    live.tick()
    return placement


def _duplicate(node, **flags):
    return cmds.ls(cmds.duplicate(node, **flags)[0], long=True)[0]


def _onto(placement, box):
    """Drags a placement over a box, as the artist does: in the world."""
    x, z = box.center
    cmds.move(x, 0, z, placement, absolute=True, worldSpace=True)


def _turn_grid(city):
    cmds.setAttr(f"{city}.grid_angle", cmds.getAttr(f"{city}.grid_angle") + 20)
    live.tick()


def _hidden(city):
    """The lots whose boxes the placements should hide, by their own footprints."""
    drawn, hidden = layout(city), set()
    for p in placed.read(city):
        on_lots = p.lot_ids and not p.locked
        hidden.update(p.lot_ids if on_lots else covered(p.corners, drawn.boxes))
    return hidden


# --- Remove and Lock


@pytest.mark.parametrize("action", [placements.remove, placements.toggle_lock])
def test_a_box_under_a_group_with_an_asset_attribute_is_no_placement(city, swapped, action):
    outer = cmds.group("cityBoxes", name="props")
    cmds.addAttr(outer, longName="asset", dataType="string")
    box = draw.boxes(city)[layout(city).boxes[0].lot_id]
    with pytest.raises(CityError, match="select one or more placements"):
        action([box])
    assert cmds.objExists(outer) and cmds.objExists(box) and cmds.objExists(swapped)


@pytest.mark.parametrize("action", [placements.remove, placements.toggle_lock])
def test_nothing_selected_changes_no_placement(city, swapped, action):
    with pytest.raises(CityError, match="select one or more placements"):
        action([])
    assert placements.find(city) == [swapped]


# --- boxes


def _needs_new_boxes(city):
    cmds.setAttr(f"{city}.min_density", 1.0)
    cmds.setAttr(f"{city}.block_size", 16)


def test_a_stray_child_of_the_boxes_group_never_becomes_a_box(city, warnings):
    stray = cmds.polySphere(name="stray", constructionHistory=False)[0]
    stray = cmds.parent(stray, "cityBoxes")[0]
    cmds.reorder(stray, front=True)  # ahead of the cube, which was found by its place
    known = set(draw.boxes(city))
    _needs_new_boxes(city)
    live.tick()
    assert set(draw.boxes(city)) > known
    assert_drawn(city, layout(city))
    assert stray not in [node.split("|")[-1] for node in draw.boxes(city).values()]
    assert warnings == []


@pytest.mark.parametrize("copy", [cmds.duplicate, cmds.instance])
def test_a_copied_box_is_ignored_with_a_warning_and_the_original_still_updates(
    city, warnings, copy
):
    (box, original), *_ = _tallest(city, 1)
    copied = cmds.rename(copy(original)[0], "mine")
    cmds.move(500, 0, 500, copied, absolute=True)
    stood = where(copied)
    _turn_grid(city)
    assert draw.boxes(city)[box.lot_id] == original
    assert_drawn(city, layout(city))
    assert where(copied) == stood
    assert len(warnings) == 1 and "mine" in warnings[0] and "copied box" in warnings[0]
    cmds.delete(copied)
    _turn_grid(city)
    assert len(warnings) == 1
    with pytest.raises(CityError, match="select one or more boxes"):
        placements.selected_lots(city, [cmds.duplicate(original)[0]])


# --- copied assets


def test_a_copied_asset_joins_at_once_as_a_locked_free_placement(city, swapped):
    copy = _duplicate(swapped)
    live.tick()  # no other edit
    assert placements.find(city) == [swapped, copy]
    assert cmds.getAttr(f"{copy}.locked") is True
    assert not cmds.getAttr(f"{copy}.lotIds")
    assert cmds.getAttr(f"{swapped}.locked") is False
    assert where(copy) == where(swapped)
    assert cmds.getAttr(f"{copy}.translate") == cmds.getAttr(f"{swapped}.translate")


def test_a_copied_asset_hides_the_boxes_under_it_and_is_exported(city, swapped):
    copy = _duplicate(swapped)
    live.tick()
    box = _tallest(city, 5)[-1][0]
    _onto(copy, box)
    live.tick()
    own = cmds.getAttr(f"{swapped}.lotIds")[0]
    assert _hidden(city) >= {own, box.lot_id}
    assert_drawn(city, layout(city), hidden=_hidden(city))
    cmds.loadPlugin("mayaUsdPlugin", quiet=True)
    record = next(r for r in export._records(city) if r.source == copy)
    assert (record.locked, record.lot_ids) == (True, ())
    assert (record.translate[0], record.translate[2]) == pytest.approx(box.center)


def test_a_copy_stays_when_the_grid_turns_and_the_original_follows(city, swapped):
    copy = _duplicate(swapped)
    _turn_grid(city)
    before = where(copy)
    original = where(swapped)
    _turn_grid(city)
    assert where(copy) == pytest.approx(before, abs=1e-9)
    assert where(swapped) != pytest.approx(original, abs=0.1)


def test_a_copy_made_in_the_same_moment_as_an_edit_stays_where_it_was_put(city, swapped):
    stood = where(swapped)
    copy = _duplicate(swapped)
    _turn_grid(city)  # the city sees the copy and the turn in one update
    assert where(copy) == pytest.approx(stood, abs=1e-9)
    assert where(swapped) != pytest.approx(stood, abs=0.1)


def test_undo_and_redo_around_a_copy_are_exact(city, swapped):
    before = where(swapped)
    copy = _duplicate(swapped)
    live.tick()
    cmds.move(7, 0, -5, copy, relative=True, worldSpace=True)
    live.tick()
    moved = where(copy)
    cmds.undo()
    live.tick()
    assert where(copy) == before
    cmds.undo()
    live.tick()
    assert not cmds.objExists(copy)
    assert placements.find(city) == [swapped]
    assert len(placed.read(city)) == 1
    assert_drawn(city, layout(city), hidden=_hidden(city))
    cmds.redo()
    cmds.redo()
    live.tick()
    assert where(copy) == moved
    assert placements.find(city) == [swapped, copy]
    assert_drawn(city, layout(city), hidden=_hidden(city))


def test_undoing_a_copy_shows_the_boxes_it_hid_again(city, swapped):
    copy = _duplicate(swapped)
    _onto(copy, _tallest(city, 5)[-1][0])
    live.tick()
    assert len(_hidden(city)) > 1
    cmds.undo()  # both before the next update
    cmds.undo()
    live.tick()
    assert_drawn(city, layout(city), hidden=cmds.getAttr(f"{swapped}.lotIds"))


@pytest.mark.parametrize("between", [live.tick, lambda: None], ids=["update", "no update"])
def test_copying_again_after_undoing_a_copy_works(city, swapped, between):
    for _ in range(4):  # Maya crashed here, or at the next new scene, on a link left behind
        _duplicate(swapped)
        live.tick()
        cmds.undo()
        between()
    copy = _duplicate(swapped)  # drops the undone copies for good
    live.tick()
    assert placements.find(city) == [swapped, copy]
    cmds.delete(copy)
    live.tick()
    cmds.undo()
    live.tick()
    assert placements.find(city) == [swapped, copy]


def _new_city():
    curve = cmds.circle(normal=(0, 1, 0), radius=150, sections=16, constructionHistory=False)[0]
    return curve


def test_a_new_city_leaves_a_deleted_citys_asset_as_it_was_and_names_it(city, swapped):
    kept = [cmds.getAttr(f"{swapped}.{name}") for name in ("lotIds", "locked")]
    stood = where(swapped)
    cmds.delete(city)
    new, _ = scene.create_city(_new_city())
    live.tick()
    name = swapped.split("|")[-1]
    assert f"{name} belongs to no city: undo the city's delete, or delete it" in scene.redraw(new)
    assert placements.find(new) == []
    assert [cmds.getAttr(f"{swapped}.{name}") for name in ("lotIds", "locked")] == kept
    assert where(swapped) == stood
    assert_drawn(new, layout(new))  # it hides nothing of the new city's


def test_undo_gives_a_deleted_citys_asset_back_exactly(city, swapped):
    kept = [cmds.getAttr(f"{swapped}.{name}") for name in ("lotIds", "locked")]
    cmds.delete(city)
    scene.create_city(_new_city())
    live.tick()
    cmds.undo()  # Create city
    cmds.undo()  # the circle
    cmds.undo()  # the delete
    live.tick()
    assert placements.find(city) == [swapped]
    assert [cmds.getAttr(f"{swapped}.{name}") for name in ("lotIds", "locked")] == kept


def test_a_new_city_takes_in_an_asset_made_before_ids_and_undo_lets_it_go(city, swapped):
    cmds.deleteAttr(f"{swapped}.placementId")  # as Swap made it before M20
    stood = where(swapped)
    cmds.delete(city)
    curve = _new_city()
    for _ in range(3):
        new, _ = scene.create_city(curve)
        live.tick()
        assert placements.find(new) == [swapped]
        assert cmds.getAttr(f"{swapped}.locked") is True
        assert_drawn(new, layout(new), hidden=_hidden(new))
        cmds.undo()
        live.tick()
        assert not cmds.ls(type="cityLayout")
        assert not cmds.listConnections(f"{swapped}.locked", source=False)
    assert where(swapped) == stood


def _odd_pivot(placement):
    offset = [1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, 0, 300, 0, -200, 1]
    cmds.setAttr(f"{placement}.offsetParentMatrix", offset, type="matrix")


@pytest.mark.parametrize(
    "prepare",
    [
        lambda p: cmds.setAttr(f"{p}.translate", lock=True),
        lambda p: cmds.setAttr(f"{p}.rotateY", 33),
        _odd_pivot,
    ],
    ids=["locked", "turned", "offset"],
)
def test_a_copy_joins_exactly_where_it_stands(city, swapped, prepare):
    prepare(swapped)
    live.tick()
    copy = _duplicate(swapped)
    stood = where(copy)
    live.tick()
    _turn_grid(city)
    assert where(copy) == pytest.approx(stood, abs=1e-9)
    again = _duplicate(copy)  # a copy of a copy
    live.tick()
    _turn_grid(city)
    assert where(again) == pytest.approx(stood, abs=1e-9)
    assert len(placements.find(city)) == 3


@pytest.mark.parametrize("flags", [{"inputConnections": True}, {"upstreamNodes": True}])
def test_a_copy_made_with_its_inputs_joins_too(city, swapped, flags):
    stood = where(swapped)
    copy = _duplicate(swapped, **flags)
    _turn_grid(city)
    assert set(placements.find(city)) == {swapped, copy}
    assert where(copy) == pytest.approx(stood, abs=1e-9)


def test_a_copied_frame_or_group_brings_its_placement(city, swapped):
    cmds.duplicate(cmds.listRelatives(swapped, parent=True, fullPath=True)[0])
    live.tick()
    assert len(placements.find(city)) == 2
    cmds.duplicate("cityPlacements")
    live.tick()
    assert len(placements.find(city)) == 4
    stands = placed.read(city)
    assert [p.locked for p in stands] == [False, True, True, True]
    assert all(p.translate == stands[0].translate for p in stands)


def test_removing_the_original_leaves_its_copy(city, swapped):
    copy = _duplicate(swapped)
    live.tick()
    stood = where(copy)
    placements.remove([swapped])
    live.tick()
    assert placements.find(city) == [copy]
    assert where(copy) == stood
    placements.remove([copy])
    live.tick()
    assert placements.find(city) == []
    assert_drawn(city, layout(city))


def test_a_copy_stays_joined_after_save_and_reopen(city, swapped, tmp_path):
    copy = _duplicate(swapped)
    live.tick()
    stood = where(copy)
    cmds.file(rename=str(tmp_path / "copies.ma"))
    cmds.file(save=True, type="mayaAscii")
    cmds.file(str(tmp_path / "copies.ma"), open=True, force=True)
    live.tick()
    assert placements.find(city) == [swapped, copy]
    _turn_grid(city)
    assert where(copy) == pytest.approx(stood, abs=1e-9)


def test_a_refused_redraw_joins_no_copy(city, swapped, warnings):
    copy = _duplicate(swapped)
    size = cmds.getAttr(f"{city}.block_size")
    cmds.setAttr(f"{city}.block_size", -1)
    live.tick()
    assert "block_size" in warnings[-1]
    assert placements.find(city) == [swapped]
    assert cmds.getAttr(f"{copy}.locked") is False
    cmds.setAttr(f"{city}.block_size", size)
    live.tick()
    assert placements.find(city) == [swapped, copy]


def test_a_tilted_copy_stops_the_city_by_name(city, swapped, warnings):
    copy = _duplicate(swapped)
    cmds.setAttr(f"{copy}.rotateAxisX", 20)
    live.tick()
    assert copy.split("|")[-1] in warnings[-1] and "tilted" in warnings[-1]


@pytest.mark.parametrize("attribute", ["inheritsTransform", "offsetParentMatrix", "lotIds"])
def test_a_copy_that_cant_join_stops_the_city_by_name_and_writes_nothing(
    city, swapped, warnings, attribute
):
    cmds.setAttr(f"{swapped}.{attribute}", lock=True)
    copy = _duplicate(swapped)  # keeps the lock
    stood, lot_ids = where(swapped), cmds.getAttr(f"{copy}.lotIds")
    _turn_grid(city)
    name = copy.split("|")[-1]
    assert f"{name} can't join the city: its {attribute} is locked or connected" in warnings[-1]
    assert "update failed" not in warnings[-1]
    assert placements.find(city) == [swapped]
    assert cmds.getAttr(f"{copy}.lotIds") == lot_ids
    assert where(swapped) == stood
    cmds.setAttr(f"{copy}.{attribute}", lock=False)
    scene.redraw(city)
    assert placements.find(city) == [swapped, copy]


def test_a_copy_in_a_namespace_joins(city, swapped):
    copy = _duplicate(swapped)
    cmds.namespace(add="other")
    copy = cmds.ls(cmds.rename(copy, "other:towerCopy"), long=True)[0]
    live.tick()
    assert placements.find(city) == [swapped, copy]


@pytest.fixture
def nested(city, swapped, tower):
    """A free placement the artist parented under an unlocked one."""
    inner = placements.place(city, tower)
    inner = cmds.ls(cmds.parent(inner, swapped), long=True)[0]
    live.tick()
    return inner


def test_remove_on_a_placement_inside_another_deletes_only_it(city, swapped, nested):
    placements.remove([nested])
    assert placements.find(city) == [swapped]


def test_lock_on_a_placement_inside_another_changes_only_it(city, swapped, nested):
    assert placements.toggle_lock([nested]) is False  # it was locked: free placements are
    assert cmds.getAttr(f"{nested}.locked") is False
    assert cmds.getAttr(f"{swapped}.locked") is False
    assert placements.find(city) == [swapped, nested]


def test_lock_on_both_follows_the_inner_one_as_the_outer_one_moves(city, swapped, nested):
    assert placements.toggle_lock([swapped, nested]) is True
    for path in placements.find(city):
        assert cmds.getAttr(f"{path}.locked") is True
    assert sorted(p.split("|")[-1] for p in cmds.ls(selection=True)) == ["tower", "tower1"]


def test_selecting_inside_a_placements_own_nodes_acts_on_it(city, swapped):
    (units,) = cmds.listRelatives(swapped, children=True, type="transform", fullPath=True)
    placements.remove([units])
    assert placements.find(city) == []
