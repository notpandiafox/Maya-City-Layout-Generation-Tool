import pytest

from citylayout import PaintedMap
from citylayout.geometry import area_centroid
from citylayout.influence import centers_or_centroid, falloff, influence, sample_map

# values[row][column]: rows run along z, columns along x, from origin (10, 20), 2 units apart
MAP = PaintedMap((10.0, 20.0), 2.0, ((0.0, 1.0), (1.0, -1.0)))


@pytest.mark.parametrize(
    ("point", "value"),
    [
        ((10.0, 20.0), 0.0),
        ((12.0, 20.0), 1.0),
        ((10.0, 22.0), 1.0),
        ((12.0, 22.0), -1.0),
        ((11.0, 20.0), 0.5),
        ((10.0, 21.0), 0.5),
        ((12.0, 21.0), 0.0),
        ((11.0, 21.0), 0.25),
        ((10.5, 20.0), 0.25),
    ],
)
def test_sample_map_is_bilinear_inside(point, value):
    assert sample_map(MAP, point) == pytest.approx(value)


@pytest.mark.parametrize("point", [(9.99, 21.0), (12.01, 21.0), (11.0, 19.99), (11.0, 22.01)])
def test_sample_map_is_zero_outside(point):
    assert sample_map(MAP, point) == 0.0


def test_sample_map_single_cell_and_empty():
    assert sample_map(PaintedMap((0.0, 0.0), 1.0, ((0.7,),)), (0.0, 0.0)) == 0.7
    assert sample_map(PaintedMap((0.0, 0.0), 1.0, ((0.7,),)), (0.5, 0.0)) == 0.0
    assert sample_map(PaintedMap((0.0, 0.0), 1.0, ()), (0.0, 0.0)) == 0.0


@pytest.mark.parametrize(
    ("distance", "value"), [(0.0, 1.0), (40.0, 0.5), (20.0, 0.84375), (80.0, 0.0), (500.0, 0.0)]
)
def test_falloff_by_hand(distance, value):
    # 1 - smoothstep(t), smoothstep(t) = 3t^2 - 2t^3; at t = 1/4 that is 1 - 0.15625.
    assert falloff(distance, 80.0) == pytest.approx(value)


def test_falloff_never_rises_with_distance():
    values = [falloff(d / 10, 80.0) for d in range(0, 1200)]
    assert all(a >= b for a, b in zip(values, values[1:], strict=False))
    assert values[0] == 1.0 and values[-1] == 0.0


def test_influence_uses_the_nearest_center():
    centers = ((0.0, 0.0), (100.0, 0.0))
    assert influence((90.0, 0.0), centers, 80.0) == pytest.approx(falloff(10.0, 80.0))
    assert influence((0.0, 40.0), centers, 80.0) == pytest.approx(0.5)


def test_painted_map_adds_to_falloff_and_is_clamped():
    up = PaintedMap((-500.0, -500.0), 1000.0, ((1.0, 1.0), (1.0, 1.0)))
    down = PaintedMap((-500.0, -500.0), 1000.0, ((-1.0, -1.0), (-1.0, -1.0)))
    half = PaintedMap((-500.0, -500.0), 1000.0, ((0.25, 0.25), (0.25, 0.25)))
    center = ((0.0, 0.0),)
    assert influence((300.0, 0.0), center, 80.0, up) == 1.0
    assert influence((0.0, 0.0), center, 80.0, up) == 1.0
    assert influence((0.0, 0.0), center, 80.0, down) == 0.0
    assert influence((40.0, 0.0), center, 80.0, half) == pytest.approx(0.75)
    assert influence((40.0, 0.0), center, 80.0, None) == pytest.approx(0.5)


def test_no_centers_means_the_outline_centroid():
    outline = (
        (0.0, 0.0),
        (200.0, 0.0),
        (200.0, 100.0),
        (100.0, 100.0),
        (100.0, 200.0),
        (0.0, 200.0),
    )
    assert centers_or_centroid((), outline) == (area_centroid(outline),)
    centers = ((5.0, 5.0),)
    assert centers_or_centroid(centers, outline) == centers
