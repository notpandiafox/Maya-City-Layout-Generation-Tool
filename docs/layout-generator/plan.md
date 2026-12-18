# Plan: layout generator (draft 1)

> Implements [the layout generator spec](spec.md). The spec says **what** the
> generator must do. This plan says **how** it's built and **why**, so the
> reasoning can be reviewed and not just the result.

## 1. Scope

The pure Python package `citylayout`: `generate(outline, centers, params,
painted_map) -> Layout`, plus its tests, the tooling, CI, and one speed
benchmark run in `mayapy`. Nothing in `citylayout` imports Maya. The Maya
tool, USD export and the C++ node get their own spec and plan later.

Also in scope: the **Maya driver** (T2), developer tooling that lets Claude
start Maya, run code in it, read errors and take screenshots. It isn't part
of the generator, but every later Maya task depends on it.

## 2. Summary of decisions

| Decision | Choice | Why |
|---|---|---|
| Language | Python, standard library only | Spec: pure, runs in `mayapy` 3.13 |
| Tests | pytest | Standard, short tests, good failure output |
| Coverage | coverage.py, 100% lines and branches, gated | Python makes branch coverage cheap; stricter than nudge |
| Style | ruff (lint + format) | One fast tool for both |
| CI | GitHub Actions, Python 3.13 and 3.14 | 3.13 is Maya's; 3.14 is this PC's |
| Speed check | a script run by hand in `mayapy` | Maya can't run on GitHub |
| Per-lot randomness | FNV-1a 64-bit hash of `seed:lot_id`, fed to SplitMix64 | A few lines in both Python and C++, so the C++ node can match exactly. Python's `hash()` and `random` can't promise that |
| Lot clipping | band sweep (5.5) | Exact and fast. The simple corner test is kept in the tests as the checker |
| Driving Maya | local command port + computer use for real mouse work (5.9) | Exact text errors and fast runs through the port; the mouse only where code can't stand in for an artist |

## 3. Repo layout

```
pyproject.toml            package metadata, pytest, coverage and ruff settings
requirements-dev.txt      pytest, coverage, ruff, exact versions
.gitignore .gitattributes
.github/workflows/ci.yml
src/citylayout/
  __init__.py             public names only: generate, Params, PaintedMap, Lot, Box, Layout, LayoutError
  model.py                the frozen dataclasses and LayoutError
  geometry.py             area, centroid, point in polygon, self-crossing check, convex hull, grid angle
  lots.py                 grid frame, blocks, lot clipping, lot ids
  influence.py            falloff, painted map sampling
  rng.py                  FNV-1a + SplitMix64
  generator.py            validates input, then calls the pieces in order
tests/
  reference/              deliberately simple versions used only to check the fast ones
  test_*.py               one file per module, plus test_acceptance.py
bench/bench_generate.py   speed check, run with mayapy
tools/maya_driver/
  start.py                starts Maya with the command port open, waits until it answers
  send.py                 sends Python to the running Maya, prints the result or the traceback
  maya_side.py            loaded inside Maya: runs code, screenshots, presses buttons by name
  smoke.py                the driver's own test, run on this PC
.claude/skills/maya/SKILL.md   how Claude uses the driver (committed)
out/                      screenshots and logs, ignored by git
```

## 4. Toolchain and commands

A virtual environment (`.venv/`, ignored by git) holds the dev tools, so
neither your system Python nor Maya's gets extra packages. Exact tool
versions are pinned in `requirements-dev.txt` in T1.

```bash
# once
python -m venv .venv
.venv/Scripts/python -m pip install -r requirements-dev.txt

# after every change
.venv/Scripts/python -m coverage run -m pytest
.venv/Scripts/python -m coverage report        # fails below 100% lines + branches
.venv/Scripts/python -m ruff check .
.venv/Scripts/python -m ruff format --check .

# speed (T9 on), in Maya's Python
"C:/Program Files/Autodesk/Maya2027/bin/mayapy.exe" bench/bench_generate.py

# Maya driver (T2 on)
.venv/Scripts/python tools/maya_driver/start.py          # opens Maya with the port
.venv/Scripts/python tools/maya_driver/send.py file.py   # or code on stdin
.venv/Scripts/python tools/maya_driver/smoke.py          # the driver's own test
```

These go into `CLAUDE.md`'s feedback loop in T1.

## 5. Internal design

### 5.1 Data shapes
The spec's frozen dataclasses (`Params`, `PaintedMap`, `Lot`, `Box`,
`Layout`) live in `model.py`. Tuples, not lists, so a `Layout` is hashable
and two layouts compare with `==`. That makes the determinism and stability
tests one line each.

### 5.2 The input boundary
`generator.generate()` is the only place that validates. It checks params, the
map and the outline (in that order, cheapest first) and raises `LayoutError`.
Everything after it trusts its input and doesn't check again.

### 5.3 Self-crossing check
The naive check compares every pair of outline edges: about 20,000 pairs for
a 200-point curve, likely 20-40 ms in Python, most of the speed budget.
Instead, sort edges by their left x and only compare edges whose x-ranges
overlap (a sweep). A typical curve then needs a few comparisons per edge. The
naive version stays in `tests/reference/` to check the sweep.

### 5.4 Grid angle
Convex hull (monotone chain), then for each hull edge the area of the
enclosing rectangle aligned to it. The best edge's angle, taken modulo 90°, is
the grid angle in `[0°, 90°)`. Blocks are square, so a grid turned 90° is the
same grid. Ties within `1e-9` of the smallest area pick the smallest angle.

### 5.5 Lots: the band sweep
Rotate the outline into the grid frame (grid lines then run along the axes
through the origin). For each row of lots, a band `z0 ≤ z ≤ z1`:
1. Clip every outline edge to the band and record the x-range it covers.
   These are **blocked** ranges.
2. A lot `[x0, x1]` in that row is inside exactly when it overlaps no blocked
   range and its center is inside the outline.

This is exact. If no outline edge touches the lot's rectangle, the rectangle
is entirely inside or entirely outside, and the center decides which. Cost is
about rows × edges plus the lots, so a few thousand steps instead of a
point-in-polygon test per corner. `tests/reference/simple_clip.py` is the
spec's rule done the slow, obvious way (four corners inside, no edge
crossing), and the tests compare the two.

### 5.6 Lot ids
`lot_{i}_{j}_{a}_{b}`: block column and row `i, j` in the grid frame (can be
negative), lot column and row `a, b` inside the block.

### 5.7 Influence
`falloff = 1 - smoothstep(min(d / radius, 1))` with the nearest center's
distance `d`. The painted map is read with bilinear interpolation, and 0
outside its grid. `influence = clamp(falloff + map, 0, 1)`. With no centers,
the area centroid is used.

### 5.8 Randomness
`rng.lot_stream(seed, lot_id)`: FNV-1a 64 over the UTF-8 bytes of
`f"{seed}:{lot_id}"` seeds SplitMix64. Each draw gives
`(x >> 11) * 2**-53`, a float in `[0, 1)`. Draw 1 decides whether the lot is
built, and draw 2 gives the height jitter. Fixed draws in a fixed order, so
adding a new kind of draw later goes after these and doesn't change cities
that already exist.

### 5.9 The Maya driver
- **Start:** `start.py` runs `maya.exe` with `-command`, which adds
  `tools/maya_driver` to Maya's path, opens
  `commandPort(name="localhost:7001", sourceType="python")` and turns on
  Script Editor logging to `out/maya/script_editor.log`. It waits until the port
  answers. Your Maya prefs and `userSetup.py` are not touched, so a Maya you
  open yourself has no port.
- **Run code:** `send.py` base64-encodes the code and sends one call,
  `maya_side.run("<base64>")`. Inside Maya, `run` executes it in a fresh
  namespace, captures printed output, catches any exception, and returns JSON
  with `ok`, `stdout`, `result` and `traceback`. `send.py` prints it and exits
  with 1 on an error, so a failure is a plain text traceback.
- **Errors from UI callbacks** (a button that fails after a click) land in
  the Script Editor log, which Claude reads directly.
- **See it:** `maya_side.screenshot_viewport(path)` saves a one-frame
  playblast PNG. `maya_side.screenshot_window(path)` grabs the whole Maya
  window, panels and dialogs included. Claude opens the PNGs as images.
- **Press buttons:** `maya_side.click(object_name)` finds a Qt widget by its
  object name and clicks it. The Maya tool's UI later gives its widgets object
  names for exactly this.
- **Real mouse:** for what code can't stand in for, like dragging a locator in
  the viewport, Claude uses computer use: you approve Maya once, then Claude
  takes desktop screenshots and clicks.
- **Stop:** `send.py` with `cmds.quit(force=True)`.

The port only listens on this PC (`localhost`) and closes when Maya closes.
While it's open, any program on this PC could run code in Maya. That's fine
for development, and it's why the port is never added to your normal Maya
startup.

## 6. Tasks, in build order

Each task is one commit. It starts with the tests listed, shows them failing
for the right reason, then adds the code until they pass. A task isn't done
until coverage is 100% (lines and branches), ruff is clean and CI is green.

### T1. Skeleton, tooling and CI
- `pyproject.toml` (src layout, no runtime dependencies), `requirements-dev.txt`
  with pinned versions, `.gitignore`, `.gitattributes` (LF line endings),
  `.github/workflows/ci.yml` (3.13 and 3.14: ruff, format check, pytest
  with coverage).
- `model.py`: the dataclasses and `LayoutError`, with the spec's defaults.
- **Test first:** importing `citylayout` imports no `maya` module, and the
  `Params` defaults equal the spec's table.
- **Prove the gate works:** on a throwaway branch, add an untested function
  and confirm CI goes red, then delete the branch.
- `CLAUDE.md`: the commands from section 4.

**Done when:** CI is green on GitHub, and the throwaway branch went red.
*Why first:* a gate added later means fixing many failures at once, and a gate
that never failed might be measuring nothing.

### T2. Maya driver
- `tools/maya_driver/` (section 5.9), `out/` in `.gitignore`, and
  `.claude/skills/maya/SKILL.md` saying how to start Maya, send code, read
  the log, take screenshots, stop Maya, and when to switch to computer use.
- **Test first:** `smoke.py`, written and run before the driver exists, so
  it fails. It starts Maya and checks that:
  - `1 + 1` comes back as `2`,
  - `print("hi")` comes back in `stdout`,
  - `raise ValueError("boom")` comes back as a traceback naming
    `ValueError`, and `send.py` exits with 1,
  - a NURBS circle can be created and its shape found,
  - a viewport screenshot and a window screenshot are saved as non-empty PNGs,
  - Maya quits when told to.
- **Prove computer use works:** approve Maya once, then take one desktop
  screenshot of the open Maya window.
- The driver is developer tooling, not the generator, so it's left out of the
  coverage gate (like nudge's tools). `smoke.py` is its test, and it runs on
  this PC, since Maya can't run on GitHub.

**Done when:** `smoke.py` passes against a real Maya 2027, Claude has looked
at both screenshots, and the computer use screenshot worked.
*Why second:* every Maya check after this, starting with the speed check,
runs without you copying anything.

### T3. Geometry and outline checks
- `geometry.py`: signed area, area centroid, point in polygon, segment
  crossing, the sweep self-crossing check.
- **Tests first:** hand-checked cases (square, triangle, L-shape, bow-tie,
  zero-area outline, under 3 points). The sweep agrees with the naive
  reference on 500 random polygons (fixed seed).
- **Mutation check:** break the sweep's overlap test and confirm a test fails.

**Done when:** all of the above pass and the gates are clean.
*Why now:* everything else stands on these, and they're easy to check by hand.

### T4. Params and painted map
- Validation of every rule in the spec's "Bad input", and `PaintedMap`
  sampling.
- **Tests first:** one test per rule. Edges are allowed: `min_height ==
  max_height`, `min_density` 0 and 1, `gap` just under half a lot. Bilinear
  values at cell corners and midpoints, and 0 outside the map.

**Done when:** every "Bad input" rule raises `LayoutError` with a message
naming the bad value.

### T5. Grid angle
- Convex hull and the min-area rectangle angle in `[0°, 90°)`.
- **Tests first:** an axis-aligned rectangle gives 0°. Rotated by 30° gives
  30°, and by 120° gives 30° too. A square's tie rule. Rotating any outline by
  φ shifts the angle by φ, modulo 90°.

### T6. Blocks and lots
- `lots.py`: grid frame through the origin, blocks, the band sweep, lot ids.
- **Tests first:** every lot inside the outline for a square, an L-shape and a
  rotated rectangle. The band sweep keeps exactly the lots the simple
  reference keeps on 300 random polygons (fixed seed). Lots sit inside their
  blocks and streets have `street_width`. Lot ids are unique and stable. A
  tiny outline gives no lots and no error.
- **Mutation check:** drop step 1 of the band sweep and confirm the reference
  comparison fails.

### T7. Influence
- **Tests first:** falloff is 1 at a center, 0.5 at half the radius, and 0 at
  and beyond the radius. It never rises with distance. Map +1 gives
  influence 1, and -1 at a center gives 0. No centers equals one center at the
  centroid.

### T8. Boxes and `generate()`
- `rng.py`, boxes (built or not, height, rotated footprint) and
  `generator.generate()`.
- **Tests first:** known first numbers from `lot_stream(0, "lot_0_0_0_0")`,
  pinned so the C++ node can be checked against them later. Then every
  remaining acceptance criterion in `test_acceptance.py`: footprints inside
  the outline and inside their block with no overlaps, heights in range, height
  never rising with distance (jitter 0, density 1), nothing beyond the radius
  at `min_density = 0`, painted ±1, stability when a center moves,
  determinism, a different seed differs, and rotation (comparing shapes, since
  lot ids can change when the angle wraps past 90°).
- **Mutation check:** share one random stream across all lots and confirm the
  stability test fails.

### T9. Speed
- `bench/bench_generate.py`: a 200-point outline sized to about 500 lots,
  generated 50 times in `mayapy`, reporting the median. It exits with an
  error if the median is 50 ms or more.
- If it's too slow, profile, fix the slowest part, and record before and
  after in the commit message.

**Done when:** the median is under 50 ms in `mayapy` on this PC.

## 7. Testing strategy

| Kind | Examples | When |
|---|---|---|
| Hand-checked | areas, angles, falloff values, bad inputs | every change, CI |
| Reference comparison | sweep vs naive crossing check, band sweep vs simple clip | every change, CI |
| Properties | inside outline, no overlap, ranges, stability, rotation, determinism | every change, CI |
| Mutation checks | T3, T6, T8, each recorded in the commit message | once, by hand |
| Speed | 500 lots under 50 ms | by hand in `mayapy`, from T9 |
| Maya driver smoke | run code, catch an error, screenshots, quit | on this PC, from T2, after any driver change |

Random tests use a fixed seed, so a failure always reproduces.

## 8. CI

`.github/workflows/ci.yml` runs on every push and pull request on Ubuntu with
Python 3.13 and 3.14: install `requirements-dev.txt`, `ruff check`,
`ruff format --check`, `coverage run -m pytest`, `coverage report` (fails
under 100%).

## 9. Risks

- **Points exactly on the outline.** A lot corner landing exactly on a curve
  sample counts as outside, the same in the sweep and the reference. Edge
  cases get their own tests in T6.
- **Speed in pure Python.** The design keeps the expensive parts near-linear.
  If T9 still misses, the first suspect is the self-crossing check, which the
  Maya tool could skip when the curve hasn't changed.
- **Maya pop-ups block the driver.** A first-run dialog (licensing, a
  "what's new" window, a crash-recovery prompt) can stop Maya before the port
  opens. `start.py` gives up after a timeout and says so, and Claude takes a
  computer use screenshot to see what's on screen.
- **C++ matching Python exactly.** Floats can differ in the last digit. That
  can flip a lot that sits exactly on the build threshold. It's handled in the
  C++ node's own spec, and the pinned random numbers from T8 make that check
  possible.

## 10. Definition of done

- Every acceptance criterion in the spec passes (section 12).
- Coverage is 100% for lines and branches, ruff is clean, CI is green on
  3.13 and 3.14.
- The speed check passes in `mayapy`.
- The Maya driver's smoke test passes, and Claude can check Maya without you.
- `CLAUDE.md` lists the commands, the driver's included.

## 11. Changes to the spec

- **Proposed:** the grid angle is taken modulo 90°, in `[0°, 90°)`. Square
  blocks make "long side" and "short side" give the same grid, so this
  changes no city. It makes the angle and lot ids well defined, and it shrinks
  the "grid can flip" concern to cases where the smallest rectangle itself
  changes.

## 12. Acceptance criteria → tasks

| Acceptance criterion | Task |
|---|---|
| Footprints inside the outline (square, L, rotated) | T6, T8 |
| Inside its block, no overlaps | T6, T8 |
| Heights in range | T8 |
| Height never rises with distance | T7, T8 |
| Nothing beyond the radius at `min_density = 0` | T8 |
| Painted +1 and -1 | T7, T8 |
| Stability when a center moves | T8 |
| Rotation | T5, T8 |
| Lot ids unique and stable | T6 |
| Determinism, seeds differ | T8 |
| No centers equals the centroid | T7 |
| Bad input raises `LayoutError` | T3, T4 |
| No Maya import | T1 |
| Speed in `mayapy` | T9 |
