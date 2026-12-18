"""generate(): check the input, then lay out the grid, the lots' influence and the boxes."""

from citylayout.geometry import grid_angle, parse_outline, wrap_angle
from citylayout.influence import centers_or_centroid, influence
from citylayout.lots import place_lots
from citylayout.model import (
    Box,
    Layout,
    Lot,
    Params,
    check_map,
    check_params,
    parse_angle,
    parse_point,
)
from citylayout.rng import lot_stream


def generate(outline, centers, params=Params(), painted_map=None, angle=None):
    """The city layout for a closed outline. Raises LayoutError on bad input.

    `angle` fixes the grid's direction in degrees; None picks the smallest enclosing rectangle's.
    """
    check_params(params)
    if painted_map is not None:
        check_map(painted_map)
    poly = parse_outline(outline)
    centers = centers_or_centroid(tuple(parse_point(c, "center") for c in centers), poly)
    angle = grid_angle(poly) if angle is None else wrap_angle(parse_angle(angle))
    blocks, placed = place_lots(poly, angle, params)
    side = params.block_size / params.lots_per_side - 2 * params.gap
    lots, boxes = [], []
    for lot_id, corners in placed:
        (x0, z0), (x1, z1), (x2, z2), (x3, z3) = corners
        center = ((x0 + x1 + x2 + x3) / 4, (z0 + z1 + z2 + z3) / 4)  # plain adds, as in C++
        pull = influence(center, centers, params.falloff_radius, painted_map)
        lots.append(Lot(lot_id, corners, pull))
        draws = lot_stream(params.seed, lot_id)
        build, jitter = next(draws), next(draws)  # fixed order: new draws go after these
        if build < params.min_density + (1 - params.min_density) * pull:
            height = params.min_height + (params.max_height - params.min_height) * pull
            height *= 1 + params.height_jitter * (2 * jitter - 1)
            height = min(max(height, params.min_height), params.max_height)
            boxes.append(Box(lot_id, center, side, side, angle, height))
    return Layout(angle, blocks, tuple(lots), tuple(boxes))
