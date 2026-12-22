// src/citylayout/lots.py
#include <cmath>
#include <cstdio>

#include "citylayout.hpp"

namespace citylayout {

namespace {

constexpr double MAX_GRID_CELLS = 100000;  // about 1 s of work: above it, stop instead of freezing

std::string fixed0(double x) {  // Python's f"{x:.0f}", for x >= 0 or nan
    if (std::isnan(x)) return "nan";
    if (std::isinf(x)) return "inf";
    char buffer[400];
    std::snprintf(buffer, sizeof buffer, "%.0f", x);
    return buffer;
}

}  // namespace

void place_lots(const std::vector<Point>& outline, double angle, const Params& params) {
    double c = std::cos(radians(angle)), s = std::sin(radians(angle));
    std::vector<double> xs, zs;
    for (Point p : outline) {
        xs.push_back(p.x * c + p.z * s);
        zs.push_back(-p.x * s + p.z * c);
    }
    double n = static_cast<double>(params.lots_per_side);
    double pitch = params.block_size + params.street_width;
    // Counted as floats before any loop, so a huge outline gives inf and still stops here.
    double cells = ((py_max(xs) - py_min(xs)) / pitch + 2) * ((py_max(zs) - py_min(zs)) / pitch + 2) *
                   n * n;
    if (!(cells <= MAX_GRID_CELLS)) {
        throw LayoutError("the grid needs about " + fixed0(cells) +
                          " lots, over the limit of 100000; raise block_size or shrink the outline");
    }
    throw LayoutError("not built");
}

}  // namespace citylayout
