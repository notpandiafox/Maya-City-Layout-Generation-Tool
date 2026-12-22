"""Cities for the C++ tests, as the CLI reads them, and what the Python generator says of them."""

import math
import random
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


def python_layout(city):
    """The Python generator's layout for a city dict (it must be good input)."""
    painted = city["map"]
    if painted is not None:
        painted = PaintedMap(
            tuple(painted["origin"]), painted["cell_size"], tuple(map(tuple, painted["values"]))
        )
    return generate(
        city["outline"], city["centers"], Params(**city["params"]), painted, city["angle"]
    )


def random_cities(count, seed=2027):
    """Wobbly star outlines at random turns and places, 0-4 centers, settings in range, half with
    a painted map and half with a given angle. The same seed always gives the same cities."""
    rng = random.Random(seed)
    cities = []
    for _ in range(count):
        n, radius = rng.randint(5, 60), rng.uniform(40, 250)
        lobes, wobble = rng.randint(1, 7), rng.uniform(0, 0.4)
        turn, (ox, oz) = (
            rng.uniform(0, 2 * math.pi),
            (rng.uniform(-300, 300), rng.uniform(-300, 300)),
        )
        outline = []
        for k in range(n):
            t = 2 * math.pi * k / n
            r = radius * (1 + wobble * math.sin(lobes * t + turn)) * rng.uniform(0.85, 1.0)
            outline.append((ox + r * math.cos(t + turn), oz + r * math.sin(t + turn)))
        lots_per_side = rng.randint(1, 3)
        block_size = rng.uniform(8, 40)
        min_height = rng.uniform(1, 20)
        params = Params(
            block_size=block_size,
            street_width=rng.uniform(2, 10),
            lots_per_side=lots_per_side,
            gap=rng.uniform(0, 0.9) * block_size / lots_per_side / 2,
            min_height=min_height,
            max_height=min_height + rng.uniform(0, 80),
            falloff_radius=rng.uniform(10, 300),
            min_density=rng.random(),
            height_jitter=rng.random(),
            seed=rng.randint(-(10**6), 10**6),
        )
        centers = [(ox + rng.uniform(-radius, radius), oz + rng.uniform(-radius, radius))
                   for _ in range(rng.randint(0, 4))]  # fmt: skip
        painted = None
        if rng.random() < 0.5:
            cell, columns, rows = rng.uniform(10, 80), rng.randint(1, 12), rng.randint(1, 12)
            origin = (ox - radius * rng.uniform(0.5, 1.5), oz - radius * rng.uniform(0.5, 1.5))
            values = tuple(tuple(rng.uniform(-1, 1) for _ in range(columns)) for _ in range(rows))
            painted = PaintedMap(origin, cell, values)
        angle = rng.uniform(-200, 200) if rng.random() < 0.5 else None
        cities.append(as_json(outline, centers, params, painted, angle))
    return cities
