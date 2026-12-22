// src/citylayout/lots.py
#include <algorithm>
#include <cmath>
#include <cstdio>
#include <map>
#include <optional>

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

// The x-range of edge ab's part inside the band z0 <= z <= z1, or nothing.
std::optional<std::pair<double, double>> x_range_in_band(Point a, Point b, double z0, double z1) {
    if (std::max(a.z, b.z) < z0 || std::min(a.z, b.z) > z1) return std::nullopt;
    if (a.z == b.z) return std::pair{std::min(a.x, b.x), std::max(a.x, b.x)};
    double t0 = (z0 - a.z) / (b.z - a.z), t1 = (z1 - a.z) / (b.z - a.z);
    if (t1 < t0) std::swap(t0, t1);
    double x0 = a.x + (b.x - a.x) * std::max(t0, 0.0), x1 = a.x + (b.x - a.x) * std::min(t1, 1.0);
    return std::pair{std::min(x0, x1), std::max(x0, x1)};
}

// A grid index as id text: "m" for minus, since USD and Maya names can't hold "-".
std::string num(std::int64_t k) { return k < 0 ? "m" + std::to_string(-k) : std::to_string(k); }

}  // namespace

std::pair<std::vector<Quad>, std::vector<Lot>> place_lots(const std::vector<Point>& outline,
                                                          double angle, const Params& params) {
    double c = std::cos(radians(angle)), s = std::sin(radians(angle));
    std::vector<Point> local;
    std::vector<double> xs, zs;
    for (Point p : outline) {
        local.push_back({p.x * c + p.z * s, -p.x * s + p.z * c});
        xs.push_back(local.back().x);
        zs.push_back(local.back().z);
    }
    double eps = tolerance(outline);
    std::int64_t lots_per_side = params.lots_per_side;
    double n = static_cast<double>(lots_per_side);
    double pitch = params.block_size + params.street_width;
    double size = params.block_size / n;
    double half = params.street_width / 2;
    auto quad = [&](double x0, double z0, double width) {
        Quad square{Point{x0, z0}, {x0 + width, z0}, {x0 + width, z0 + width}, {x0, z0 + width}};
        for (Point& p : square) p = {p.x * c - p.z * s, p.x * s + p.z * c};
        return square;
    };
    auto block_range = [&](const std::vector<double>& values) {
        return std::pair{static_cast<std::int64_t>(std::floor((py_min(values) - half) / pitch)),
                         static_cast<std::int64_t>(std::floor((py_max(values) - half) / pitch))};
    };
    // Counted as floats before any loop, so a huge outline gives inf and still stops here.
    double cells = ((py_max(xs) - py_min(xs)) / pitch + 2) *
                   ((py_max(zs) - py_min(zs)) / pitch + 2) * n * n;
    if (!(cells <= MAX_GRID_CELLS)) {
        throw LayoutError("the grid needs about " + fixed0(cells) +
                          " lots, over the limit of 100000; "
                          "raise block_size or shrink the outline");
    }
    auto [first_column, last_column] = block_range(xs);
    auto [first_row, last_row] = block_range(zs);
    std::vector<Lot> lots;
    std::map<std::pair<std::int64_t, std::int64_t>, Quad> blocks;  // (j, i): sorted like Python
    for (std::int64_t j = first_row; j <= last_row; ++j) {
        for (std::int64_t b = 0; b < lots_per_side; ++b) {
            double z0 = static_cast<double>(j) * pitch + half + static_cast<double>(b) * size;
            double z1 = z0 + size;
            // Step 1: x-ranges where an edge comes within eps of this row. A lot there is cut.
            std::vector<std::pair<double, double>> blocked;
            for (std::size_t e = 0; e < local.size(); ++e) {
                auto range = x_range_in_band(local[e], local[(e + 1) % local.size()], z0 - eps,
                                             z1 + eps);
                if (range) blocked.push_back(*range);
            }
            // Step 2: an uncut lot is wholly inside or outside; its center decides (even-odd).
            double mid = (z0 + z1) / 2;
            std::vector<double> crossings;
            for (std::size_t e = 0; e < local.size(); ++e) {
                Point p = local[e], q = local[(e + 1) % local.size()];
                if ((p.z > mid) != (q.z > mid)) {
                    crossings.push_back(p.x + (mid - p.z) * (q.x - p.x) / (q.z - p.z));
                }
            }
            std::sort(crossings.begin(), crossings.end());
            for (std::int64_t i = first_column; i <= last_column; ++i) {
                for (std::int64_t a = 0; a < lots_per_side; ++a) {
                    double x0 =
                        static_cast<double>(i) * pitch + half + static_cast<double>(a) * size;
                    double x1 = x0 + size;
                    bool cut = std::any_of(blocked.begin(), blocked.end(), [&](auto range) {
                        return range.first <= x1 + eps && range.second >= x0 - eps;
                    });
                    if (cut) continue;
                    auto right =
                        std::upper_bound(crossings.begin(), crossings.end(), (x0 + x1) / 2);
                    if ((crossings.end() - right) % 2 == 0) continue;
                    lots.push_back({"lot_" + num(i) + "_" + num(j) + "_" + std::to_string(a) + "_" +
                                        std::to_string(b),
                                    quad(x0, z0, size)});
                    if (!blocks.count({j, i})) {
                        blocks[{j, i}] = quad(static_cast<double>(i) * pitch + half,
                                              static_cast<double>(j) * pitch + half,
                                              params.block_size);
                    }
                }
            }
        }
    }
    std::vector<Quad> sorted_blocks;
    for (const auto& entry : blocks) sorted_blocks.push_back(entry.second);
    return {sorted_blocks, lots};
}

}  // namespace citylayout
