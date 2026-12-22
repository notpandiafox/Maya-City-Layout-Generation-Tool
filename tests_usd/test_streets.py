"""U7: streets.usda, the street ground as the Maya tool draws it (USD spec rule 7)."""

import pytest
from pxr import Usd, UsdGeom
from test_layout import LAYOUT, PARAMS

from citylayout import Layout, Params, generate
from citylayout.geometry import ground_faces
from cityusd import write_city, write_layout


def _ground(folder):
    """The ground mesh, and its stage: a prim is no use once its stage is gone."""
    stage = Usd.Stage.Open(str(folder / "city.usda"))
    assert stage.GetCompositionErrors() == []
    return stage, UsdGeom.Mesh(stage.GetPrimAtPath("/City/Streets/Ground"))


def _faces(mesh):
    points = [tuple(p) for p in mesh.GetPointsAttr().Get()]
    indices = list(mesh.GetFaceVertexIndicesAttr().Get())
    start = 0
    for count in mesh.GetFaceVertexCountsAttr().Get():
        yield [points[i] for i in indices[start : start + count]]
        start += count


def test_the_ground_is_the_faces_maya_draws(tmp_path):
    write_city(tmp_path, LAYOUT, PARAMS)
    _stage, mesh = _ground(tmp_path)
    points, counts, connects = ground_faces(LAYOUT.blocks)
    assert len(counts) == len(LAYOUT.blocks) > 10
    assert list(mesh.GetFaceVertexCountsAttr().Get()) == counts
    assert list(mesh.GetFaceVertexIndicesAttr().Get()) == connects
    flat = [n for point in mesh.GetPointsAttr().Get() for n in point]
    assert flat == pytest.approx([n for point in points for n in point], abs=1e-4)


def test_every_face_points_up(tmp_path):
    write_city(tmp_path, LAYOUT, PARAMS)
    _stage, mesh = _ground(tmp_path)
    assert mesh.GetOrientationAttr().Get() == UsdGeom.Tokens.rightHanded
    for face in _faces(mesh):
        # y of the right-handed face normal: the sum of z_i * x_next - x_i * z_next.
        normal_y = sum(
            z0 * x1 - x0 * z1
            for (x0, _, z0), (x1, _, z1) in zip(face, face[1:] + face[:1], strict=True)
        )
        assert normal_y > 0


def test_the_ground_stays_flat_in_a_renderer_and_has_its_extent(tmp_path):
    write_city(tmp_path, LAYOUT, PARAMS)
    _stage, mesh = _ground(tmp_path)
    assert mesh.GetSubdivisionSchemeAttr().Get() == UsdGeom.Tokens.none
    low, high = mesh.GetExtentAttr().Get()
    points = mesh.GetPointsAttr().Get()
    assert tuple(low) == pytest.approx([min(p[i] for p in points) for i in range(3)])
    assert tuple(high) == pytest.approx([max(p[i] for p in points) for i in range(3)])


def test_a_regenerate_redraws_the_streets(tmp_path):
    write_city(tmp_path, LAYOUT, PARAMS)
    bigger = Params(block_size=30.0, lots_per_side=3, gap=0.5, seed=3)
    regenerated = generate([(-150, -100), (150, -100), (150, 100), (-150, 100)], (), bigger)
    write_layout(tmp_path, regenerated, bigger)
    assert len(regenerated.blocks) != len(LAYOUT.blocks)
    _, counts, _ = ground_faces(regenerated.blocks)
    _stage, mesh = _ground(tmp_path)
    assert list(mesh.GetFaceVertexCountsAttr().Get()) == counts


def test_a_city_with_no_blocks_has_an_empty_ground(tmp_path):
    write_city(tmp_path, Layout(0.0, (), (), ()))
    _stage, mesh = _ground(tmp_path)
    assert len(mesh.GetFaceVertexCountsAttr().Get()) == 0
    assert len(mesh.GetPointsAttr().Get()) == 0
    assert not mesh.GetExtentAttr().HasAuthoredValue()  # not an inverted FLT_MAX box


def test_writing_twice_gives_the_same_bytes(tmp_path):
    for folder in ("a", "b"):
        write_city(tmp_path / folder, LAYOUT, PARAMS)
    a, b = (tmp_path / folder / "streets.usda" for folder in ("a", "b"))
    assert a.read_bytes() == b.read_bytes()
