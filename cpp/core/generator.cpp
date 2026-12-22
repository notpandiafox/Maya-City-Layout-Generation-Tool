// src/citylayout/generator.py
#include "citylayout.hpp"

namespace citylayout {

Layout generate(const std::vector<Point>& outline, const std::vector<Point>& centers,
              const Params& params, const std::optional<PaintedMap>& painted_map,
              std::optional<double> angle) {
    check_params(params);
    if (painted_map) check_map(*painted_map);
    std::vector<Point> poly = parse_outline(outline);
    for (Point center : centers) parse_point(center, "center");
    double turn = angle ? wrap_angle(parse_angle(*angle)) : grid_angle(poly);
    auto [blocks, lots] = place_lots(poly, turn, params);
    return {turn, blocks, lots};
}

}  // namespace citylayout
