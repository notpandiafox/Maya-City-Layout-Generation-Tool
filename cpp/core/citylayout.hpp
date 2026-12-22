// The C++ copy of the Python generator in src/citylayout/, which stays its reference.
#pragma once

#include <stdexcept>

namespace citylayout {

// Bad input, with the same message as Python's LayoutError.
struct LayoutError : std::runtime_error {
    using std::runtime_error::runtime_error;
};

// Refuses every city until tasks C2-C5 port the generator.
[[noreturn]] void generate();

}  // namespace citylayout
