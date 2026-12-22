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
#include "json.hpp"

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

citylayout::Point point(const json::Value& pair) {
    return {pair.items.at(0).number(), pair.items.at(1).number()};
}

std::vector<citylayout::Point> points(const json::Value& list) {
    std::vector<citylayout::Point> out;
    for (const auto& pair : list.items) out.push_back(point(pair));
    return out;
}

// One city: {"outline", "centers", "params", "map", "angle"}, as tests_cpp/cities.py writes it.
std::string generate(const std::string& line) {
    json::Value city = json::Reader(line).read();
    const json::Value& p = city["params"];
    citylayout::Params params;
    params.block_size = p["block_size"].number();
    params.street_width = p["street_width"].number();
    params.lots_per_side = p["lots_per_side"].integer();
    params.gap = p["gap"].number();
    params.min_height = p["min_height"].number();
    params.max_height = p["max_height"].number();
    params.falloff_radius = p["falloff_radius"].number();
    params.min_density = p["min_density"].number();
    params.height_jitter = p["height_jitter"].number();
    params.seed = p["seed"].integer();
    std::optional<citylayout::PaintedMap> painted_map;
    if (const json::Value& m = city["map"]; m.kind != json::Value::Null) {
        painted_map = citylayout::PaintedMap{point(m["origin"]), m["cell_size"].number(), {}};
        for (const auto& row : m["values"].items) {
            painted_map->values.emplace_back();
            for (const auto& value : row.items) painted_map->values.back().push_back(value.number());
        }
    }
    std::optional<double> angle;
    if (city["angle"].kind != json::Value::Null) angle = city["angle"].number();
    try {
        citylayout::generate(points(city["outline"]), points(city["centers"]), params, painted_map,
                             angle);
    } catch (const citylayout::LayoutError& error) {
        return "{\"error\": " + json::quote(error.what()) + "}";
    }
}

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
        std::cout << (function.empty() ? generate(line) : answer(function, line)) << "\n";
    }
}
