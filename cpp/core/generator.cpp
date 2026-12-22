// src/citylayout/generator.py
#include "citylayout.hpp"

namespace citylayout {

void generate(const std::vector<Point>& outline, const std::vector<Point>& centers,
              const Params& params, const std::optional<PaintedMap>& painted_map,
              std::optional<double> angle) {
    check_params(params);
    if (painted_map) check_map(*painted_map);
    std::vector<Point> poly = parse_outline(outline);
    for (Point center : centers) parse_point(center, "center");
    if (!angle) throw LayoutError("not built");  // the fitted grid angle comes in task C4
    place_lots(poly, wrap_angle(parse_angle(*angle)), params);
}

}  // namespace citylayout
