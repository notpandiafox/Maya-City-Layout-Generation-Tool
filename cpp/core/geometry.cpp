// src/citylayout/geometry.py
#include <algorithm>
#include <cmath>
#include <cstdlib>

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

double py_max(const std::vector<double>& values) {
    double best = values.at(0);
    for (double value : values) {
        if (value > best) best = value;
    }
    return best;
}

double py_min(const std::vector<double>& values) {
    double best = values.at(0);
    for (double value : values) {
        if (value < best) best = value;
    }
    return best;
}

double signed_area(const std::vector<Point>& poly) {
    double total = 0.0;
    for (std::size_t i = 0; i < poly.size(); ++i) {
        Point a = poly[i], b = poly[(i + 1) % poly.size()];
        total += a.x * b.z - b.x * a.z;
    }
    return total / 2;
}

Point area_centroid(const std::vector<Point>& poly) {
    double area = signed_area(poly);
    double cx = 0.0, cz = 0.0;
    for (std::size_t i = 0; i < poly.size(); ++i) {
        Point a = poly[i], b = poly[(i + 1) % poly.size()];
        double cross = a.x * b.z - b.x * a.z;
        cx += (a.x + b.x) * cross;
        cz += (a.z + b.z) * cross;
    }
    return {cx / (6 * area), cz / (6 * area)};
}

namespace {

int orient(Point a, Point b, Point c) {
    double value = (b.x - a.x) * (c.z - a.z) - (b.z - a.z) * (c.x - a.x);
    return (value > 0) - (value < 0);
}

bool within_box(Point a, Point b, Point p) {
    return std::min(a.x, b.x) <= p.x && p.x <= std::max(a.x, b.x) && std::min(a.z, b.z) <= p.z &&
           p.z <= std::max(a.z, b.z);
}

bool near(Point p, Point q, double eps) {
    return std::abs(p.x - q.x) <= eps && std::abs(p.z - q.z) <= eps;
}

}  // namespace

bool segments_intersect(Point a, Point b, Point c, Point d) {
    int o1 = orient(a, b, c), o2 = orient(a, b, d), o3 = orient(c, d, a), o4 = orient(c, d, b);
    if (o1 != o2 && o3 != o4) return true;
    return (o1 == 0 && within_box(a, b, c)) || (o2 == 0 && within_box(a, b, d)) ||
           (o3 == 0 && within_box(c, d, a)) || (o4 == 0 && within_box(c, d, b));
}

bool has_self_crossing(const std::vector<Point>& poly) {
    std::size_t n = poly.size();
    auto start = [&](std::size_t i) { return poly[i]; };
    auto end = [&](std::size_t i) { return poly[(i + 1) % n]; };
    std::vector<std::size_t> order(n);
    for (std::size_t i = 0; i < n; ++i) order[i] = i;
    std::stable_sort(order.begin(), order.end(), [&](std::size_t i, std::size_t j) {
        return std::min(start(i).x, end(i).x) < std::min(start(j).x, end(j).x);
    });
    std::vector<std::size_t> active;
    for (std::size_t i : order) {
        double left = std::min(start(i).x, end(i).x);
        std::vector<std::size_t> kept;
        for (std::size_t j : active) {
            if (std::max(start(j).x, end(j).x) >= left) kept.push_back(j);
        }
        active = kept;
        for (std::size_t j : active) {
            std::size_t gap = (i + n - j) % n;
            if (gap == 1 || gap == n - 1) continue;  // neighbours share a corner by construction
            if (segments_intersect(start(i), end(i), start(j), end(j))) return true;
        }
        active.push_back(i);
    }
    return false;
}

double tolerance(const std::vector<Point>& points) {
    std::vector<double> sizes;
    for (Point p : points) {
        sizes.push_back(std::abs(p.x));
        sizes.push_back(std::abs(p.z));
    }
    return 1e-9 * (sizes.empty() ? 0.0 : py_max(sizes));
}

std::vector<Point> parse_outline(const std::vector<Point>& outline) {
    std::vector<Point> raw;
    for (Point p : outline) raw.push_back(parse_point(p, "outline point"));
    double eps = tolerance(raw);
    std::vector<Point> poly;
    for (Point p : raw) {
        if (poly.empty() || !near(p, poly.back(), eps)) poly.push_back(p);
    }
    if (poly.size() > 1 && near(poly.back(), poly.front(), eps)) poly.pop_back();
    if (poly.size() < 3) {
        throw LayoutError("outline needs at least 3 distinct points, got " +
                          std::to_string(poly.size()));
    }
    if (has_self_crossing(poly)) throw LayoutError("outline crosses itself");
    double area = signed_area(poly);
    if (area == 0) throw LayoutError("outline has no area");
    if (!std::isfinite(area)) throw LayoutError("outline is too large");
    return poly;
}

namespace {

double cross(Point o, Point a, Point b) {
    return (a.x - o.x) * (b.z - o.z) - (a.z - o.z) * (b.x - o.x);
}

}  // namespace

std::vector<Point> convex_hull(const std::vector<Point>& points) {
    auto before = [](Point p, Point q) { return p.x < q.x || (p.x == q.x && p.z < q.z); };
    std::vector<Point> pts = points;
    std::stable_sort(pts.begin(), pts.end(), before);  // Python: sorted(set(points))
    pts.erase(std::unique(pts.begin(), pts.end(),
                          [](Point p, Point q) { return p.x == q.x && p.z == q.z; }),
              pts.end());
    std::vector<Point> lower, upper;
    for (Point p : pts) {
        while (lower.size() >= 2 && cross(lower[lower.size() - 2], lower.back(), p) <= 0)
            lower.pop_back();
        lower.push_back(p);
    }
    for (auto p = pts.rbegin(); p != pts.rend(); ++p) {
        while (upper.size() >= 2 && cross(upper[upper.size() - 2], upper.back(), *p) <= 0)
            upper.pop_back();
        upper.push_back(*p);
    }
    std::vector<Point> hull(lower.begin(), lower.end() - 1);
    hull.insert(hull.end(), upper.begin(), upper.end() - 1);
    return hull;
}

double grid_angle(const std::vector<Point>& poly) {
    std::vector<Point> hull = convex_hull(poly);
    std::vector<double> areas, angles;
    for (std::size_t i = 0; i < hull.size(); ++i) {  // the rectangle lined up with each side
        Point a = hull[i], b = hull[(i + 1) % hull.size()];
        double length = std::sqrt((b.x - a.x) * (b.x - a.x) + (b.z - a.z) * (b.z - a.z));
        double ux = (b.x - a.x) / length, uz = (b.z - a.z) / length;
        std::vector<double> along, across;
        for (Point p : hull) {
            along.push_back(p.x * ux + p.z * uz);
            across.push_back(p.z * ux - p.x * uz);
        }
        areas.push_back((py_max(along) - py_min(along)) * (py_max(across) - py_min(across)));
        angles.push_back(wrap_angle(degrees(std::atan2(uz, ux))));
    }
    double smallest = py_min(areas);
    std::vector<double> ties;  // on a tie, the smallest angle wins
    for (std::size_t i = 0; i < areas.size(); ++i) {
        if (areas[i] <= smallest * (1 + 1e-9)) ties.push_back(angles[i]);
    }
    return py_min(ties);
}

}  // namespace citylayout
