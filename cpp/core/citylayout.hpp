// The C++ copy of the Python generator in src/citylayout/, which stays its reference. Each .cpp
// follows one Python module, arithmetic and all (the generator spec's "What the C++ node copies").
#pragma once

#include <cstdint>
#include <stdexcept>
#include <string>
#include <string_view>
#include <utility>

namespace citylayout {

// Bad input, with the same message as Python's LayoutError.
struct LayoutError : std::runtime_error {
    using std::runtime_error::runtime_error;
};

// Refuses every city until tasks C3-C5 port the generator.
[[noreturn]] void generate();

// model: a double as Python's repr() writes it, for error messages.
std::string py_repr(double x);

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

}  // namespace citylayout
