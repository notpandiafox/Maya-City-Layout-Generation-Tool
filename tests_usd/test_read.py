"""U6: reading placements back, the lost-lot check, and hiding boxes (USD spec rules 5, 16, 17)."""

import dataclasses
import os

import pytest
from pxr import Sdf, Usd, UsdGeom
from test_placements import CM_ZUP, LAYOUT, LOT, PARAMS, _placement, _spanning

from cityusd import LostLot, read_placements, write_city, write_layout
from cityusd.layout import box_id

PAIR = ("lot_1_1_0_0", "lot_1_1_1_0")
PLACEMENTS = (
    _placement(),  # unlocked, on one lot
    _spanning(PAIR, name="wide"),  # unlocked, across two lots
    _placement(name="locked", locked=True, asset=str(CM_ZUP)),
    _placement(name="free", lot_ids=(), translate=(400.0, 1.5, -250.0), rotate_y=-170.0),
)


def _without(layout, *lot_ids):
    return dataclasses.replace(
        layout, lots=tuple(lot for lot in layout.lots if lot.id not in lot_ids)
    )


def _same(read, written):
    assert len(read) == len(written)
    for a, b in zip(
        sorted(read, key=lambda p: p.name), sorted(written, key=lambda p: p.name), strict=True
    ):
        assert os.path.normcase(a.asset) == os.path.normcase(os.path.normpath(b.asset))
        assert a.translate == pytest.approx(b.translate, abs=1e-9)
        assert a.rotate_y == pytest.approx(b.rotate_y, abs=1e-9)
        assert (a.name, a.lot_ids, a.locked, a.source) == (b.name, b.lot_ids, b.locked, b.source)


def _invisible(folder):
    stage = Usd.Stage.Open(str(folder / "city.usda"))
    boxes = UsdGeom.PointInstancer(stage.GetPrimAtPath("/City/Layout/Boxes"))
    return list(boxes.GetInvisibleIdsAttr().Get())


def test_placements_read_back_as_they_were_written(tmp_path):
    write_city(tmp_path / "usd", LAYOUT, PARAMS, PLACEMENTS)
    _same(read_placements(tmp_path / "usd"), PLACEMENTS)


def test_a_city_with_no_placements_reads_back_none(tmp_path):
    write_city(tmp_path, LAYOUT, PARAMS)
    assert read_placements(tmp_path) == ()


def test_boxes_under_unlocked_lot_placements_are_hidden(tmp_path):
    write_city(tmp_path, LAYOUT, PARAMS, PLACEMENTS)
    # LOT is one of PAIR; both have boxes. The locked one stands over PAIR too, and the free one
    # is out of town (test_hiding has overlap on its own).
    assert {LOT, *PAIR} <= {box.lot_id for box in LAYOUT.boxes}
    assert _invisible(tmp_path) == sorted(box_id(lot_id) for lot_id in PAIR)


def test_a_regenerate_hides_the_same_boxes_from_the_placements_it_reads(tmp_path):
    write_city(tmp_path, LAYOUT, PARAMS, PLACEMENTS)
    before = _invisible(tmp_path)
    write_layout(tmp_path, LAYOUT, PARAMS, read_placements(tmp_path))
    assert _invisible(tmp_path) == before


def test_a_regenerate_that_loses_a_lot_raises_and_writes_nothing(tmp_path):
    write_city(tmp_path, LAYOUT, PARAMS, PLACEMENTS)
    files = {path.name: path.read_bytes() for path in tmp_path.iterdir()}
    with pytest.raises(LostLot) as lost:
        write_layout(tmp_path, _without(LAYOUT, "lot_1_1_1_0"), PARAMS, read_placements(tmp_path))
    # Only the wide building lost a lot: the single tower's lot is still there.
    assert lost.value.lost == (("wide", ("lot_1_1_1_0",)),)
    assert "wide" in str(lost.value) and "lot_1_1_1_0" in str(lost.value)
    assert "tower" not in str(lost.value)
    assert {path.name: path.read_bytes() for path in tmp_path.iterdir()} == files


def test_every_placement_that_lost_lots_is_named(tmp_path):
    with pytest.raises(LostLot) as lost:
        write_city(tmp_path, _without(LAYOUT, *PAIR), PARAMS, PLACEMENTS)
    assert lost.value.lost == (("tower", (LOT,)), ("wide", PAIR))
    assert list(tmp_path.iterdir()) == []


def test_locked_and_free_placements_never_lose_a_lot(tmp_path):
    locked = _placement(name="locked", locked=True)
    write_city(tmp_path, _without(LAYOUT, LOT), PARAMS, (locked, PLACEMENTS[3]))
    _same(read_placements(tmp_path), (locked, PLACEMENTS[3]))


def test_placements_read_back_without_city_usda(tmp_path):
    write_city(tmp_path, LAYOUT, PARAMS, PLACEMENTS)
    (tmp_path / "city.usda").unlink()
    _same(read_placements(tmp_path), PLACEMENTS)


def test_a_regenerate_writes_city_usda_only_when_missing(tmp_path):
    write_city(tmp_path, LAYOUT, PARAMS)
    root = tmp_path / "city.usda"
    written = root.read_bytes()
    root.write_bytes(written + b"\n")
    write_layout(tmp_path, LAYOUT, PARAMS)
    assert root.read_bytes() == written + b"\n"
    root.unlink()
    write_layout(tmp_path, LAYOUT, PARAMS)
    assert root.read_bytes() == written


@pytest.mark.parametrize("name", ["placements.usda", "layout.usda"])
def test_reading_a_folder_missing_a_layer_names_it(tmp_path, name):
    write_city(tmp_path, LAYOUT, PARAMS, PLACEMENTS)
    (tmp_path / name).unlink()
    with pytest.raises(FileNotFoundError, match=name):
        read_placements(tmp_path)


def _edit_tower(folder, change):
    """Hand-edit the tower's prim in placements.usda, as an artist might."""
    layer = Sdf.Layer.FindOrOpen(str(folder / "placements.usda"))
    change(layer.GetPrimAtPath(f"/City/Lots/{LOT}/tower"))
    layer.Save()


def _second_reference(spec):
    spec.referenceList.Prepend(Sdf.Reference("./other.usda"))


def _no_lot_ids(spec):
    spec.RemoveProperty(spec.attributes["city:lotIds"])


@pytest.mark.parametrize("change", [_second_reference, _no_lot_ids])
def test_a_hand_edited_placement_that_cant_be_read_is_named(tmp_path, change):
    write_city(tmp_path, LAYOUT, PARAMS, PLACEMENTS)
    _edit_tower(tmp_path, change)
    with pytest.raises(ValueError, match=f"/City/Lots/{LOT}/tower"):
        read_placements(tmp_path)


def test_a_regenerate_in_another_unit_than_the_export_writes_nothing(tmp_path):
    write_city(tmp_path, LAYOUT, PARAMS, PLACEMENTS, meters_per_unit=0.01)
    files = {path.name: path.read_bytes() for path in tmp_path.iterdir()}
    with pytest.raises(ValueError, match="unit"):
        write_layout(tmp_path, LAYOUT, PARAMS, read_placements(tmp_path), meters_per_unit=1.0)
    assert {path.name: path.read_bytes() for path in tmp_path.iterdir()} == files


def test_a_regenerate_of_a_folder_never_exported_writes_nothing(tmp_path):
    with pytest.raises(FileNotFoundError, match="placements.usda"):
        write_layout(tmp_path, LAYOUT, PARAMS)
    assert list(tmp_path.iterdir()) == []


def test_placements_only_add_to_frames_the_layout_defines(tmp_path):
    """USD spec rule 8: the frames in placements.usda are `over`, so a placement whose frame
    is gone isn't drawn at its offset as if that were a world position."""
    write_city(tmp_path, LAYOUT, PARAMS, PLACEMENTS)
    layer = Sdf.Layer.FindOrOpen(str(tmp_path / "placements.usda"))
    for path in ("/City/Lots", f"/City/Lots/{LOT}", "/City/Lots/lot_1_1_0_0__lot_1_1_1_0"):
        assert layer.GetPrimAtPath(path).specifier == Sdf.SpecifierOver
    alone = Usd.Stage.Open(layer)
    assert [prim.GetName() for prim in alone.Traverse()] == ["City", "Placements", "locked", "free"]


def test_a_regenerate_puts_back_a_frame_the_layout_lost(tmp_path):
    write_city(tmp_path, LAYOUT, PARAMS, PLACEMENTS)
    write_layout(tmp_path, LAYOUT, PARAMS)  # a layout.usda without the wide building's frame
    write_layout(tmp_path, LAYOUT, PARAMS, read_placements(tmp_path))
    _same(read_placements(tmp_path), PLACEMENTS)
