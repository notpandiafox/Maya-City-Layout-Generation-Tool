"""M6: Map image. An image laid over the city's map grid, top toward -Z, added to the paint."""

import pytest
from drawn import assert_drawn, layout, png
from maya import cmds

from citymaya import live, scene
from citymaya.rules import CityError

WHITE, GREY, BLACK = 255, 128, 0


@pytest.fixture(params=["m", "cm"])
def city(request):
    cmds.currentUnit(linear=request.param)
    curve = cmds.circle(normal=(0, 1, 0), radius=150, sections=16, constructionHistory=False)[0]
    city, _ = scene.create_city(curve)
    live.tick()
    return city


def _load(city, path):
    scene.load_map_image(city, path)
    live.tick()


def test_the_image_lands_top_toward_minus_z_and_left_toward_minus_x(city, tmp_path):
    _load(city, png(tmp_path / "corners.png", [[WHITE, BLACK], [GREY, GREY]]))
    painted = scene.painted_map(city)
    assert painted.origin == pytest.approx((-150.0, -150.0))
    assert painted.cell_size == pytest.approx(20.0 / 4)
    top, bottom = painted.values[0], painted.values[-1]
    assert (top[0], top[-1]) == (1.0, -1.0)
    assert bottom == pytest.approx([128 / 127.5 - 1] * len(bottom))
    assert cmds.getAttr(f"{city}.map_image") == str(tmp_path / "corners.png")
    assert_drawn(city, layout(city))


def test_loading_an_image_redraws_and_one_undo_takes_it_back(city, tmp_path):
    plain = layout(city)
    _load(city, png(tmp_path / "white.png", [[WHITE]]))
    assert sum(b.height for b in layout(city).boxes) > sum(b.height for b in plain.boxes)
    assert_drawn(city, layout(city))
    cmds.undo()
    live.tick()
    assert scene.painted_map(city) is None
    assert_drawn(city, plain)


def test_image_and_paint_add_clamped_on_one_grid(city, tmp_path):
    _load(city, png(tmp_path / "white.png", [[WHITE]]))
    before = scene.painted_map(city)
    cmds.scale(1.2, 1.2, 1.2, cmds.listConnections(f"{city}.outline")[0])  # a new outline
    live.tick()
    ground = scene.paint_ground(city)  # on the image's grid, not the new outline's
    live.tick()
    after = scene.painted_map(city)
    assert (after.origin, after.cell_size, len(after.values[0])) == (
        before.origin,
        before.cell_size,
        len(before.values[0]),
    )
    cmds.polyColorPerVertex(f"{ground}.vtx[0]", rgb=(0, 0, 0))  # -1 + 1
    cmds.polyColorPerVertex(f"{ground}.vtx[1]", rgb=(1, 1, 1))  # +1 + 1, clamped
    live.tick()
    assert scene.painted_map(city).values[0][:3] == (0.0, 1.0, 1.0)
    assert_drawn(city, layout(city))


def test_an_image_loaded_after_the_paint_ground_uses_its_grid(city, tmp_path):
    ground = scene.paint_ground(city)
    live.tick()
    vertices = cmds.polyEvaluate(ground, vertex=True)
    cmds.scale(0.5, 0.5, 0.5, cmds.listConnections(f"{city}.outline")[0])
    _load(city, png(tmp_path / "white.png", [[WHITE]]))
    assert sum(len(row) for row in scene.painted_map(city).values) == vertices


def test_an_unreadable_file_is_refused_and_changes_nothing(city, tmp_path):
    text = tmp_path / "notes.png"
    text.write_text("not an image")
    with pytest.raises(CityError, match="notes.png"):
        scene.load_map_image(city, str(text))
    assert scene.painted_map(city) is None
    assert cmds.getAttr(f"{city}.map_image") is None


def test_a_bad_setting_is_refused(city, tmp_path):
    cmds.setAttr(f"{city}.block_size", 0.0)
    with pytest.raises(CityError, match="block_size"):
        scene.load_map_image(city, png(tmp_path / "white.png", [[WHITE]]))


def test_the_image_stays_in_the_scene_without_its_file(city, tmp_path):
    image = tmp_path / "corners.png"
    _load(city, png(image, [[WHITE, BLACK], [GREY, GREY]]))
    painted = scene.painted_map(city)
    path = str(tmp_path / "imaged.ma")
    cmds.file(rename=path)
    cmds.file(save=True, type="mayaAscii")
    image.unlink()
    cmds.file(path, open=True, force=True)
    (city,) = cmds.ls(type="cityLayout")
    live.tick()
    assert scene.painted_map(city) == painted
    assert_drawn(city, layout(city))


def test_an_image_loaded_again_covers_the_outline_as_it_is_now(city, tmp_path):
    image = png(tmp_path / "white.png", [[WHITE]])
    _load(city, image)
    cmds.scale(3, 3, 3, cmds.listConnections(f"{city}.outline")[0])
    _load(city, image)
    painted = scene.painted_map(city)
    assert painted.origin == pytest.approx((-450.0, -450.0))
    assert_drawn(city, layout(city))
