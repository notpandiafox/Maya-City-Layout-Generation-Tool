# Spec: C++ node

> Derived from [docs/intent.md](../intent.md), [the generator spec](../layout-generator/spec.md)
> and [the Maya tool spec](../maya-tool/spec.md). Covers the C++ version of the generator and
> the Maya node that runs it.
> **Draft 2, approved.** Draft 2 fills in live update (req 8) from Maya task M4, adds the
> `blocks` and `fit_angle` outputs (req 5), and says which plug-in loads which node (req 9).
> **Draft 3, approved.** Req 9 follows C8's spike on what a saved scene names.

### Overview
Two parts, kept apart so most of it is tested without Maya:
- **Core:** a C++17 library with no Maya in it that does exactly what `generate()` does. The
  Python generator stays as its reference.
- **Node:** a Maya plug-in node, `cityLayout`, that takes over from the Python node: same name,
  same type id, same attributes. It reads its inputs, runs the core, and puts the layout on
  output attributes. The Maya tool's drawing code reads those instead of calling `generate()`.

### Core
1. `generate(outline, centers, params, map, angle)` returns the same lots and boxes as the Python
   generator: same lot ids and box ids in the same order, and every number within `1e-9`. It
   follows "What the C++ node copies" in the generator spec.
2. Bad input gives an error naming the same bad value as Python's `LayoutError` for each rule
   in the generator spec's "Bad input".
3. A small command-line program, `citylayout_cli`, reads a city as JSON on stdin and writes the
   layout as JSON. Tests compare it with the Python generator. It's test tooling, not part of
   the tool.

### Node
4. **Inputs:** the curve's world-space shape, an array of center positions, the painted map
   (origin, cell size, values), and one attribute per setting, the same ones as the Python node.
5. **Outputs:** the grid angle, the blocks' corners (the street ground is drawn from them), and
   per lot its id, corners and influence, and per box its lot id, center, width, depth and
   height. Each box's turn is the grid angle. Plus `fit_angle`, the angle `generate()` would
   pick for the outline now (Create city and Refit grid use it). Plus `ok` and `error_message`: on
   bad input `ok` is false, `error_message` says why, and the outputs keep the last good layout
   (Maya tool spec req 4).
6. The curve is sampled with the same Maya API calls and parameters as the Python Maya tool, so
   both see the same outline.
7. It computes only when an input changes, and never edits the scene itself.
8. **Live update:** the same as with the Python node (Maya tool task M4): a dirty callback on
   the node marks the city, and a timer redraws it during the drag. The redraw reads the node's
   outputs, which runs the compute and cleans the inputs, so the next edit marks it again.

### Python and C++ side by side
9. Both nodes register as `cityLayout` with the same type id, so a scene saved with one opens
   with the other. Only one is loaded at a time. `cityLayoutPlugin.py` stays the one plug-in
   that artists load: it loads the built C++ plug-in when there is one, and registers the
   Python node otherwise. Either way it starts live update. A saved scene names it, and the
   C++ plug-in too when that made the node, so it opens with whichever is there.
10. Nothing in the Maya tool's buttons, placements or USD export changes when the C++ node is
    in use.

### Build
11. CMake. MSVC from Visual Studio 2022 (the compiler Autodesk lists for Maya 2027; the plan
    confirms the exact version) for the node; the core also builds with GCC.
12. Floating-point contraction off, no fast-math, on every compiler.
13. Build output goes to `build/`, never committed. The module file points at it.

### Non-functional
- **Speed:** the core lays out a 500-lot city in under 2 ms, and a 5,000-lot city in under
  20 ms. That's the start of the "big cities" the intent defers.
- No dependencies beyond the C++ standard library and the Maya devkit.

### Acceptance criteria
- The core matches `tests/golden/layout.json`.
- The core matches the Python generator on 300 random cities (fixed seed), with and without a
  given angle and painted map.
- Each bad input in the generator spec gives an error naming the same value.
- In CI, the core builds and passes both checks on Linux (GCC) and Windows (MSVC).
- In Maya, the node's outputs for a circle curve and one center match Python `generate()` on
  the same sampled points.
- Moving a center or a curve CV or changing a setting changes the outputs without any other
  call, and a bad input keeps the last good layout with `ok` false.
- A scene saved with the Python node opens with the C++ node and gives the same boxes, and the
  other way round.
- The Maya tool's tests pass with the C++ node loaded.
- Both speed targets are met.

### Resolved open questions
| Question | Decision |
|---|---|
| C++ standard | C++17: what the Maya 2027 devkit is built for |
| Type id | From Autodesk's local-use range (`0x0007F000`-`0x0007FFFF`), set in the Python node |
| Where it lives | `cpp/core/`, `cpp/node/`, `cpp/cli/` |

### Out of scope
Drawing boxes in the viewport (the node outputs data), road meshes, bending streets, USD
writing in C++, macOS and Linux builds of the node.

### Flagged concerns
- **`cos`, `sin`, `atan2` can differ in the last digit** between compilers. The generator's
  tolerance keeps that from changing which lots exist, but a lot right on a build threshold
  could still flip. The 300 random cities are how we'd find out.
- **The node can't build on GitHub:** the Maya devkit isn't on CI. CI covers the core; the node
  is checked on this PC with `mayapy`.
- **Visual Studio is a prerequisite** you install. Nothing is built until the plan's first task.
