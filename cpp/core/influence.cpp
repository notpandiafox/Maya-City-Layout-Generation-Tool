// src/citylayout/influence.py: how strongly each lot is pulled toward the city center.
#include <algorithm>
#include <cmath>

#include "citylayout.hpp"

namespace citylayout {

namespace {
double lerp(double a, double b, double t) { return a + (b - a) * t; }
}  // namespace

double sample_map(const PaintedMap& painted_map, Point point) {
    const auto& rows = painted_map.values;
    if (rows.empty()) return 0.0;
    double u = (point.x - painted_map.origin.x) / painted_map.cell_size;
    double v = (point.z - painted_map.origin.z) / painted_map.cell_size;
    double last_column = static_cast<double>(rows[0].size()) - 1;  // -1 for empty rows
    double last_row = static_cast<double>(rows.size()) - 1;
    if (!(0 <= u && u <= last_column && 0 <= v && v <= last_row)) return 0.0;
    auto c0 = static_cast<std::size_t>(u), r0 = static_cast<std::size_t>(v);
    std::size_t c1 = std::min(c0 + 1, rows[0].size() - 1), r1 = std::min(r0 + 1, rows.size() - 1);
    double top = lerp(rows[r0][c0], rows[r0][c1], u - static_cast<double>(c0));
    double bottom = lerp(rows[r1][c0], rows[r1][c1], u - static_cast<double>(c0));
    return lerp(top, bottom, v - static_cast<double>(r0));
}

double falloff(double distance, double radius) {
    double t = std::min(distance / radius, 1.0);
    return 1.0 - t * t * (3.0 - 2.0 * t);  // 1 - smoothstep(distance / radius)
}

double influence(Point point, const std::vector<Point>& centers, double radius,
                 const std::optional<PaintedMap>& painted_map) {
    std::vector<double> distances;
    for (Point c : centers) {
        distances.push_back(
            std::sqrt((point.x - c.x) * (point.x - c.x) + (point.z - c.z) * (point.z - c.z)));
    }
    double painted = painted_map ? sample_map(*painted_map, point) : 0.0;
    return std::min(std::max(falloff(py_min(distances), radius) + painted, 0.0), 1.0);
}

}  // namespace citylayout
