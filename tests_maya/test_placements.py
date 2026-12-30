"""M7: Swap, place, remove. A placement is a transform holding an asset at true size, scale 1."""

from pathlib import Path

import pytest
from drawn import assert_drawn, layout, usda, where
from maya import cmds

from citylayout.geometry import area_centroid, parse_outline
from citymaya import live, placements, scene
from citymaya.rules import CityError, lot_numbers, lot_rectangle

TOWER = (4.0, 2.0, 10.0)  # width, depth, height in meters


@pytest.fixture(params=["m", "cm"])
def city(request):
    cmds.currentUnit(linear=request.param)
    curve = cmds.circle(normal=(0, 1, 0), radius=150, sections=16, constructionHistory=False)[0]
    city, _ = scene.create_city(curve)
    live.tick()
    return city


@pytest.fixture
def tower(tmp_path):
    """The tower in centimeters, standing on Z, as many DCC exports are."""
    return usda(tmp_path / "tower.usda", [v * 100 for v in TOWER], 0.01, "Z")


def _meters():
    return 1.0 if cmds.currentUnit(query=True, linear=True) == "m" else 100.0


def _tallest(city, count):
    """The lot ids of the `count` tallest boxes, and their box nodes."""
    tallest = sorted(layout(city).boxes, key=lambda b: -b.height)[:count]
    boxes = scene.draw.boxes(city)
    return [b.lot_id for b in tallest], [boxes[b.lot_id] for b in tallest]


def _size(placement):
    """The placement's world bounding box size, set straight at the origin to measure it."""
    placements.toggle_lock([placement])  # out of its turned lot frame
    placement = placement.split("|")[-1]
    cmds.setAttr(f"{placement}.translate", 0, 0, 0)
    cmds.setAttr(f"{placement}.rotateY", 0)
    x0, y0, z0, x1, y1, z1 = cmds.exactWorldBoundingBox(placement)
    return x1 - x0, z1 - z0, y1 - y0


@pytest.mark.parametrize(
    ("size", "meters_per_unit", "up_axis"),
    [([v * 100 for v in TOWER], 0.01, "Z"), (TOWER, 1.0, "Y")],
)
def test_an_asset_comes_in_at_true_size_with_placement_scale_1(
    city, tmp_path, size, meters_per_unit, up_axis
):
    asset = usda(tmp_path / "asset.usda", size, meters_per_unit, up_axis)
    _, (box,) = _tallest(city, 1)
    (placement,) = placements.swap(city, [box], asset)
    assert cmds.getAttr(f"{placement}.scale")[0] == pytest.approx((1, 1, 1))
    assert _size(placement) == pytest.approx([v * _meters() for v in TOWER], rel=1e-4)


def _try(command, *args, **flags):
    try:
        command(*args, **flags)
    except RuntimeError:
        pass  # Maya refuses a locked channel


@pytest.mark.parametrize("make", ["swap", "place"])
def test_a_placement_moves_and_turns_but_never_scales_or_tilts(city, tower, make):
    if make == "swap":
        (placement,) = placements.swap(city, _tallest(city, 1)[1], tower)
    else:
        placement = placements.place(city, tower)
    _try(cmds.scale, 2, 3, 4, placement)
    _try(cmds.rotate, 30, 0, 40, placement)
    for axes in ("XY", "XZ", "YZ"):
        _try(cmds.setAttr, f"{placement}.shear{axes}", 0.5)
    assert cmds.getAttr(f"{placement}.scale")[0] == (1, 1, 1)
    assert cmds.getAttr(f"{placement}.shear")[0] == (0, 0, 0)
    assert (cmds.getAttr(f"{placement}.rotateX"), cmds.getAttr(f"{placement}.rotateZ")) == (0, 0)
    cmds.move(5, 0, 7, placement, absolute=True)
    cmds.setAttr(f"{placement}.rotateY", 25)
    assert where(placement)[:3] == pytest.approx((5, 0, 7), abs=1e-6)
    assert cmds.getAttr(f"{placement}.rotateY") == pytest.approx(25)


def test_the_placements_group_never_moves(city, tower):
    group = cmds.listRelatives(placements.place(city, tower), parent=True, fullPath=True)[0]
    _try(cmds.move, 200, 0, 0, group, relative=True)
    _try(cmds.rotate, 0, 45, 0, group)
    _try(cmds.scale, 2, 2, 2, group)
    identity = [1.0, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1]
    assert cmds.xform(group, query=True, matrix=True, worldSpace=True) == pytest.approx(identity)


def test_swapping_several_boxes_puts_each_asset_on_its_lot_and_hides_the_boxes(city, tower):
    lot_ids, boxes = _tallest(city, 3)
    made = placements.swap(city, boxes, tower)
    live.tick()
    drawn = layout(city)
    by_id = {box.lot_id: box for box in drawn.boxes}
    assert [cmds.getAttr(f"{p}.lotIds") for p in made] == [[i] for i in lot_ids]
    for placement, lot_id in zip(made, lot_ids, strict=True):
        assert Path(cmds.getAttr(f"{placement}.asset")) == Path(tower)
        assert cmds.getAttr(f"{placement}.locked") is False
        x, z = by_id[lot_id].center
        assert where(placement) == pytest.approx((x, 0, z, -drawn.angle))
        assert cmds.getAttr(f"{placement}.translate")[0] == (0, 0, 0)  # its nudge: none yet
    assert sorted(placements.find(city)) == sorted(cmds.ls(made, long=True))
    assert cmds.ls(selection=True, long=True) == cmds.ls(made, long=True)
    assert_drawn(city, drawn, hidden=lot_ids)


def test_remove_brings_the_boxes_back(city, tower):
    lot_ids, boxes = _tallest(city, 2)
    made = placements.swap(city, boxes, tower)
    live.tick()
    shape = cmds.listRelatives(made[0], allDescendents=True, type="mayaUsdProxyShape")[0]
    placements.remove([shape, made[1]])  # a placement's own shape counts as the placement
    live.tick()
    assert placements.find(city) == []
    assert_drawn(city, layout(city))


def test_one_undo_reverses_a_swap_and_redo_brings_it_back(city, tower):
    plain = layout(city)
    lot_ids, boxes = _tallest(city, 2)
    placements.swap(city, boxes, tower)
    live.tick()
    cmds.undo()
    live.tick()
    assert placements.find(city) == []
    assert_drawn(city, plain)
    cmds.redo()
    live.tick()
    assert len(placements.find(city)) == 2
    assert_drawn(city, plain, hidden=lot_ids)


def test_place_adds_a_free_locked_placement_that_hides_no_box(city, tmp_path):
    asset = usda(tmp_path / "1st tower.usda", TOWER, 1 / _meters())  # TOWER in scene units
    placement = placements.place(city, asset)
    live.tick()
    assert placement.split("|")[-1] == "_1st_tower"  # named after the file, made a valid name
    assert cmds.getAttr(f"{placement}.lotIds") in (None, [])
    assert cmds.getAttr(f"{placement}.locked") is True
    x, z = area_centroid(parse_outline(scene.outline(city)))
    assert cmds.getAttr(f"{placement}.translate")[0] == pytest.approx((x, 0, z), abs=1e-6)
    assert cmds.ls(selection=True, long=True) == cmds.ls(placement, long=True)
    assert_drawn(city, layout(city))
    cmds.undo()
    assert placements.find(city) == []


def test_a_locked_lot_placement_hides_the_box_it_stands_over(city, tmp_path):
    lot_ids, boxes = _tallest(city, 1)
    small = usda(tmp_path / "small.usda", TOWER, 1 / _meters())  # TOWER in scene units
    (placement,) = placements.swap(city, boxes, small)
    cmds.setAttr(f"{placement}.locked", True)
    live.tick()
    assert_drawn(city, layout(city), hidden=lot_ids)  # by overlap now, as M10 adds


@pytest.mark.parametrize(
    ("pick", "message"),
    [
        (lambda city: [], "select one or more boxes"),
        (lambda city: [cmds.listConnections(f"{city}.outline")[0]], "select one or more boxes"),
    ],
)
def test_swap_needs_boxes(city, tower, pick, message):
    with pytest.raises(CityError, match=message):
        placements.swap(city, pick(city), tower)
    assert placements.find(city) == []


def test_swap_refuses_a_box_with_no_lot_now(city, tower):
    lot_ids, boxes = _tallest(city, 1)
    cmds.setAttr(f"{city}.block_size", 10000.0)  # a grid too coarse for any lot in the city
    with pytest.raises(CityError, match=lot_ids[0]):
        placements.swap(city, boxes, tower)
    assert placements.find(city) == []


def test_an_unreadable_asset_is_refused_and_adds_nothing(city, tmp_path):
    bad = tmp_path / "broken.usda"
    bad.write_text("not usd")
    _, boxes = _tallest(city, 1)
    for action in (
        lambda: placements.swap(city, boxes, str(bad)),
        lambda: placements.place(city, str(bad)),
    ):
        with pytest.raises(CityError, match="broken.usda"):
            action()
    assert placements.find(city) == []


def test_remove_needs_placements(city):
    with pytest.raises(CityError, match="select one or more placements"):
        placements.remove([cmds.listConnections(f"{city}.outline")[0]])


def test_placements_and_their_hiding_survive_save_and_reopen(city, tower, tmp_path):
    lot_ids, boxes = _tallest(city, 2)
    placements.swap(city, boxes, tower)
    live.tick()  # in Maya the timer hides the boxes long before a save
    path = str(tmp_path / "placed.ma")
    cmds.file(rename=path)
    cmds.file(save=True, type="mayaAscii")
    cmds.file(path, open=True, force=True)
    (city,) = cmds.ls(type="cityLayout")
    live.tick()
    assert sorted(cmds.getAttr(f"{p}.lotIds")[0] for p in placements.find(city)) == sorted(lot_ids)
    assert_drawn(city, layout(city), hidden=lot_ids)


def _block_boxes(city, picks):
    """Box nodes of one block whose lots (a, b) in `picks` all have boxes, and their lot ids."""
    boxes = scene.draw.boxes(city)
    by_numbers = {lot_numbers(b.lot_id): b.lot_id for b in layout(city).boxes}
    for i, j, _, _ in by_numbers:
        ids = [by_numbers.get((i, j, a, b)) for a, b in picks]
        if all(ids):
            return [boxes[lot_id] for lot_id in ids], ids
    raise AssertionError(f"no block with boxes on {picks}")


def test_one_building_over_two_boxes_is_one_asset_centered_between_them(city, tower):
    plain = layout(city)
    boxes, lot_ids = _block_boxes(city, [(0, 0), (1, 0)])
    (placement,) = placements.swap(city, boxes, tower, one_building=True)
    live.tick()
    lots, (x, z), _, _ = lot_rectangle(lot_ids, plain)
    assert sorted(cmds.getAttr(f"{placement}.lotIds")) == sorted(lot_ids) == list(lots)
    assert where(placement) == pytest.approx((x, 0, z, -plain.angle))
    assert cmds.getAttr(f"{placement}.locked") is False
    assert_drawn(city, plain, hidden=lot_ids)
    cmds.undo()
    live.tick()
    assert placements.find(city) == []
    assert_drawn(city, plain)


def test_one_building_over_diagonal_boxes_hides_the_whole_rectangle(city, tower):
    plain = layout(city)
    boxes, picked = _block_boxes(city, [(0, 0), (1, 1)])
    (placement,) = placements.swap(city, boxes, tower, one_building=True)
    live.tick()
    lots = cmds.getAttr(f"{placement}.lotIds")
    assert len(lots) == 4 and set(picked) < set(lots)
    assert_drawn(city, plain, hidden=lots)


def test_one_building_across_a_street_is_refused(city, tower):
    boxes = scene.draw.boxes(city)
    by_numbers = {lot_numbers(b.lot_id): b.lot_id for b in layout(city).boxes}
    (i, j, _, _), left = next(
        (n, i) for n, i in by_numbers.items() if (n[0] + 1, *n[1:]) in by_numbers
    )
    right = by_numbers[(i + 1, j, *lot_numbers(left)[2:])]
    with pytest.raises(CityError, match="street between blocks"):
        placements.swap(city, [boxes[left], boxes[right]], tower, one_building=True)
    assert placements.find(city) == []


def test_one_building_refuses_a_lot_whose_box_is_gone(city, tower):
    before = {box.lot_id for box in layout(city).boxes}
    cmds.setAttr(f"{city}.min_density", 0.0)  # fewer lots are built on
    live.tick()
    now = layout(city)
    empty = min(before & {lot.id for lot in now.lots} - {box.lot_id for box in now.boxes})
    with pytest.raises(CityError, match=f"no box stands on {empty} now"):
        placements.swap(city, [scene.draw.boxes(city)[empty]], tower, one_building=True)
    assert placements.find(city) == []


def test_place_on_a_crossed_outline_is_refused_and_adds_nothing(city, tmp_path):
    asset = usda(tmp_path / "tower.usda", TOWER)
    (curve,) = cmds.listConnections(f"{city}.outline", destination=False)
    cv = f"{curve}.cv[4]"
    x, _, z = cmds.pointPosition(cv, world=True)
    cmds.move(-2 * x, 0, -2 * z, cv, absolute=True, worldSpace=True)
    with pytest.raises(CityError, match="crosses itself"):
        placements.place(city, asset)
    assert placements.find(city) == []
