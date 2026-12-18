from itertools import islice

from citylayout.rng import fnv1a64, lot_stream, splitmix64


def test_fnv1a64_known_values():
    assert fnv1a64(b"") == 0xCBF29CE484222325
    assert fnv1a64(b"a") == 0xAF63DC4C8601EC8C
    assert fnv1a64(b"foobar") == 0x85944171F73967E8


def test_splitmix64_known_values_from_state_zero():
    state, first = splitmix64(0)
    _, second = splitmix64(state)
    assert first == 0xE220A8397B1DCDAF
    assert second == 0x6E789E6AA1B965F4


def test_lot_stream_gives_floats_in_zero_to_one():
    values = list(islice(lot_stream(7, "lot_3_-2_1_0"), 1000))
    assert all(0.0 <= v < 1.0 for v in values)
    assert len(set(values)) == 1000


def test_lot_stream_depends_on_seed_and_lot_only():
    first = list(islice(lot_stream(0, "lot_0_0_0_0"), 3))
    assert list(islice(lot_stream(0, "lot_0_0_0_0"), 3)) == first
    assert list(islice(lot_stream(1, "lot_0_0_0_0"), 3)) != first
    assert list(islice(lot_stream(0, "lot_0_0_0_1"), 3)) != first


def test_lot_stream_pinned_numbers_for_the_cpp_node():
    # Recorded from this implementation once the known values above passed. The C++ node must
    # give exactly these.
    assert list(islice(lot_stream(0, "lot_0_0_0_0"), 3)) == PINNED


PINNED = [0.39658006105902976, 0.28206159601987246, 0.9221574415265841]
