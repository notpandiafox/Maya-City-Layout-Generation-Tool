// src/citylayout/generator.py
#include <algorithm>

#include "citylayout.hpp"

namespace citylayout {

Layout generate(const std::vector<Point>& outline, const std::vector<Point>& centers,
              const Params& params, const std::optional<PaintedMap>& painted_map,
              std::optional<double> angle) {
    check_params(params);
    if (painted_map) check_map(*painted_map);
    std::vector<Point> poly = parse_outline(outline);
    std::vector<Point> pulls;  // the centers, or the outline's area centroid when there are none
    for (Point center : centers) pulls.push_back(parse_point(center, "center"));
    if (pulls.empty()) pulls.push_back(area_centroid(poly));
    double turn = angle ? wrap_angle(parse_angle(*angle)) : grid_angle(poly);
    auto [blocks, lots] = place_lots(poly, turn, params);
    double side = params.block_size / static_cast<double>(params.lots_per_side) - 2 * params.gap;
    std::vector<Box> boxes;
    for (Lot& lot : lots) {
        const Quad& q = lot.corners;
        Point center{(q[0].x + q[1].x + q[2].x + q[3].x) / 4,
                     (q[0].z + q[1].z + q[2].z + q[3].z) / 4};  // plain adds, as in Python
        double pull = influence(center, pulls, params.falloff_radius, painted_map);
        lot.influence = pull;
        LotStream draws(params.seed, lot.id);
        double build = draws.next(), jitter = draws.next();  // fixed order: new draws go after
        if (build < params.min_density + (1 - params.min_density) * pull) {
            double height = params.min_height + (params.max_height - params.min_height) * pull;
            height *= 1 + params.height_jitter * (2 * jitter - 1);
            height = std::min(std::max(height, params.min_height), params.max_height);
            boxes.push_back({lot.id, center, side, side, turn, height});
        }
    }
    return {turn, blocks, lots, boxes};
}

}  // namespace citylayout
