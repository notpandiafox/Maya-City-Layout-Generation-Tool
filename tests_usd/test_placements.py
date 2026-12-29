"""U4-U5: placements.usda, written from Placement records (USD spec rules 3, 8-13)."""

import dataclasses
import os
from pathlib import Path

import pytest
from pxr import Gf, Sdf, Usd, UsdGeom

from citylayout import Params, generate
from cityusd import Placement, read_placements, write_city, write_layout
from cityusd.stage import ROOT

ASSETS = Path(__file__).resolve().parent / "assets"
CM_ZUP = ASSETS / "tower_cm_zup.usda"
M_YUP = ASSETS / "tower_m_yup.usda"
OUTLINE = [(-120.0, -90.0), (130.0, -80.0), (110.0, 100.0), (-100.0, 95.0)]
PARAMS = Params()
LAYOUT = generate(OUTLINE, ((0.0, 0.0),), PARAMS)
BIGGER = Params(block_size=24.0)
LOT = "lot_1_1_0_0"  # a lot in both layouts


def _lot(layout, lot_id):
    (lot,) = [lot for lot in layout.lots if lot.id == lot_id]
    return lot


def _center(layout, lot_id):
    corners = _lot(layout, lot_id).corners
    return (sum(x for x, _ in corners) / 4, sum(z for _, z in corners) / 4)


def _placement(**changes):
    cx, cz = _center(LAYOUT, LOT)
    nudged = Placement(
        name="tower", asset=str(M_YUP), translate=(cx + 1.0, 0.0, cz + 2.0),
        rotate_y=-LAYOUT.angle + 5.0, lot_ids=(LOT,), locked=False, source="tower1",
    )  # fmt: skip
    return dataclasses.replace(nudged, **changes)


def _open(folder):
    stage = Usd.Stage.Open(str(folder / ROOT))
    assert stage.GetCompositionErrors() == []
    return stage


def _world(stage, path):
    return UsdGeom.XformCache().GetLocalToWorldTransform(stage.GetPrimAtPath(path))


def _expected(placement):
    """Turn about Y, then move: what a record's translate and rotate_y mean."""
    turn = Gf.Matrix4d().SetRotate(Gf.Rotation(Gf.Vec3d(0, 1, 0), placement.rotate_y))
    return turn * Gf.Matrix4d().SetTranslate(Gf.Vec3d(*placement.translate))


def _assert_same(actual, expected):
    for row in range(4):
        assert tuple(actual.GetRow(row)) == pytest.approx(tuple(expected.GetRow(row)), abs=1e-9)


def _reference(folder, path):
    layer = Sdf.Layer.FindOrOpen(str(folder / "placements.usda"))  # kept: specs die with it
    (reference,) = layer.GetPrimAtPath(path).referenceList.prependedItems
    return reference.assetPath


def _bound(stage, path):
    cache = UsdGeom.BBoxCache(Usd.TimeCode.Default(), [UsdGeom.Tokens.default_])
    return cache.ComputeWorldBound(stage.GetPrimAtPath(path)).ComputeAlignedRange()


def test_the_layouts_share_the_lot_and_it_moves():
    assert _center(generate(OUTLINE, ((0.0, 0.0),), BIGGER), LOT) != _center(LAYOUT, LOT)


def test_an_unlocked_placement_hangs_under_its_lot_frame(tmp_path):
    placement = _placement()
    write_city(tmp_path, LAYOUT, PARAMS, (placement,))
    stage = _open(tmp_path)
    _assert_same(_world(stage, f"/City/Lots/{LOT}/tower"), _expected(placement))


def test_locked_and_free_placements_sit_under_placements_in_world_space(tmp_path):
    locked = _placement(name="locked", locked=True)
    free = _placement(name="free", lot_ids=(), translate=(500.0, 0.0, -300.0))
    write_city(tmp_path, LAYOUT, PARAMS, (locked, free))
    stage = _open(tmp_path)
    for placement in (locked, free):
        _assert_same(_world(stage, f"/City/Placements/{placement.name}"), _expected(placement))


def test_regenerating_moves_unlocked_placements_and_never_touches_the_file(tmp_path):
    unlocked, locked = _placement(), _placement(name="locked", locked=True)
    write_city(tmp_path, LAYOUT, PARAMS, (unlocked, locked))
    before = (tmp_path / "placements.usda").read_bytes()
    bigger = generate(OUTLINE, ((0.0, 0.0),), BIGGER)
    write_layout(tmp_path, bigger, BIGGER)
    assert (tmp_path / "placements.usda").read_bytes() == before
    stage = _open(tmp_path)
    (x0, z0), (x1, z1) = _center(LAYOUT, LOT), _center(bigger, LOT)
    moved = (unlocked.translate[0] + x1 - x0, 0.0, unlocked.translate[2] + z1 - z0)
    assert bigger.angle == LAYOUT.angle  # the same outline gives the same grid
    _assert_same(
        _world(stage, f"/City/Lots/{LOT}/tower"),
        _expected(dataclasses.replace(unlocked, translate=moved)),
    )
    _assert_same(_world(stage, "/City/Placements/locked"), _expected(locked))


@pytest.mark.parametrize(
    ("asset", "meters_per_unit", "size"),
    [
        (M_YUP, 1.0, (10, 30, 20)),
        (CM_ZUP, 1.0, (10, 30, 20)),
        (M_YUP, 0.01, (1000, 3000, 2000)),
        (CM_ZUP, 0.01, (1000, 3000, 2000)),
    ],
)
def test_an_asset_comes_in_at_its_true_size_standing_up(tmp_path, asset, meters_per_unit, size):
    placement = _placement(asset=str(asset), locked=True, translate=(4.0, 0.0, 6.0), rotate_y=0.0)
    write_city(tmp_path, LAYOUT, PARAMS, (placement,), meters_per_unit)
    stage = _open(tmp_path)
    bound = _bound(stage, "/City/Placements/tower")
    assert tuple(bound.GetSize()) == pytest.approx(size)
    assert tuple(bound.GetMin()) == pytest.approx((4 - size[0] / 2, 0, 6 - size[2] / 2))


def test_a_placement_references_its_asset_relative_to_the_file_and_is_instanceable(tmp_path):
    write_city(tmp_path / "usd", LAYOUT, PARAMS, (_placement(locked=True),))
    stage = _open(tmp_path / "usd")
    prim = stage.GetPrimAtPath("/City/Placements/tower")
    assert prim.IsInstance()
    assert (
        _reference(tmp_path / "usd", "/City/Placements/tower")
        == "./" + Path(os.path.relpath(M_YUP, tmp_path / "usd")).as_posix()
    )


def test_an_asset_on_another_drive_is_referenced_by_its_full_path(tmp_path, monkeypatch):
    def other_drive(path, start):
        raise ValueError("path is on mount 'D:', start on mount 'C:'")

    monkeypatch.setattr(os.path, "relpath", other_drive)
    write_city(tmp_path, LAYOUT, PARAMS, (_placement(locked=True),))
    assert _reference(tmp_path, "/City/Placements/tower") == M_YUP.as_posix()
    _open(tmp_path)


def test_a_placement_records_its_lots_lock_and_source(tmp_path):
    write_city(
        tmp_path, LAYOUT, PARAMS, (_placement(), _placement(name="free", lot_ids=(), locked=True))
    )
    stage = _open(tmp_path)
    tower = stage.GetPrimAtPath(f"/City/Lots/{LOT}/tower")
    assert list(tower.GetAttribute("city:lotIds").Get()) == [LOT]
    assert tower.GetAttribute("city:locked").Get() is False
    assert tower.GetAttribute("city:source").Get() == "tower1"
    free = stage.GetPrimAtPath("/City/Placements/free")
    assert list(free.GetAttribute("city:lotIds").Get()) == []
    assert free.GetAttribute("city:locked").Get() is True


def test_placement_names_are_made_valid_and_unique(tmp_path):
    names = ("my tower", "my tower", "1st")
    placements = tuple(_placement(name=name, locked=True) for name in names)
    write_city(tmp_path, LAYOUT, PARAMS, placements)
    stage = _open(tmp_path)
    children = stage.GetPrimAtPath("/City/Placements").GetChildren()
    assert [prim.GetName() for prim in children] == ["my_tower", "my_tower_1", "_st"]


def test_the_placements_file_is_the_same_bytes_every_time(tmp_path):
    placements = (_placement(), _placement(name="locked", locked=True))
    for folder in ("a", "b"):
        write_city(tmp_path / folder, LAYOUT, PARAMS, placements)
    assert (tmp_path / "a" / "placements.usda").read_bytes() == (
        tmp_path / "b" / "placements.usda"
    ).read_bytes()


# U5: one building across several lots of a block hangs under a frame for their rectangle.
BLOCK = ("lot_1_1_0_0", "lot_1_1_1_0", "lot_1_1_0_1", "lot_1_1_1_1")  # the whole block, 2 x 2


def _mean(layout, lot_ids):
    centers = [_center(layout, lot_id) for lot_id in lot_ids]
    return (sum(x for x, _ in centers) / len(centers), sum(z for _, z in centers) / len(centers))


def _spanning(lot_ids, nudge=(1.0, 2.0), **changes):
    x, z = _mean(LAYOUT, lot_ids)
    record = _placement(lot_ids=lot_ids, translate=(x + nudge[0], 0.0, z + nudge[1]))
    return dataclasses.replace(record, **changes)


def _frame_position(stage, path):
    return tuple(_world(stage, path).ExtractTranslation())


def test_the_block_is_whole_in_both_layouts():
    bigger = generate(OUTLINE, ((0.0, 0.0),), BIGGER)
    for lot_id in BLOCK:
        _lot(LAYOUT, lot_id), _lot(bigger, lot_id)


def test_a_building_on_two_lots_hangs_centered_between_them(tmp_path):
    pair = ("lot_1_1_1_0", "lot_1_1_0_0")  # in any order: the frame is named sorted
    placement = _spanning(pair)
    write_city(tmp_path, LAYOUT, PARAMS, (placement,))
    stage = _open(tmp_path)
    frame = "/City/Lots/lot_1_1_0_0__lot_1_1_1_0"
    x, z = _mean(LAYOUT, pair)
    assert _frame_position(stage, frame) == pytest.approx((x, 0.0, z))
    _assert_same(_world(stage, f"{frame}/tower"), _expected(placement))


@pytest.mark.parametrize(
    "lot_ids",
    [
        ("lot_1_1_0_0", "lot_1_1_1_1"),  # diagonal: the rectangle takes in the other two
        ("lot_1_1_0_0", "lot_1_1_1_0", "lot_1_1_0_1"),  # an L: the center is the block's
    ],
)
def test_the_frame_sits_at_the_center_of_the_lots_rectangle(tmp_path, lot_ids):
    write_city(tmp_path, LAYOUT, PARAMS, (_spanning(lot_ids),))
    stage = _open(tmp_path)
    first, last = min(lot_ids), max(lot_ids)
    x, z = _mean(LAYOUT, BLOCK)
    assert _frame_position(stage, f"/City/Lots/{first}__{last}") == pytest.approx((x, 0.0, z))


def test_a_building_on_several_lots_follows_them_when_the_layout_changes(tmp_path):
    pair = ("lot_1_1_0_0", "lot_1_1_1_0")
    placement = _spanning(pair)
    write_city(tmp_path, LAYOUT, PARAMS, (placement,))
    before = (tmp_path / "placements.usda").read_bytes()
    bigger = generate(OUTLINE, ((0.0, 0.0),), BIGGER)
    write_layout(tmp_path, bigger, BIGGER, (placement,))
    assert (tmp_path / "placements.usda").read_bytes() == before
    (x0, z0), (x1, z1) = _mean(LAYOUT, pair), _mean(bigger, pair)
    x, _, z = placement.translate
    moved = dataclasses.replace(placement, translate=(x + x1 - x0, 0.0, z + z1 - z0))
    stage = _open(tmp_path)
    _assert_same(_world(stage, "/City/Lots/lot_1_1_0_0__lot_1_1_1_0/tower"), _expected(moved))


def test_rectangle_frames_exist_only_for_unlocked_buildings_and_once_each(tmp_path):
    pair = ("lot_1_1_0_0", "lot_1_1_1_0")
    placements = (
        _spanning(pair),
        _spanning(tuple(reversed(pair)), name="second"),
        _spanning(("lot_1_1_0_1", "lot_1_1_1_1"), name="locked", locked=True),
    )
    write_city(tmp_path, LAYOUT, PARAMS, placements)
    stage = _open(tmp_path)
    rectangles = [p.GetName() for p in stage.GetPrimAtPath("/City/Lots").GetChildren()]
    assert [name for name in rectangles if "__" in name] == ["lot_1_1_0_0__lot_1_1_1_0"]
    frame = stage.GetPrimAtPath("/City/Lots/lot_1_1_0_0__lot_1_1_1_0")
    assert [p.GetName() for p in frame.GetChildren()] == ["tower", "second"]


def test_two_lot_sets_that_would_share_a_frame_name_are_refused(tmp_path):
    """A frame is named after the first and last of its lots, so a diagonal pair and an L
    through the same two corners would hang under one frame, one of them off center."""
    diagonal = _spanning(("lot_1_1_0_0", "lot_1_1_1_1"), name="pair")
    ell = _spanning(("lot_1_1_0_0", "lot_1_1_0_1", "lot_1_1_1_1"), name="ell")
    with pytest.raises(ValueError, match="lot_1_1_0_0__lot_1_1_1_1"):
        write_city(tmp_path, LAYOUT, PARAMS, (diagonal, ell))
    assert list(tmp_path.iterdir()) == []


def test_a_missing_asset_is_named_and_nothing_is_written(tmp_path):
    with pytest.raises(FileNotFoundError, match="gone.usda"):
        write_city(
            tmp_path / "usd", LAYOUT, PARAMS, (_placement(asset=str(tmp_path / "gone.usda")),)
        )
    assert not (tmp_path / "usd").exists()


def test_an_asset_with_no_default_prim_is_refused(tmp_path):
    asset = tmp_path / "loose.usda"
    asset.write_text('#usda 1.0\n\ndef Xform "Tower"\n{\n}\n', encoding="utf-8")
    with pytest.raises(ValueError, match="defaultPrim"):
        write_city(tmp_path / "usd", LAYOUT, PARAMS, (_placement(asset=str(asset)),))
    assert not (tmp_path / "usd").exists()


@pytest.mark.parametrize("locked", [False, True])  # authored only, or measured for hiding too
def test_an_asset_usd_cant_read_is_named_and_nothing_is_written(tmp_path, locked):
    asset = tmp_path / "torn.usda"
    asset.write_text('#usda 1.0\n\ndef Xform "Tower" {{{', encoding="utf-8")  # a cut-off save
    with pytest.raises(ValueError, match="USD can't read .*torn.usda"):
        write_city(tmp_path / "usd", LAYOUT, PARAMS, (_placement(asset=str(asset), locked=locked),))
    assert not (tmp_path / "usd").exists()


# An asset whose defaultPrim is the geometry itself, not an Xform holding it (rule 9).
CORNERS = [(x, y, z) for x in (-5, 5) for y in (0, 30) for z in (-10, 10)]  # 10 x 30 x 20 m
FACES = [0, 1, 3, 2, 4, 6, 7, 5, 0, 4, 5, 1, 2, 3, 7, 6, 0, 2, 6, 4, 1, 5, 7, 3]


def _mesh_asset(path, points=CORNERS, meters_per_unit=1.0, up_axis="Y"):
    stage = Usd.Stage.CreateNew(str(path))
    UsdGeom.SetStageMetersPerUnit(stage, meters_per_unit)
    UsdGeom.SetStageUpAxis(stage, up_axis)
    mesh = UsdGeom.Mesh.Define(stage, "/Tower")
    mesh.CreatePointsAttr(points)
    mesh.CreateFaceVertexCountsAttr([4] * 6)
    mesh.CreateFaceVertexIndicesAttr(FACES)
    stage.SetDefaultPrim(mesh.GetPrim())
    stage.Save()
    return str(path)


def _drawn(stage, path):
    """Types of the geometry a renderer draws at or below path: never a prim that is an instance."""
    prims = Usd.PrimRange(stage.GetPrimAtPath(path), Usd.TraverseInstanceProxies())
    return [p.GetTypeName() for p in prims if p.IsA(UsdGeom.Gprim) and not p.IsInstance()]


@pytest.mark.parametrize(
    ("changes", "parent"),
    [
        ({}, f"/City/Lots/{LOT}"),
        ({"locked": True}, "/City/Placements"),
        ({"lot_ids": ()}, "/City/Placements"),
    ],
    ids=["unlocked", "locked", "free"],
)
def test_an_asset_that_is_a_mesh_itself_is_drawn_and_read_back(tmp_path, changes, parent):
    placement = _placement(asset=_mesh_asset(tmp_path / "mesh.usda"), **changes)
    write_city(tmp_path / "usd", LAYOUT, PARAMS, (placement,))
    stage = _open(tmp_path / "usd")
    assert _drawn(stage, f"{parent}/tower") == ["Mesh"]
    _assert_same(_world(stage, f"{parent}/tower"), _expected(placement))
    (record,) = read_placements(tmp_path / "usd")
    assert record.translate == pytest.approx(placement.translate)
    assert record.rotate_y == pytest.approx(placement.rotate_y)
    same = {"translate": placement.translate, "rotate_y": placement.rotate_y}
    assert dataclasses.replace(record, **same) == placement


def test_a_mesh_asset_in_cm_and_z_up_is_drawn_at_its_true_size_standing_up(tmp_path):
    points = [(x * 100, -z * 100, y * 100) for x, y, z in CORNERS]
    asset = _mesh_asset(tmp_path / "mesh.usda", points, 0.01, "Z")
    placement = _placement(asset=asset, locked=True, translate=(4.0, 0.0, 6.0), rotate_y=0.0)
    write_city(tmp_path / "usd", LAYOUT, PARAMS, (placement,))
    stage = _open(tmp_path / "usd")
    assert _drawn(stage, "/City/Placements/tower") == ["Mesh"]
    bound = _bound(stage, "/City/Placements/tower")
    assert tuple(bound.GetSize()) == pytest.approx((10, 30, 20))
    assert tuple(bound.GetMin()) == pytest.approx((-1, 0, -4))


@pytest.mark.parametrize(
    ("prim", "drawn"),
    [
        ('def Cube "Tower" (instanceable = true)', "Cube"),
        ('def "Tower" (payload = @./mesh.usda@)', "Mesh"),  # its type is known only once loaded
    ],
    ids=["cube", "payload"],
)
def test_other_assets_that_are_geometry_themselves_are_drawn(tmp_path, prim, drawn):
    _mesh_asset(tmp_path / "mesh.usda")
    asset = tmp_path / "asset.usda"
    asset.write_text(f'#usda 1.0\n(defaultPrim = "Tower")\n{prim}\n{{\n}}\n', encoding="utf-8")
    write_city(tmp_path / "usd", LAYOUT, PARAMS, (_placement(asset=str(asset), locked=True),))
    assert _drawn(_open(tmp_path / "usd"), "/City/Placements/tower") == [drawn]
