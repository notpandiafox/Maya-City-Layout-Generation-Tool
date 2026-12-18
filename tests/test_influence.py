import pytest

from citylayout import PaintedMap
from citylayout.influence import sample_map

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
