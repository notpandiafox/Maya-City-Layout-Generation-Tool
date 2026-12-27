# Plan: road and sidewalk meshes

> Implements [the road meshes spec](spec.md). **Draft 1, approved.**

### 1. Measured first
Timed in `mayapy` on this PC with throwaway scripts, on simple stand-in shapes, for the piece
count of the 530-lot benchmark city (625). No viewport drawing is included.

| Step | Time |
|---|---|
| Live update today (Python node) | 37.6 ms |
| Move and show 625 pieces (OpenMaya) | 12 ms |
| Rebuild all 7 kit meshes with colors (450 faces each) | 11 ms |
| Add a generated piece | 0.7 ms each, 430 ms for all 625 |
| Add a copy of a swapped asset's stage shape | 1.9 ms (OpenMaya) to 7.6 ms (`cmds`) each |
| Update 630 swapped pieces in **one** stage shape | 6 ms |

- A normal update should land near 50 ms, or 60 ms when a road setting changes. Both are estimates.
- **The tight case** is a drag that adds a row: about 60 new pieces is about 42 ms more, close to
  the 100 ms limit. R1 measures it for real.
- Swapped shapes can't be a stage shape per piece. They share one stage shape.

**R1, in the real Maya window** (Maya 2027.3, the benchmark city, C++ node, stand-in shapes close to
the real kit). The outline grew by half over 5 s while live update redrew by itself, two runs each:

| Roads drawn as | Frames per second | Median update | Worst update | Updates over 100 ms |
|---|---|---|---|---|
| No roads (today) | 18 to 22 | 31 to 32 ms | 53 to 132 ms | 1 of about 200 (three runs) |
| A transform per piece (spec rule 14) | 4 | 83 to 85 ms | 128 to 133 ms | 14 of 56 |
| One in-memory stage | 12 to 13 | 43 to 44 ms | 65 to 66 ms | 0 of 117 |

- **A transform per piece misses the limit** once the city grows: a new piece costs about 3 ms in the
  window, against 0.7 ms headless, and drawing slows down too. Headless, neither way went over
  100 ms, so `bench_maya.py` alone can't catch this.
- Moving a center adds no pieces, and is fine either way: about 38 ms with transforms and 28 ms with
  one stage.
- A drag fast enough to add whole rows in one step passes 100 ms even with no roads (median 103 ms),
  from adding boxes. That's outside this phase.
- **The stage draws in the right place**, colors included.
- **Picking:** a reference override on the group doesn't stop USD prims from being picked. Setting
  `mayaSelectability` to `off` on the stage's root prim does, for clicks and selection boxes.
- **Saving:** Maya opens a "Save USD Options" dialog for the in-memory stage, even with its layers
  locked. Setting `stageCacheId` to -1 in a `kBeforeSaveCheck` callback and back in `kAfterSave`
  avoids it, and leaves no stage data in the scene file.
- A `PointInstancer` with no instances logs a warning on every redraw, so only shapes in use get one.
- **Not tested:** a drag with a real mouse. Maya ignored simulated mouse events, so a timer moved the
  curve. R8's GUI check covers it.

### 2. Decisions

| Decision | Choice | Why |
|---|---|---|
| Where the geometry lives | `src/citylayout/roads.py` (settings, pieces) and `road_kit.py` (meshes) | Pure Python in CI, used by both Maya and USD. `generate()`, `Params` and the C++ core don't change |
| Settings | `RoadParams`, a frozen dataclass. `check_roads` refuses bad values, `fit_roads` cuts big ones | Same pattern as `Params` and `check_params` |
| Piece | `Piece(name, shape, center, turn)` | All that Maya or USD needs to place one |
| Kit mesh | `KitMesh(points, counts, connects, parts)`, with one part name per face | Colors and `GeomSubset`s both come from `parts` |
| Shape names | `block`, `street`, `corner`, `tee`, `diagonal`, `inner_corner`, `cross` | One, two side by side, two opposite, three and four blocks |
| Grid position of a block | Its center turned back by the grid angle, divided by the pitch and rounded | `Layout` needs no new field, so both nodes and the golden file stay as they are |
| Matching edges | Every road face row comes from one cross-section function | Pieces meet at the same points by construction |
| Cross-section | Two gutters, and nine equal stripes between them, the middle one split in two | Five stripes painted make the zebra. The split gives the stop line an edge at mid-road |
| Crown at an intersection | `a + b - a*b/crown`, where `a` and `b` are the two streets' crowns, each fading to 0 toward a side with no street | Equals each street's own curve at its edge, and never rises above `crown_height` |
| Finding pieces in Maya | A `piece` attribute plus the kit shape it instances | M16's rule for boxes, so a copy is ignored with a warning |
| A piece that changes shape | Same transform, its instanced shape replaced (a tee becomes a cross when the city grows) | The name stays the same (spec rule 6) |
| When to rebuild the kit | A text key of the fitted settings, stored on the kit group | Survives save, reopen and undo |
| Not picked in the viewport | `cityStreets` drawn as a reference (`overrideDisplayType` 2) | A Maya setting; one attribute covers every piece |
| Showing swapped shapes | One stage shape, `cityRoadAssets`, on a stage in memory with a `PointInstancer` per swapped shape. The generated pieces of that shape are hidden | See section 1 |
| Where a swap is stored | One text attribute per shape on the city, such as `road_cross` | Setting it is the undo step, and live update redraws from it |

### 3. Layout

```
src/citylayout/roads.py       RoadParams, check_roads, fit_roads, Piece, pieces(layout, ...)
src/citylayout/road_kit.py    KitMesh, kit(params, roads): the seven meshes; part colors
src/cityusd/streets.py        streets.usda from the kit and pieces
src/cityusd/placements.py     the swap overrides on kit shapes
src/citymaya/draw_roads.py    kit meshes and pieces in Maya
src/citymaya/road_assets.py   swap, reset, and the stage that shows them
tests/test_roads.py, test_road_kit.py          CI
tests_usd/test_streets.py, test_road_swap.py   CI and mayapy
tests_maya/test_roads.py, test_road_swap.py    mayapy, on both nodes
```

Changed: `node.py`, `scene.py`, `draw.py`, `export.py`, `ui.py`, `rules.py`, `cityusd/city.py`,
`tools/regenerate.py`, `cpp/node/plugin.cpp` (attributes only), and `pyproject.toml` (the two new
Maya-only files). Deleted once unused: `ground_faces()`, `draw._ground`, `draw.streets` and their
tests.

Reused: `draw._undo_off`, `_linked`, `_mesh` and `_show`; `read_asset` from `cityusd/assets.py`
(M17: an asset's size, units and up axis); `cityusd.placements._asset_path`; `stage.city_layer`; the
bench city in
`bench/bench_generate.py`; `tools/maya_driver/`.

### 4. Tasks, in build order
On branch `road-meshes`, in its own worktree, cut from `main` once `maya-tool` (M16 to M18) and
`docs-road-meshes` are merged. One commit each, test first, stopping for you after each one.

**R1. Spike in the real Maya window.** Throwaway code; only this plan changes.
- Drag the curve so rows of pieces appear and disappear.
- Show swapped shapes through one in-memory stage. Check that they draw in the right place, follow
  a drag, can't be picked, and don't make Maya ask to save USD edits.

*Done when:* section 1 has the measured numbers. If a drag misses 100 ms or the stage doesn't
work, I stop and bring you the options.

**R2. Settings and pieces.** `RoadParams`, `check_roads`, `fit_roads` and `pieces()` (spec rules
2 to 7).
*Tests:* every block has four streets and four intersections with no duplicates, on a square, an
L-shaped and a turned outline; each of the five intersection shapes, at every turn; names don't
change when the outline grows; turning the grid turns the pieces; negative, infinite and `nan`
values are refused by name; each too-big value is cut to its limit; an empty layout has no pieces.

**R3. Street and block meshes.** The cross-section, street, sidewalk, curb and ground (rules 1, 8,
10, 13).
*Tests:* no point above y = 0; crown highest in the middle, gutters lowest; upward faces point up
and curbs face the road; `corner_radius` 0 gives square corners with no zero-area face; no box
stands past the curb, over a range of `gap` and `corner_radius`.

**R4. Intersection meshes.** All five shapes, unpainted (rules 9, 10).
*Tests:* along every shared edge of a whole city, both pieces have the same points; the pieces' area
seen from above equals the area the streets and blocks cover, so nothing overlaps or is missing; the
crown never passes `crown_height`; the same checks on tiny blocks and streets.

**R5. Painted lines.** Crosswalks and stop lines (rules 11, 12).
*Tests:* one crosswalk and one stop line per street on each shape; the stop line is on the arriving
side; painting changes parts, not the surface; at least a fifth of a short block stays plain street.

**R6. streets.usda.** The kit as `class` prims, pieces as instanceable references, colors,
`GeomSubset`s and the settings as custom data (rules 19 to 22). `write_city` and `write_layout` take
`RoadParams`. USD spec rule 7 is updated.
*Tests:* composed pieces match `pieces()` and `kit()`; subsets cover every face once; no composition
errors; two writes give the same bytes; a road setting leaves `layout.usda` and `placements.usda`
byte-identical.

**R7. Settings on both nodes.** The five settings on the Python and C++ nodes, passed to the export
and the regenerate (rule 18).
*Tests (mayapy, both nodes):* the attribute lists match; changing one marks the city for redraw and
changes no lot or box; a negative one keeps the last good city and warns; the regenerate writes the
same `streets.usda` as the export.

**R8. Pieces in Maya.** The kit group and pieces replace the flat ground, live (rules 14 to 17). The
old ground code goes, and Maya spec req 1 is updated.
*Tests (mayapy, both nodes):* Maya's pieces match `pieces()` after create, a curve edit and a
setting change; a tee that becomes a cross keeps its transform; the kit is rebuilt only when its
settings change; redraws add no undo steps; a deleted kit mesh or group is refused; a copied piece is
ignored with a warning; save and reopen. *GUI:* a drag, a screenshot, and a selection box over the
city that picks only boxes.

**R9. Swaps in USD.** `write_city` takes `{shape: asset}` and writes the overrides to
`placements.usda` (rules 25, 30).
*Tests:* every piece of the shape shows the asset and no other piece does; a cm, Z-up asset has its
true size; `streets.usda` is byte-identical with and without a swap; a regenerate leaves
`placements.usda` byte-identical, and the swap returns after its shape was out of use;
`read_placements` still returns only placements.

**R10. Swaps in Maya.** The seven attributes on both nodes, swap and reset, the shared stage, and the
size warning (rules 23, 24, 26 to 29).
*Tests (mayapy, both nodes):* the assets stand where the pieces do, at true size; reset and one undo
bring the generated shape back; the warning fires just over 1% and not just under, and again after a
setting change; an unreadable file is refused and changes nothing; save and reopen shows the swaps.

**R11. Window and export.** The shape list with **Swap shape** and **Reset shape**. Export USD
includes swaps.
*Tests (mayapy):* the buttons call the functions; an exported city matches Maya, swaps included.
*GUI:* both buttons pressed through the Maya driver, with a screenshot.

**R12. Speed and finish.** `bench_maya.py` also times a road setting change, a drag that adds a row,
and a city with every shape swapped. `bench_usd.py` includes the roads.
*Done when:* each `bench_maya.py` median is under 100 ms on both nodes, the export is under 2 s, and
every acceptance criterion in the spec has a named test.

### 5. What can run side by side
R9 needs only R6, so it can run beside R7 and R8, in its own worktree. Everything else goes in order.

### 6. Done when
All of R12 holds, the four feedback-loop commands, the USD, C++ and `mayapy` tests pass, CI is
green, and a real drag has been seen updating the roads. Then `road-meshes` is merged as `CLAUDE.md`
describes.

### 7. Risks
- **Adding pieces during a drag** is the tightest number. If R1 misses the limit, the likely answer
  is showing the generated pieces through one stage too, which changes spec rule 14.
- **The in-memory stage isn't saved with the scene.** It's rebuilt from the city's attributes when
  the scene opens. R10 tests that.
- **Replacing a piece's shape outside undo** could confuse Maya's undo queue. R8 tests undo right
  after such a change.
- **`maya-tool` is still moving.** M16 and M17 aren't finished, so function names in section 3 may
  change. I'll check them again before R1.
- **The C++ node must be rebuilt** for R7 and R10, or Maya loads one without the new attributes. The
  attribute-list test catches it.
