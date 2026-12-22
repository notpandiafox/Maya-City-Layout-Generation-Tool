// citylayout_cli, test tooling. With no argument: one city per line of JSON on stdin, one
// answer per line out. With a function name, one call per line, numbers as C hex floats so
// they cross exactly:
//   draws <seed> <lot id>   the lot's first two random draws
//   repr <x>                x as Python's repr() writes it
//   wrap <x>, radians <x>, degrees <x>
#include <cstdio>
#include <cstdlib>
#include <iostream>
#include <map>
#include <sstream>
#include <string>

#include "citylayout.hpp"

namespace {

std::string hex(double x) {
    char buffer[64];
    std::snprintf(buffer, sizeof buffer, "%a", x);
    return buffer;
}

double number(const std::string& text) { return std::strtod(text.c_str(), nullptr); }

const std::map<std::string, double (*)(double)> UNARY = {
    {"wrap", citylayout::wrap_angle},
    {"radians", citylayout::radians},
    {"degrees", citylayout::degrees},
};

std::string answer(const std::string& function, const std::string& line) {
    std::istringstream words(line);
    std::string a, b;
    words >> a >> b;
    if (function == "draws") {
        citylayout::LotStream stream(std::stoll(a), b);
        std::string first = hex(stream.next());
        return first + " " + hex(stream.next());
    }
    if (function == "repr") return citylayout::py_repr(number(a));
    return hex(UNARY.at(function)(number(a)));
}

}  // namespace

int main(int argc, char** argv) {
    std::string function = argc > 1 ? argv[1] : "";
    if (!function.empty() && function != "draws" && function != "repr" && !UNARY.count(function)) {
        std::cerr << "unknown function: " << function << "\n";
        return 2;
    }
    std::string line;
    while (std::getline(std::cin, line)) {
        if (!function.empty()) {
            std::cout << answer(function, line) << "\n";
            continue;
        }
        try {
            citylayout::generate();
        } catch (const citylayout::LayoutError& error) {
            std::cout << "{\"error\": \"" << error.what() << "\"}\n";
        }
    }
}
