// The C++ copy of the Python generator in src/citylayout/, which stays its reference. Each .cpp
// follows one Python module, arithmetic and all (the generator spec's "What the C++ node copies").
#pragma once

#include <cstdint>
#include <optional>
#include <stdexcept>
#include <string>
#include <string_view>
#include <utility>
#include <vector>

namespace citylayout {

// Bad input, with the same message as Python's LayoutError.
struct LayoutError : std::runtime_error {
    using std::runtime_error::runtime_error;
};

struct Point {
    double x, z;
};

struct Params {
    double block_size = 20.0;
    double street_width = 6.0;
    std::int64_t lots_per_side = 2;
    double gap = 1.0;
    double min_height = 3.0;
    double max_height = 60.0;
    double falloff_radius = 80.0;
    double min_density = 0.35;
    double height_jitter = 0.2;
    std::int64_t seed = 0;
};

struct PaintedMap {
    Point origin;
    double cell_size;
    std::vector<std::vector<double>> values;  // rows along z
};

// Checks the city, then refuses it: tasks C4-C5 lay it out.
[[noreturn]] void generate(const std::vector<Point>& outline, const std::vector<Point>& centers,
                           const Params& params, const std::optional<PaintedMap>& painted_map,
                           std::optional<double> angle);

// model
std::string py_repr(double x);  // a double as Python's repr() writes it, for error messages
Point parse_point(Point point, const std::string& what);  // LayoutError if not finite
void check_params(const Params& params);
double parse_angle(double angle);
void check_map(const PaintedMap& painted_map);

// rng
std::uint64_t fnv1a64(std::string_view data);
std::pair<std::uint64_t, std::uint64_t> splitmix64(std::uint64_t state);  // (next state, output)

// Floats in [0, 1) that depend only on the seed and the lot id.
class LotStream {
public:
    LotStream(std::int64_t seed, std::string_view lot_id);
    double next();

private:
    std::uint64_t state_;
};

// geometry
double radians(double degrees);
double degrees(double radians);
double wrap_angle(double degrees);  // into [0, 90)
double signed_area(const std::vector<Point>& poly);
double tolerance(const std::vector<Point>& points);
bool segments_intersect(Point a, Point b, Point c, Point d);
bool has_self_crossing(const std::vector<Point>& poly);
std::vector<Point> parse_outline(const std::vector<Point>& outline);

// lots: checks the grid's size, then refuses: task C4 places the lots.
[[noreturn]] void place_lots(const std::vector<Point>& outline, double angle, const Params& params);

// Python's max() and min(): the first of equals wins, and a nan only when it comes first.
double py_max(const std::vector<double>& values);
double py_min(const std::vector<double>& values);

}  // namespace citylayout
