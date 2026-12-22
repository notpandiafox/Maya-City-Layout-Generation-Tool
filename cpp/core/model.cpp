// src/citylayout/model.py
#include <algorithm>
#include <charconv>
#include <cmath>
#include <cstdio>
#include <cstdlib>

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
