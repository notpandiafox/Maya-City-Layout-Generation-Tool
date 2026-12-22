// src/citylayout/model.py
#include <algorithm>
#include <charconv>
#include <cmath>
#include <cstdio>
#include <cstdlib>
#include <limits>

#include "citylayout.hpp"

namespace citylayout {

std::string py_repr(double x) {
    if (std::isnan(x)) return "nan";
    if (std::isinf(x)) return x < 0 ? "-inf" : "inf";
    char buffer[32];
    char* end = std::to_chars(buffer, buffer + sizeof buffer, x, std::chars_format::scientific).ptr;
    std::string text(buffer, end);  // the shortest digits that read back as x, e.g. "-1.25e+02"
    std::string sign = text[0] == '-' ? "-" : "";
    std::string digits = text.substr(sign.size(), text.find('e') - sign.size());
    digits.erase(std::remove(digits.begin(), digits.end(), '.'), digits.end());
    int point = std::stoi(text.substr(text.find('e') + 1)) + 1;  // x = 0.digits * 10^point
    int n = static_cast<int>(digits.size());
    if (point <= -4 || point > 16) {  // where Python's repr switches to an exponent
        char exponent[16];
        std::snprintf(exponent, sizeof exponent, "e%c%02d", point > 0 ? '+' : '-',
                      std::abs(point - 1));
        return sign + digits.substr(0, 1) + (n > 1 ? "." + digits.substr(1) : "") + exponent;
    }
    if (point <= 0) return sign + "0." + std::string(-point, '0') + digits;
    if (point >= n) return sign + digits + std::string(point - n, '0') + ".0";
    return sign + digits.substr(0, point) + "." + digits.substr(point);
}

}  // namespace citylayout

namespace citylayout {

namespace {
constexpr double INF = std::numeric_limits<double>::infinity();
}

Point parse_point(Point point, const std::string& what) {
    if (!(std::isfinite(point.x) && std::isfinite(point.z))) {
        throw LayoutError(what + " (" + py_repr(point.x) + ", " + py_repr(point.z) +
                          ") is not finite");
    }
    return point;
}

void check_params(const Params& p) {
    auto bad = [](const std::string& name, const std::string& rule, const std::string& got) {
        throw LayoutError(name + " must be " + rule + ", got " + got);
    };
    for (auto [name, value] : {std::pair{"block_size", p.block_size},
                               {"street_width", p.street_width},
                               {"falloff_radius", p.falloff_radius},
                               {"min_height", p.min_height}}) {
        if (!(0 < value && value < INF)) bad(name, "a finite number above 0", py_repr(value));
    }
    if (!(p.min_height <= p.max_height && p.max_height < INF)) {
        bad("max_height", "finite and at least min_height (" + py_repr(p.min_height) + ")",
            py_repr(p.max_height));
    }
    if (p.lots_per_side < 1) {
        bad("lots_per_side", "a whole number, at least 1", std::to_string(p.lots_per_side));
    }
    double half_lot = p.block_size / static_cast<double>(p.lots_per_side) / 2;
    if (!(0 <= p.gap && p.gap < half_lot)) {
        bad("gap", "at least 0 and under half a lot (" + py_repr(half_lot) + ")", py_repr(p.gap));
    }
    for (auto [name, value] :
         {std::pair{"min_density", p.min_density}, {"height_jitter", p.height_jitter}}) {
        if (!(0 <= value && value <= 1)) bad(name, "between 0 and 1", py_repr(value));
    }
}

double parse_angle(double angle) {
    if (!std::isfinite(angle)) throw LayoutError("angle " + py_repr(angle) + " is not finite");
    return angle;
}

void check_map(const PaintedMap& painted_map) {
    parse_point(painted_map.origin, "map origin");
    if (!(0 < painted_map.cell_size && painted_map.cell_size < INF)) {
        throw LayoutError("cell_size must be a finite number above 0, got " +
                          py_repr(painted_map.cell_size));
    }
    const auto& rows = painted_map.values;
    for (std::size_t r = 0; r < rows.size(); ++r) {
        if (rows[r].size() != rows[0].size()) {
            throw LayoutError("map row " + std::to_string(r) + " has " +
                              std::to_string(rows[r].size()) + " values, row 0 has " +
                              std::to_string(rows[0].size()));
        }
        for (std::size_t c = 0; c < rows[r].size(); ++c) {
            if (!(-1 <= rows[r][c] && rows[r][c] <= 1)) {
                throw LayoutError("map value " + py_repr(rows[r][c]) + " at row " +
                                  std::to_string(r) + ", column " + std::to_string(c) +
                                  " is outside -1 to 1");
            }
        }
    }
}

}  // namespace citylayout
