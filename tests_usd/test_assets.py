"""M17: an asset's units and size, read from its file by one function that the Maya tool's hiding
and the USD export's share."""

import os

import pytest
from pxr import Sdf, Usd
from test_hiding import LOCKED
from test_placements import ASSETS, LAYOUT, LOT, PARAMS, _placement
from test_read import _invisible

from cityusd import write_city
from cityusd.assets import open_asset, read_asset
from cityusd.layout import box_id

HEADER = '#usda 1.0\n(\n    defaultPrim = "Asset"\n    metersPerUnit = 1\n    upAxis = "Y"\n)\n'

PART = '\n    def "Part" (\n        references = @./part.usda@\n    )\n    {\n    }\n'


def _cube(name, half, extra=""):
    low, high = (-half, 0, -half), (half, 2 * half, half)
    return f"""
    def Mesh "{name}"
    {{
        float3[] extent = [{low}, {high}]
        point3f[] points = [{low}, {high}]
        {extra}
    }}
"""


def _asset(tmp_path, body, transform="", kind="Xform", name="asset.usda"):
    path = tmp_path / name
    path.write_text(f'{HEADER}\ndef {kind} "Asset"\n{{{transform}{body}}}\n', encoding="utf-8")
    return path


def _republish(path, *args, **kwargs):
    """Writes the file again, as an asset pipeline does, with a later time stamp."""
    later = path.stat().st_mtime + 10
    _asset(path.parent, *args, **kwargs, name=path.name)
    os.utime(path, (later, later))


@pytest.mark.parametrize(
    ("purpose", "half"), [("default", 5), ("proxy", 5), ("render", 5), ("guide", 1)]
)
def test_the_size_counts_default_proxy_and_render_geometry_but_no_guides(tmp_path, purpose, half):
    body = _cube("Small", 1) + _cube("Big", 5, f'uniform token purpose = "{purpose}"')
    size = (-half, half, -half, half, 2 * half)
    assert read_asset(_asset(tmp_path, body)).extent == size


def test_a_proxy_only_asset_hides_boxes_in_the_export(tmp_path):
    asset = _asset(tmp_path, _cube("Body", 1, 'uniform token purpose = "proxy"'))
    placement = _placement(asset=str(asset), lot_ids=(), translate=LOCKED.translate)
    write_city(tmp_path / "usd", LAYOUT, PARAMS, (placement,))
    assert _invisible(tmp_path / "usd") == [box_id(LOT)]


def test_units_and_up_axis_come_from_the_file():
    tower = read_asset(ASSETS / "tower_cm_zup.usda", 0.01)  # a city in centimeters
    assert (tower.meters_per_unit, tower.up_axis) == (0.01, "Z")
    meters = read_asset(ASSETS / "tower_cm_zup.usda")
    assert meters.extent == pytest.approx([v / 100 for v in tower.extent])
    assert meters.extent == pytest.approx(read_asset(ASSETS / "tower_m_yup.usda").extent)


def test_an_empty_asset_has_no_size(tmp_path):
    assert read_asset(_asset(tmp_path, "")).extent == (0, 0, 0, 0, 0)


@pytest.mark.parametrize(
    ("transform", "moved"),
    [
        ("", False),
        ("double3 xformOp:translate = (0, 0, 0)", False),
        ("double3 xformOp:translate = (3, 0, 0)", True),
        ("double3 xformOp:translate.timeSamples = {1: (3, 0, 0)}", True),
    ],
    ids=["none", "identity", "moved", "animated"],
)
def test_a_default_prims_own_transform_is_told_and_not_measured(tmp_path, transform, moved):
    if transform:
        transform += '\nuniform token[] xformOpOrder = ["xformOp:translate"]\n'
    asset = read_asset(_asset(tmp_path, _cube("Body", 5), transform))
    assert asset.moved is moved
    assert asset.extent == (-5, 5, -5, 5, 10)


def test_a_default_prim_that_cant_be_moved_is_fine(tmp_path):
    asset = read_asset(_asset(tmp_path, _cube("Body", 5), kind="Scope"))
    assert (asset.moved, asset.extent) == (False, (-5, 5, -5, 5, 10))


def test_an_asset_with_only_animated_geometry_is_measured_at_its_first_frame(tmp_path):
    def samples(half):
        return f"[({-half}, 0, {-half}), ({half}, {2 * half}, {half})]"

    body = f"""
    def Mesh "Body"
    {{
        float3[] extent.timeSamples = {{1: {samples(5)}, 9: {samples(7)}}}
        point3f[] points.timeSamples = {{1: {samples(5)}, 9: {samples(7)}}}
    }}
"""
    assert read_asset(_asset(tmp_path, body)).extent == (-5, 5, -5, 5, 10)


# --- a file changed while something holds it open


def test_a_reload_reads_a_republished_file_and_its_layers(tmp_path):
    part = _asset(tmp_path, _cube("Body", 1), name="part.usda")
    asset = _asset(tmp_path, PART)
    held = Usd.Stage.Open(str(asset))  # as the viewport does
    assert read_asset(asset).extent[1] == 1
    _republish(part, _cube("Body", 5))
    open_asset(asset, reload=True)
    assert read_asset(asset).extent[1] == 5
    _republish(asset, _cube("Body", 7))
    open_asset(asset, reload=True)
    assert read_asset(asset).extent[1] == 7
    assert held.GetPrimAtPath("/Asset/Body")


def test_a_reload_survives_a_file_that_dropped_its_layers(tmp_path):
    parts = [_asset(tmp_path, _cube("Body", 1), name=f"part{i}.usda") for i in range(20)]
    links = "".join(
        PART.replace("Part", f"P{i}").replace("part", p.stem) for i, p in enumerate(parts)
    )
    asset = _asset(tmp_path, links)
    held = Usd.Stage.Open(str(asset))
    _republish(asset, _cube("Body", 7))  # the reload frees the parts, in any order
    assert open_asset(asset, reload=True)
    assert read_asset(asset).extent[1] == 7
    assert held


def test_a_reload_keeps_unsaved_edits(tmp_path):
    part = _asset(tmp_path, _cube("Body", 1), name="part.usda")
    asset = _asset(tmp_path, PART)
    held = Usd.Stage.Open(str(part))
    held.DefinePrim("/Asset/Mine")
    open_asset(asset, reload=True)
    assert Sdf.Layer.Find(str(part)).GetPrimAtPath("/Asset/Mine")


def test_a_file_broken_while_held_open_is_refused_until_its_fixed(tmp_path):
    asset = _asset(tmp_path, _cube("Body", 1))
    held = Usd.Stage.Open(str(asset))
    asset.write_text("#usda 1.0\n\ndef Xform {{{", encoding="utf-8")
    os.utime(asset, (4e9, 4e9))
    with pytest.raises(ValueError, match="USD can't read .*asset.usda"):
        open_asset(asset, reload=True)
    asset.write_text("#usda 1.0\n", encoding="utf-8")
    os.utime(asset, (4.1e9, 4.1e9))
    with pytest.raises(ValueError, match="defaultPrim"):
        open_asset(asset, reload=True)
    _republish(asset, _cube("Body", 5))
    open_asset(asset, reload=True)
    assert read_asset(asset).extent[1] == 5
    assert held
