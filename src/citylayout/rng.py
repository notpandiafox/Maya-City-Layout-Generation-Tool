"""Per-lot random numbers: FNV-1a 64 of "seed:lot_id" seeds a SplitMix64 stream.

Both are a few lines in C++ too, so the C++ node can give exactly the same numbers.
"""

MASK = (1 << 64) - 1


def fnv1a64(data):
    h = 0xCBF29CE484222325
    for byte in data:
        h = ((h ^ byte) * 0x100000001B3) & MASK
    return h


def splitmix64(state):
    """One SplitMix64 step: (next state, 64-bit output)."""
    state = (state + 0x9E3779B97F4A7C15) & MASK
    z = state
    z = ((z ^ (z >> 30)) * 0xBF58476D1CE4E5B9) & MASK
    z = ((z ^ (z >> 27)) * 0x94D049BB133111EB) & MASK
    return state, z ^ (z >> 31)


def lot_stream(seed, lot_id):
    """Endless floats in [0, 1) that depend only on the seed and the lot id."""
    state = fnv1a64(f"{seed}:{lot_id}".encode())
    while True:
        state, value = splitmix64(state)
        yield (value >> 11) * 2.0**-53
