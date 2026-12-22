"""U3: layout.usda, the lot frames and the box PointInstancer (USD spec rules 3-6)."""

import math

import pytest
from pxr import Gf, Kind, Usd, UsdGeom

from citylayout import PaintedMap, Params, generate
from citylayout.rng import fnv1a64
from cityusd import write_city
from cityusd.layout import layout_layer
from cityusd.stage import ROOT

PARAMS = Params(seed=3, lots_per_side=3, gap=0.5)
OUTLINE = [
    (150 * math.cos(t) * math.cos(0.4) - 90 * math.sin(t) * math.sin(0.4) + 20,
     150 * math.cos(t) * math.sin(0.4) + 90 * math.sin(t) * math.cos(0.4) - 10)
    for t in (2 * math.pi * k / 40 for k in range(40))
]  # fmt: skip
MAP = PaintedMap((-150.0, -150.0), 50.0, ((0.3, -0.2, 0.0, 0.4, 0.1, -0.5, 0.2),) * 7)
LAYOUT = generate(OUTLINE, ((30.0, 0.0), (-60.0, 20.0)), PARAMS, MAP)


def _stage(tmp_path):
    write_city(tmp_path, LAYOUT, PARAMS)
    stage = Usd.Stage.Open(str(tmp_path / ROOT))
    assert stage.GetCompositionErrors() == []
    return stage


def _signed(lot_id):
    value = fnv1a64(lot_id.encode())
    return value - (1 << 64) if value >= 1 << 63 else value


def _ground(matrix, x, z):
    p = matrix.Transform(Gf.Vec3d(x, 0, z))
    return (p[0], p[2])


def _same_corners(actual, expected):
    flat = [n for point in sorted(actual) for n in point]
    assert flat == pytest.approx([n for point in sorted(expected) for n in point], abs=1e-4)


def test_the_city_is_big_enough_to_mean_something():
    assert len(LAYOUT.lots) > 60 and 20 < len(LAYOUT.boxes) < len(LAYOUT.lots)
    assert 0 < LAYOUT.angle < 90


def test_every_lot_has_a_frame_at_its_center_turned_to_the_grid(tmp_path):
    stage = _stage(tmp_path)
    half = PARAMS.block_size / PARAMS.lots_per_side / 2
    cache = UsdGeom.XformCache()
    frames = stage.GetPrimAtPath("/City/Lots").GetChildren()
    assert [frame.GetName() for frame in frames] == [lot.id for lot in LAYOUT.lots]
    for frame, lot in zip(frames, LAYOUT.lots, strict=True):
        assert Usd.ModelAPI(frame).GetKind() == Kind.Tokens.group  # placements hang under it
        world = cache.GetLocalToWorldTransform(frame)
        _same_corners(
            [_ground(world, x, z) for x in (-half, half) for z in (-half, half)], lot.corners
        )


def test_the_boxes_are_the_generated_boxes(tmp_path):
    stage = _stage(tmp_path)
    boxes = UsdGeom.PointInstancer(stage.GetPrimAtPath("/City/Layout/Boxes"))
    assert list(boxes.GetIdsAttr().Get()) == [_signed(box.lot_id) for box in LAYOUT.boxes]
    lot_ids = boxes.GetPrim().GetAttribute("city:lotIds").Get()
    assert list(lot_ids) == [box.lot_id for box in LAYOUT.boxes]
    assert list(boxes.GetProtoIndicesAttr().Get()) == [0] * len(LAYOUT.boxes)
    positions = boxes.GetPositionsAttr().Get()
    scales = boxes.GetScalesAttr().Get()
    for box, position, scale in zip(LAYOUT.boxes, positions, scales, strict=True):
        assert tuple(position) == pytest.approx((box.center[0], box.height / 2, box.center[1]))
        assert tuple(scale) == pytest.approx((box.width, box.height, box.depth))


def test_each_box_stands_on_its_lot_shrunk_by_the_gap(tmp_path):
    stage = _stage(tmp_path)
    boxes = UsdGeom.PointInstancer(stage.GetPrimAtPath("/City/Layout/Boxes"))
    matrices = boxes.ComputeInstanceTransformsAtTime(Usd.TimeCode.Default(), Usd.TimeCode.Default())
    lots = {lot.id: lot for lot in LAYOUT.lots}
    shrink = 1 - 2 * PARAMS.gap / (PARAMS.block_size / PARAMS.lots_per_side)
    for box, matrix in zip(LAYOUT.boxes, matrices, strict=True):
        (cx, cz), corners = box.center, lots[box.lot_id].corners
        bottom = [_ground(matrix, x, z) for x in (-0.5, 0.5) for z in (-0.5, 0.5)]
        shrunk = [(cx + (x - cx) * shrink, cz + (z - cz) * shrink) for x, z in corners]
        _same_corners(bottom, shrunk)
        assert matrix.Transform(Gf.Vec3d(0, -0.5, 0))[1] == pytest.approx(0, abs=1e-4)
        assert matrix.Transform(Gf.Vec3d(0, 0.5, 0))[1] == pytest.approx(box.height, abs=1e-4)


def test_the_prototype_is_a_unit_cube(tmp_path):
    stage = _stage(tmp_path)
    boxes = UsdGeom.PointInstancer(stage.GetPrimAtPath("/City/Layout/Boxes"))
    (target,) = boxes.GetPrototypesRel().GetTargets()
    cube = UsdGeom.Cube(stage.GetPrimAtPath(target))
    assert cube and cube.GetSizeAttr().Get() == 1


def test_hidden_lots_are_invisible_boxes():
    hidden = (LAYOUT.boxes[0].lot_id, LAYOUT.boxes[5].lot_id, "lot_99_99_0_0")
    stage = Usd.Stage.Open(layout_layer(LAYOUT, PARAMS, hidden=hidden))
    boxes = UsdGeom.PointInstancer(stage.GetPrimAtPath("/City/Layout/Boxes"))
    # A lot with no box hides nothing; ids are sorted so the file doesn't depend on call order.
    expected = sorted(_signed(lot_id) for lot_id in hidden[:2])
    assert list(boxes.GetInvisibleIdsAttr().Get()) == expected


def test_the_city_records_how_it_was_made(tmp_path):
    stage = _stage(tmp_path)
    data = stage.GetPrimAtPath("/City").GetCustomData()
    # "city:gridAngle" is a nested key in USD custom data: {"city": {"gridAngle": ...}}
    assert data["city"]["gridAngle"] == LAYOUT.angle
    assert data["city"]["params"] == {
        "block_size": 20.0, "street_width": 6.0, "lots_per_side": 3, "gap": 0.5,
        "min_height": 3.0, "max_height": 60.0, "falloff_radius": 80.0,
        "min_density": 0.35, "height_jitter": 0.2, "seed": 3,
    }  # fmt: skip


def test_an_empty_layout_writes_an_empty_instancer(tmp_path):
    write_city(tmp_path, generate([(0, 0), (1, 0), (1, 1)], ()))
    stage = Usd.Stage.Open(str(tmp_path / ROOT))
    boxes = UsdGeom.PointInstancer(stage.GetPrimAtPath("/City/Layout/Boxes"))
    assert len(boxes.GetIdsAttr().Get()) == 0
    assert stage.GetPrimAtPath("/City/Lots").GetChildren() == []


def test_writing_twice_gives_the_same_bytes(tmp_path):
    for folder in ("a", "b"):
        write_city(tmp_path / folder, LAYOUT, PARAMS)
    assert (tmp_path / "a" / "layout.usda").read_bytes() == (
        tmp_path / "b" / "layout.usda"
    ).read_bytes()
