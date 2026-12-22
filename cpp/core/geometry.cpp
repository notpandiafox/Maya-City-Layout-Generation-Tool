// src/citylayout/geometry.py
#include <cmath>

#include "citylayout.hpp"

namespace citylayout {

namespace {
constexpr double PI = 3.141592653589793;  // CPython's Py_MATH_PI
}

// CPython's math.radians and math.degrees, with the same constants.
double radians(double degrees) { return degrees * (PI / 180.0); }
double degrees(double radians) { return radians * (180.0 / PI); }

double wrap_angle(double degrees) {
    double angle = std::fmod(degrees, 90.0);
    if (angle != 0.0) {
        if (angle < 0.0) angle += 90.0;  // Python's %: the sign of 90
    } else {
        angle = 0.0;  // and +0.0, never -0.0
    }
    return 90.0 - angle < 1e-9 ? 0.0 : angle;  // 89.999999999 is 0 turned by float noise
}

}  // namespace citylayout
