"""generate(): check the input, then lay out the grid, the lots' influence and the boxes."""

import math

from citylayout.geometry import grid_angle, parse_outline
from citylayout.influence import centers_or_centroid, influence
from citylayout.lots import place_lots
from citylayout.model import Box, Layout, LayoutError, Lot, Params, check_map, check_params
from citylayout.rng import lot_stream


def _parse_centers(centers):
    parsed = tuple((float(x), float(z)) for x, z in centers)
    for center in parsed:
        if not (math.isfinite(center[0]) and math.isfinite(center[1])):
            raise LayoutError(f"center {center} is not finite")
    return parsed


def generate(outline, centers, params=Params(), painted_map=None):
    """The city layout for a closed outline. Raises LayoutError on bad input."""
    check_params(params)
    if painted_map is not None:
        check_map(painted_map)
    poly = parse_outline(outline)
    centers = centers_or_centroid(_parse_centers(centers), poly)
    angle = grid_angle(poly)
    blocks, placed = place_lots(poly, angle, params)
    side = params.block_size / params.lots_per_side - 2 * params.gap
    lots, boxes = [], []
    for lot_id, corners in placed:
        center = (sum(x for x, _ in corners) / 4, sum(z for _, z in corners) / 4)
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
