"""M4: live update. Each kind of edit redraws the city with no call to the tool.

Maya runs live.tick on a timer, also during a drag (checked in the GUI with a real mouse drag).
Without a GUI Maya runs no timers, so these tests call tick() where the timer would.
"""

import pytest
from drawn import assert_drawn, grid_angle, layout
from maya import cmds

from citylayout import Params
from citymaya import draw, live, scene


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


def _center(city):
    return cmds.listConnections(f"{city}.centers", destination=False)[0]


def test_dragging_a_center_redraws_the_city_at_every_step(city):
    for x in (20, 45, 70):
        cmds.move(x, 0, -x / 2, _center(city), absolute=True)
        live.tick()
        assert_drawn(city, layout(city))
    assert scene.centers(city)[0] == pytest.approx((70.0, -35.0))


def test_editing_the_curve_redraws_the_city(city):
    for step in (1, 2):
        cv = f"{cmds.listConnections(f'{city}.outline', destination=False)[0]}.cv[{step}]"
        x, _, z = cmds.pointPosition(cv, world=True)
        cmds.move(1.4 * x, 0, 1.4 * z, cv, absolute=True, worldSpace=True)
        live.tick()
        assert_drawn(city, layout(city))


def test_changing_a_setting_redraws_the_city(city):
    cmds.setAttr(f"{city}.seed", 9)
    live.tick()
    assert_drawn(city, layout(city, Params(seed=9)))
    cmds.setAttr(f"{city}.block_size", 30.0)
    live.tick()
    assert_drawn(city, layout(city, Params(seed=9, block_size=30.0)))


def test_a_tick_with_nothing_changed_draws_nothing(city, monkeypatch):
    calls = []
    monkeypatch.setattr(scene, "redraw", calls.append)
    live.tick()
    assert calls == []


def test_bad_input_warns_once_keeps_the_city_and_recovers(city, warnings):
    good = layout(city)
    cmds.setAttr(f"{city}.block_size", -5.0)
    live.tick()
    cmds.move(30, 0, 0, _center(city), absolute=True)  # the input stays bad: no second warning
    live.tick()
    assert len(warnings) == 1 and "block_size" in warnings[0]
    assert_drawn(city, good)
    cmds.setAttr(f"{city}.block_size", 20.0)
    live.tick()
    assert_drawn(city, layout(city))
    cmds.setAttr(f"{city}.block_size", -5.0)  # bad again after a good city: warns again
    live.tick()
    assert len(warnings) == 2


def test_undoing_refit_grid_redraws_the_old_grid(city):
    cv = f"{cmds.listConnections(f'{city}.outline', destination=False)[0]}.cv[2]"
    x, _, z = cmds.pointPosition(cv, world=True)
    cmds.move(1.3 * x, 0, 1.3 * z, cv, absolute=True, worldSpace=True)
    live.tick()
    before = grid_angle(city)
    scene.refit_grid(city)
    live.tick()
    cmds.undo()
    live.tick()
    assert grid_angle(city) == before
    assert_drawn(city, layout(city))


def test_a_reopened_city_still_updates(city, tmp_path):
    path = str(tmp_path / "city.ma")
    cmds.file(rename=path)
    cmds.file(save=True, type="mayaAscii")
    cmds.file(new=True, force=True)
    cmds.file(path, open=True, force=True)
    (city,) = cmds.ls(type="cityLayout")
    live.tick()
    cmds.move(-50, 0, 20, _center(city), absolute=True)
    live.tick()
    assert_drawn(city, layout(city))


def test_opening_a_city_doesnt_mark_the_scene_as_changed(city, tmp_path):
    path = str(tmp_path / "city.ma")
    cmds.file(rename=path)
    cmds.file(save=True, type="mayaAscii")
    cmds.file(new=True, force=True)
    cmds.file(path, open=True, force=True)
    live.tick()
    assert not cmds.file(query=True, modified=True)  # or Maya asks to save on closing
    (city,) = cmds.ls(type="cityLayout")
    cmds.setAttr(f"{city}.block_size", 25)
    live.tick()
    assert cmds.file(query=True, modified=True)


def test_a_city_brought_back_by_redo_or_undo_still_updates(city):
    curve = cmds.listConnections(f"{city}.outline", destination=False)[0]
    cmds.delete(city)
    live.tick()  # a deleted city is skipped
    cmds.undo()
    live.tick()
    cmds.move(35, 0, 35, _center(city), absolute=True)
    live.tick()
    assert_drawn(city, layout(city))
    assert draw.boxes(city)
    assert cmds.objExists(curve)


def test_a_deleted_center_stops_pulling_and_undoing_the_delete_brings_it_back(city):
    alone = layout(city)
    center = scene.add_center(city)
    cmds.move(100, 0, 0, center, absolute=True)
    live.tick()
    pulled = layout(city)
    assert pulled != alone
    cmds.delete(center)
    live.tick()
    assert_drawn(city, alone)
    cmds.undo()
    live.tick()
    assert_drawn(city, pulled)


def test_an_unexpected_error_is_one_warning_naming_the_city(city, warnings, monkeypatch):
    def broken(_):
        raise RuntimeError("Maya said no")

    monkeypatch.setattr(scene, "redraw", broken)
    for seed in (5, 6):
        cmds.setAttr(f"{city}.seed", seed)
        live.tick()
    assert warnings == [f"{city}: the update failed (RuntimeError: Maya said no)"]


@pytest.fixture
def clock(monkeypatch):
    """Live update's clock, moved by hand: [seconds]."""
    now = [1000.0]
    monkeypatch.setattr(live, "_clock", lambda: now[0])
    return now


def test_a_city_stopped_by_a_box_redraws_once_the_box_is_freed(city, warnings, clock):
    box = sorted(draw.boxes(city).values())[-1]
    cmds.setAttr(f"{box}.visibility", lock=True)
    before = layout(city)
    cmds.setAttr(f"{city}.block_size", 30.0)
    live.tick()
    assert len(warnings) == 1 and "visibility is locked" in warnings[0]
    cmds.setAttr(f"{box}.visibility", lock=False)  # dirties nothing on the city
    clock[0] += 0.5
    live.tick()
    assert_drawn(city, before)  # not yet: once a second
    clock[0] += 0.6
    live.tick()
    assert_drawn(city, layout(city))
    assert len(warnings) == 1


def test_a_city_stopped_by_a_box_warns_once_while_it_retries(city, warnings, clock):
    box = sorted(draw.boxes(city).values())[-1]
    cmds.setAttr(f"{box}.visibility", lock=True)
    cmds.setAttr(f"{city}.block_size", 30.0)
    for _ in range(3):
        live.tick()
        clock[0] += 1.1
    assert len(warnings) == 1
