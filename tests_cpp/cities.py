"""Cities for the C++ tests, as the CLI reads them, and what the Python generator says of them."""

from dataclasses import asdict

from citylayout import LayoutError, PaintedMap, generate
from citylayout.model import Params


def as_json(outline, centers=(), params=Params(), painted_map=None, angle=None):
    """One city as a dict for the CLI. json.dumps writes floats exactly, nan and inf included."""
    return {
        "outline": [list(point) for point in outline],
        "centers": [list(point) for point in centers],
        "params": asdict(params),
        "map": None
        if painted_map is None
        else {
            "origin": list(painted_map.origin),
            "cell_size": painted_map.cell_size,
            "values": [list(row) for row in painted_map.values],
        },
        "angle": angle,
    }


def python_error(city):
    """The Python generator's LayoutError message for a city dict, or None if it has none."""
    painted = city["map"]
    if painted is not None:
        painted = PaintedMap(
            tuple(painted["origin"]), painted["cell_size"], tuple(map(tuple, painted["values"]))
        )
    try:
        generate(city["outline"], city["centers"], Params(**city["params"]), painted, city["angle"])
    except LayoutError as error:
        return str(error)
    return None
