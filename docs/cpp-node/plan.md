# Plan: C++ node

> Implements [the C++ node spec](spec.md). **Draft 2, approved.** Draft 2 records C8's
> saved-scene spike, and C8 now waits for M12.

### 1. Scope
The C++ core in `cpp/core/`, the CLI in `cpp/cli/`, and the Maya node in `cpp/node/`. Tests are
written in pytest and treat the Python generator as the reference. There is one small seam in the
Maya tool: `scene._layout` reads the node's outputs when the C++ node is loaded. Nothing in
`src/citylayout/` changes.

### 2. Decisions

| Decision | Choice | Why |
|---|---|---|
| Core layout | One `.cpp` per Python module: `geometry`, `lots`, `influence`, `rng`, `model`, `generator`, plus `citylayout.hpp` | A reviewer can read each file next to its Python original line by line, which "copy the arithmetic" needs |
| Errors | `LayoutError : std::runtime_error`, with the same message text as Python | The tests compare strings exactly. This is stronger than "names the same value" and just as easy |
| Python float text in messages | `py_repr(double)`: shortest digits from `std::to_chars`, laid out by Python's `repr` rules (exponent when below 1e-4 or at 1e16 and above, `.0` on whole numbers, `inf`, `nan`) | Messages contain values such as `got 20.0` |
| Type errors (`must be a pair of numbers`) | Not ported | C++ inputs are typed. The CLI turns non-numbers away itself |
| How the tests reach C++ | `citylayout_cli`: JSON lines on stdin (one city per line), one layout or `{"error": ...}` per line on stdout. `citylayout_cli rng <seed> <lot id>` prints the first draws | One process handles all 300 cities. The Python generator stays the only source of expected numbers |
| JSON | A minimal reader and writer in `cpp/cli/json.hpp`. Numbers are written with `%.17g` | The spec allows no dependencies. The core never sees JSON |
| C++ tests | `tests_cpp/` (pytest), run in a new `cpp` CI job. `conftest.py` finds the CLI from `CITYLAYOUT_CLI` or `build/`, and **fails** when it's missing (it never skips) | Same pattern as `tests_usd/`. The main job's `testpaths = ["tests"]` doesn't change |
| Shared test city | Move `_city()` and `_as_data()` from tests/test_cpp_reference.py into tests/helpers.py | The golden check and the C++ check use one definition |
| Random cities | `tests_cpp/cities.py`: 300 from `random.Random(2027)`: wobbly star outlines at random turns, 0–4 centers, random Params in range, half with a map, half with a given angle | Spec acceptance. The same seed always gives the same cities |
| C++ coverage | `gcovr`, 100% of `cpp/core/` lines in the Linux job. Branches aren't measured | Matches the project's coverage bar. Branch counts in C++ include compiler-made exception paths, so they're noise |
| Build | One root `CMakeLists.txt`. `CITYLAYOUT_NODE` is ON only when the Maya devkit is found (`MAYA_LOCATION`, or `C:/Program Files/Autodesk/Maya2027`, which has `include/maya` and `lib/OpenMaya.lib`) | Linux CI builds only the core and CLI |
| Flags | GCC: `-ffp-contract=off -fno-fast-math`. MSVC: `/fp:precise`, never `/fp:fast` or `/fp:contract` | Spec req 12 |
| Build tools | `requirements-cpp.txt`: pinned `cmake`, `ninja`, `gcovr` from pip | Nothing is installed by hand except Visual Studio |
| Local compiler before VS | MinGW g++ 12.2, already on this PC, for C1–C6 | Core work can start before Visual Studio is installed. Windows CI uses MSVC |
| Maya compiler | Build Tools for Visual Studio 2022, latest 17.14.x (toolset v143), "Desktop development with C++", Windows SDK 10.0.22621 or newer. Not Visual Studio 2026 | Autodesk's Maya 2027 devkit requirements page asks for VS 2022 17.8.3 or higher. Its Maya 2027 API Update guide (Mar 2026) lists 17.14.13. Its VFX Platform alignment page lists SDK 10.0.22621+. 17.14.x meets all three. No page names a toolset; v143 is what every VS 2022 ships. Checked 2026-12-21 |
| Node outputs | `ok` (bool), `error_message` (string; every Maya node already has a `message` attribute), `angle`, `fit_angle`, `lot_ids` (string array), `lot_corners` (8 doubles per lot), `lot_influence`, `box_lot_ids`, `box_centers` (2 per box), `box_widths`, `box_depths`, `box_heights`, `blocks` (8 per block). Not storable | Not storable means a scene saved with either node has only the inputs, which keeps the two nodes swappable |
| Node inputs | Exactly the Python node's attributes, same names and types (src/citymaya/node.py). A test compares `listAttr` of the two | Spec req 9 |
| Units | Curve points and centers go through `MDistance::internalToUI`, as `_sample` and `cmds.getAttr` do in Python | The API works in cm whatever the scene's unit is |
| Curve sampling | `MFnNurbsCurve` on the `outline` plug's data, 200 params from the knot domain, the same formula as `rules.sample_params` | Spec req 6. C7 checks that the points equal Python's `outline(city)` exactly |
| Bad input | `compute` catches `LayoutError`, sets `ok` false and `error_message`, and leaves the other outputs as they were | Spec req 5 |
| Seed | `int32` in the node (a Maya `kInt`), `int64` in the core and CLI | `shortcut:` seeds past int64 aren't ported. Upgrade if Params ever allows them |

### 3. Layout

```
CMakeLists.txt               core, cli, and the node when the devkit is found
requirements-cpp.txt         cmake, ninja, gcovr (pinned)
cpp/core/                    citylayout.hpp, model/geometry/lots/influence/rng/generator.cpp
cpp/cli/                     main.cpp, json.hpp (test tooling)
cpp/node/                    plugin.cpp, CityLayoutNode.cpp: attributes, compute, sampling
tests_cpp/                   conftest.py, cities.py, test_*.py (CI: Linux GCC, Windows MSVC)
bench/bench_cpp.py           the two speed targets, through `citylayout_cli bench`
build/                       never committed. The .mll goes to build/plug-ins/
```

Reused as is: `generate`, `Params`, `PaintedMap`, `rng.fnv1a64`/`splitmix64` as reference;
`rules.sample_params`; the bench city in `bench/bench_generate.py`; `live.py` unchanged;
`tools/maya_driver/` for GUI checks.

### 4. Tasks, in build order
One commit each, test first, and I stop for you after each one.

**C1. Harness.** `CMakeLists.txt` with an empty core and a CLI that answers every line with
`{"error": "not built"}`, `requirements-cpp.txt`, a `cpp` CI job (matrix: `ubuntu-latest` GCC and
`windows-latest` MSVC; build, `pytest tests_cpp`, gcovr on Linux), and `tests_cpp/conftest.py`.
*Tests:* the CLI runs and answers one line per city. A missing CLI fails the run.

**C2. Numbers that must match to the bit.** `rng` (FNV-1a 64 of `"{seed}:{lot id}"`,
SplitMix64, `(x >> 11) * 2^-53`), `wrap_angle` (`fmod`, then `+90` when negative), degree and
radian conversion, `py_repr`.
*Tests:* the draws equal Python's `lot_stream` for 1,000 seeds and ids, compared exactly.
`py_repr` equals `repr` on edge values (whole numbers, 1e-5, 1e16, -0.0, inf, nan).

**C3. Bad input.** `check_params`, `check_map`, `parse_outline` (distinct points within the
tolerance, crossing, no area, too large), angle not finite, more than 100,000 cells.
*Tests:* one case per rule in the generator spec's "Bad input". The CLI's message equals the
`LayoutError` text exactly.

**C4. Grid and lots.** `grid_angle` (smallest enclosing rectangle) and `place_lots`, giving the
blocks and the lots' ids and corners.
*Tests:* the golden city's angle, blocks and lots match tests/golden/layout.json. The 300
cities' blocks and lots match Python.

**C5. Influence and boxes.** `influence` with the painted map, and the box rule in `generate`.
This gives the whole layout.
*Tests:* the golden file matches in full, and all 300 random cities match to 1e-9 with the same
ids in the same order (spec acceptance 1–2). gcovr reports 100% of `cpp/core/` lines.

**C6. Core speed.** `citylayout_cli bench <lots>` times `generate` in-process.
`bench/bench_cpp.py` builds the bench city at about 500 and about 5,000 lots (a smaller
`block_size`).
*Tests:* the median is under 2 ms and under 20 ms, in a Release build on this PC.

**C7. The node.** *Needs Visual Studio 2022, which you install: the version in section 2's
"Maya compiler" row, the one Autodesk lists for Maya 2027.* `cityLayout.mll`: the Python node's
attributes, the outputs in section 2, and `compute`, which samples the curve, reads centers,
settings and map, and runs the core.
*Tests (mayapy, C++ plug-in loaded by hand):* `listAttr` equals the Python node's. A circle
and one center give outputs equal to Python `generate()` on the same sampled points, and the
sampled points equal `scene.outline()`. Moving a center or a CV, or changing a setting, changes
the outputs with no other call. A bad setting gives `ok` false and keeps the last good layout.

**C8. Swap in.** *Waits for Maya task M12 and USD task U9, so the Maya tool is finished.*
The spike found that a saved scene names the plug-in that registered its node, so after loading the
`.mll`, `cityLayoutPlugin.py` marks itself required too (`pluginInfo -edit -writeRequires true`),
and Maya tries both when the scene opens. `citylayout.mod` adds `build/plug-ins` to
`MAYA_PLUG_IN_PATH`, so where the `.mll` is built Maya finds it by name and the open shows no error.
`cityLayoutPlugin.py` loads `build/plug-ins/cityLayout.mll` when it exists (`CITYLAYOUT_NODE=python`
forces the Python node). `scene._layout` builds a `Layout` from the outputs when the node has `ok`,
and raises `CityError(message)` when `ok` is false. Refit grid and Create city use `fit_angle`.
`tools/maya_tests.py` runs `tests_maya/` once per node and combines coverage. `bench_maya.py` runs
on the C++ node.
*Tests:* the whole Maya suite passes on both nodes. A scene saved with each node opens with the
other and gives the same boxes. Each saved scene opens with only the Python plug-in available (no
build), as the Python node with its settings. A real drag updates boxes in the GUI (Maya driver
screenshot). The live update is under 100 ms.

### 5. How it fits the other plans

| C++ task | Waits for | Can run alongside |
|---|---|---|
| C1–C6 | nothing | M7–M10, U8, U9 (different files) |
| C7 | Visual Studio installed | M7–M10 |
| C8 | C7, M12, U9 | — |

### 6. Done when
Every acceptance criterion in the spec has a passing test, all CI jobs are green on both
compilers, the mayapy suite passes on both nodes, and the speed checks pass.

### 7. Risks
- **`cos`, `sin`, `atan2` differ in the last digit** between MSVC, GCC and Python's C library.
  The 300 cities are the check. If one lot flips on a threshold, the core uses the same tolerance
  as Python and the test reports that city. A wider tolerance needs your OK.
- **`requires` in saved scenes**, settled by C8's spike: a scene names both plug-ins, so it
  opens as either node, in `.ma` and `.mb`. What's left: a scene saved with the C++ node, opened
  on a machine with no build, prints one "Plug-in "cityLayout" was not found" error and then opens
  as the Python node.
- **Sampling from plug data versus a DAG path** may differ in the last bit. C7 compares the
  points exactly. If they differ, Python's `outline()` switches to the plug's data.
- **MSVC isn't installed yet.** C1–C6 use MinGW locally and MSVC on GitHub, so a difference
  between compilers first shows up in CI.
