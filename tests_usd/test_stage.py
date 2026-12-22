"""U2: stage settings, the root file, safe writes and prim names (USD spec rules 1, 2, 13, 18)."""

import os
from pathlib import Path

import pytest
from pxr import Kind, Sdf, Usd, UsdGeom

from citylayout import Layout
from cityusd import write_city
from cityusd.stage import LAYERS, ROOT, prim_names, write_files

FILES = (ROOT, *LAYERS)
EMPTY = Layout(0.0, (), (), ())


def test_the_root_sublayers_placements_then_streets_then_layout(tmp_path):
    write_city(tmp_path, EMPTY)
    root = Sdf.Layer.FindOrOpen(str(tmp_path / ROOT))
    assert list(root.subLayerPaths) == ["placements.usda", "streets.usda", "layout.usda"]


@pytest.mark.parametrize("name", FILES)
@pytest.mark.parametrize("meters_per_unit", [1.0, 0.01])
def test_every_file_has_the_same_stage_settings(tmp_path, name, meters_per_unit):
    write_city(tmp_path, EMPTY, meters_per_unit=meters_per_unit)
    stage = Usd.Stage.Open(str(tmp_path / name))
    assert UsdGeom.GetStageMetersPerUnit(stage) == meters_per_unit
    assert UsdGeom.GetStageUpAxis(stage) == UsdGeom.Tokens.y
    assert stage.GetDefaultPrim().GetPath() == Sdf.Path("/City")


def test_the_city_is_an_assembly_of_three_groups(tmp_path):
    write_city(tmp_path, EMPTY)
    stage = Usd.Stage.Open(str(tmp_path / ROOT))
    assert stage.GetCompositionErrors() == []

    def kind(path):
        return Usd.ModelAPI(stage.GetPrimAtPath(path)).GetKind()

    assert kind("/City") == Kind.Tokens.assembly
    for group in ("/City/Layout", "/City/Streets", "/City/Placements"):
        assert kind(group) == Kind.Tokens.group
    # Each group lives in its own file, so each file has one owner. The layout also owns the
    # lot frames, which placements hang under.
    owned = (["Placements"], ["Streets"], ["Layout", "Lots"])
    for name, groups in zip(LAYERS, owned, strict=True):
        layer = Sdf.Layer.FindOrOpen(str(tmp_path / name))
        assert [child.name for child in layer.GetPrimAtPath("/City").nameChildren] == groups


def test_writing_twice_gives_the_same_bytes(tmp_path):
    write_city(tmp_path / "a", EMPTY)
    write_city(tmp_path / "b", EMPTY)
    for name in FILES:
        assert (tmp_path / "a" / name).read_bytes() == (tmp_path / "b" / name).read_bytes()


def test_a_write_that_fails_partway_leaves_the_old_files(tmp_path):
    write_files(tmp_path, {"one.usda": "old 1", "two.usda": "old 2"})
    (tmp_path / "two.usda.tmp").mkdir()  # the second file can't be written
    with pytest.raises(OSError):
        write_files(tmp_path, {"one.usda": "new 1", "two.usda": "new 2"})
    assert (tmp_path / "one.usda").read_text() == "old 1"
    assert (tmp_path / "two.usda").read_text() == "old 2"
    assert sorted(p.name for p in tmp_path.iterdir()) == ["one.usda", "two.usda", "two.usda.tmp"]


def test_a_write_makes_its_folder(tmp_path):
    write_files(tmp_path / "usd" / "city", {"one.usda": "1"})
    assert (tmp_path / "usd" / "city" / "one.usda").read_text() == "1"


@pytest.mark.parametrize(
    ("names", "expected"),
    [
        (["tower"], ("tower",)),
        (["my tower", "1st_house", "a-b"], ("my_tower", "_st_house", "a_b")),
        (["a", "a", "a"], ("a", "a_1", "a_2")),
        (["a", "a", "a_1"], ("a", "a_1", "a_1_1")),
        (["x y", "x_y"], ("x_y", "x_y_1")),
    ],
)
def test_prim_names_are_valid_and_unique(names, expected):
    assert prim_names(names) == expected
    assert all(Sdf.Path.IsValidIdentifier(name) for name in expected)


def _recording_replace(monkeypatch, fail_on=None):
    """os.replace in cityusd.stage, recording each target and failing on one, as a file held
    open by usdview or Maya does on Windows."""
    done, real = [], os.replace

    def replace(source, target):
        if Path(target).name == fail_on:
            raise PermissionError(13, "in use", str(target))
        real(source, target)
        done.append(Path(target).name)

    monkeypatch.setattr(os, "replace", replace)
    return done


def test_generated_layers_are_renamed_first_and_the_artists_file_and_root_last(
    tmp_path, monkeypatch
):
    done = _recording_replace(monkeypatch)
    write_city(tmp_path, EMPTY)
    assert done == ["layout.usda", "streets.usda", "placements.usda", ROOT]


def test_a_rename_that_fails_leaves_no_temporary_files(tmp_path, monkeypatch):
    write_city(tmp_path, EMPTY)
    old = (tmp_path / "placements.usda").read_bytes()
    done = _recording_replace(monkeypatch, fail_on="placements.usda")
    with pytest.raises(PermissionError):
        write_city(tmp_path, EMPTY, meters_per_unit=0.01)
    assert done == ["layout.usda", "streets.usda"]
    assert (tmp_path / "placements.usda").read_bytes() == old
    assert sorted(path.name for path in tmp_path.iterdir()) == sorted([ROOT, *LAYERS])
