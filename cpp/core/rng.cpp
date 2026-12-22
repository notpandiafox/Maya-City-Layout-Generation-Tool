// src/citylayout/rng.py: FNV-1a 64 of "seed:lot_id" seeds a SplitMix64 stream.
#include "citylayout.hpp"

namespace citylayout {

std::uint64_t fnv1a64(std::string_view data) {
    std::uint64_t h = 0xCBF29CE484222325u;
    for (unsigned char byte : data) {
        h = (h ^ byte) * 0x100000001B3u;
    }
    return h;
}

std::pair<std::uint64_t, std::uint64_t> splitmix64(std::uint64_t state) {
    state += 0x9E3779B97F4A7C15u;
    std::uint64_t z = state;
    z = (z ^ (z >> 30)) * 0xBF58476D1CE4E5B9u;
    z = (z ^ (z >> 27)) * 0x94D049BB133111EBu;
    return {state, z ^ (z >> 31)};
}

LotStream::LotStream(std::int64_t seed, std::string_view lot_id)
    : state_(fnv1a64(std::to_string(seed) + ":" + std::string(lot_id))) {}

double LotStream::next() {
    auto [state, value] = splitmix64(state_);
    state_ = state;
    return static_cast<double>(value >> 11) * 0x1p-53;
}

}  // namespace citylayout
