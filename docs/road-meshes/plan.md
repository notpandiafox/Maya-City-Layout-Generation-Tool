# Plan: road and sidewalk meshes

> Implements [the road meshes spec](spec.md). **Draft 2, approved.** Draft 2 follows R1:
> one USD stage draws all the roads in Maya. R8 changed five rows of section 2, marked (R8).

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
| No roads (today) | 18 to 22 | 31 to 32 ms | 52 to 132 ms | 1 of about 200 (three runs) |
| A transform per piece (spec Draft 2) | 4 | 83 to 85 ms | 128 to 133 ms | 14 of 56 |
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
| How Maya shows roads | `cityRoads`, one stage shape under `cityStreets`, on an in-memory stage with a `PointInstancer` per shape in use | R1's timings |
| What an instancer repeats | The generated mesh, or a reference to the artist's asset, at four quarter turns to pick from. The stage's root turns to the grid (R8) | An instancer's own rotations are half floats, up to 14 mm off at a street's end, and Maya draws pieces with its full-precision ones black |
| Kit meshes on the stage | Written by the function `streets.usda` uses, in `cityusd/streets.py` | One place turns a `KitMesh` into USD, so Maya and the export can't differ |
| Finding the stage | From the stage shape itself. If it has none (scene just opened), a new one is made | No state kept in Python to go stale. A city already redraws when its scene opens |
| When to rebuild meshes | A text key of the fitted settings, stored on the stage. They're written to a scratch stage and copied over at once (R8) | The key goes away with the stage, so a new stage always gets its meshes. Copied, a dragged road setting takes about half as long |
| Units | The stage is in Maya's centimeters. Its root prim scales scene units to them (R8) | A redraw writes only to the stage, and `cityStreets` stays locked |
| Not picked | `mayaSelectability` off on the stage's root prim | A reference override doesn't stop USD picking (R1) |
| Saving | The stage is the value of `cityStreets.roadStage`, an attribute Maya never saves, connected to the shape's `inStageData` (R8) | mayaUSD leaves a connected stage alone. Taking the stage off before a save works only if that callback runs before mayaUSD's, and Maya runs them in no fixed order |
| Shapes not in use | An inactive instancer (R8) | An empty one logs a warning on every redraw (R1) |
| How a swap is written in USD | An `Asset` prim beside the kit shape's `Mesh`, with the asset's unit and up-axis ops. The `Mesh` is made inactive (R9) | On the shape itself, each piece's own transform would replace the asset's |
| Where a swap is stored | One text attribute per shape on the city, such as `road_cross` | Setting it is the undo step, and live update redraws from it |
| When a swapped file is read | When it's swapped, even if it's the same file again, and when the scene opens. Its size is kept on the stage (R10) | A drag never waits for a big asset |
| A swapped file that's missing when the scene opens | A warning, and the generated shape is shown. The swap stays (R10) | One lost road file shouldn't stop the whole city |

### 3. Layout

```
src/citylayout/roads.py       RoadParams, check_roads, fit_roads, Piece, pieces(layout, ...)
src/citylayout/road_kit.py    KitMesh, kit(params, roads): the seven meshes; part colors
src/cityusd/streets.py        streets.usda from the kit and pieces
src/cityusd/placements.py     the swap overrides on kit shapes
src/citymaya/roads.py         the stage that shows the roads; swap and reset
src/citymaya/assets.py        reads an artist's USD file, for placements and roads
tests/test_roads.py, test_road_kit.py          CI
tests_usd/test_streets.py, test_road_swap.py   CI and mayapy
tests_maya/test_roads.py, test_road_swap.py    mayapy, on both nodes
```

Changed: `node.py`, `scene.py`, `draw.py`, `live.py`, `export.py`, `ui.py`,
`rules.py`, `cityusd/city.py`, `tools/regenerate.py`, `cpp/node/plugin.cpp` (attributes only), and
`pyproject.toml` (the new Maya-only file). Deleted once unused: `ground_faces()`, `draw._ground`,
`draw.streets` and their tests.

Reused: `draw._undo_off`, `_linked`, `_mesh` and `_show`; `read_asset` from `cityusd/assets.py`
(M17: an asset's size, units and up axis); `cityusd.placements._asset_path`; `stage.city_layer`; the
bench city in `bench/bench_generate.py`; `tools/maya_driver/`.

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
`RoadParams`. The mesh writer is its own function, since R8 uses it too. USD spec rule 7 is updated.
*Tests:* composed pieces match `pieces()` and `kit()`; subsets cover every face once; no composition
errors; two writes give the same bytes; a road setting leaves `layout.usda` and `placements.usda`
byte-identical.

**R7. Settings on both nodes.** The five settings on the Python and C++ nodes, passed to the export
and the regenerate (rule 18).
*Tests (mayapy, both nodes):* the attribute lists match; changing one marks the city for redraw and
changes no lot or box; a negative one keeps the last good city and warns; the regenerate writes the
same `streets.usda` as the export.

**R8. Roads in Maya.** The stage replaces the flat ground, live (rules 14 to 17). The old ground code
goes, and Maya spec reqs 1 and 4 are updated.
*Tests (mayapy, both nodes):* the stage's shapes, positions and turns match `kit()` and `pieces()`
after create, a curve edit and a setting change, in a meter and a cm scene; meshes are rebuilt only
when their settings change; an update adds no undo step and leaves the scene unmodified; undo and
redo of Create city; a deleted stage shape is refused, and its undo brings the roads back; a save
leaves the file free of road geometry and the roads in place, also when the save fails; reopening
draws them.
*GUI:* a drag with a real mouse, which R1 couldn't do; a save with no dialog; a click and a selection
box that pick no road; a screenshot. The real mouse needs your OK for screen control when we get
there.

**R9. Swaps in USD.** `write_city` takes `{shape: asset}` and writes the overrides to
`placements.usda` (rules 25, 30).
*Tests:* every piece of the shape shows the asset and no other piece does; a cm, Z-up asset has its
true size; `streets.usda` is byte-identical with and without a swap; a regenerate leaves
`placements.usda` byte-identical, and the swap returns after its shape was out of use;
`read_placements` still returns only placements.

**R10. Swaps in Maya.** The seven attributes on both nodes, swap and reset, and the size warning
(rules 23, 24, 26 to 29). A swap points that shape's instancer at the asset.
*Tests (mayapy, both nodes):* the assets stand where the pieces do, at true size; reset and one undo
bring the generated shape back; the warning fires just over 1% and not just under, and again after a
setting change; an unreadable file is refused and changes nothing; save and reopen shows the swaps.

**R11. Window and export.** The shape list with **Swap shape** and **Reset shape**. Export USD
includes swaps.
*Tests (mayapy):* the buttons call the functions; an exported city matches Maya, swaps included.
*GUI:* both buttons pressed through the Maya driver, with a screenshot.

**R12. Speed and finish.** `bench_maya.py` also times a road setting change, a drag that adds a row,
and a city with every shape swapped. `bench_usd.py` includes the roads. A new `bench/bench_window.py`,
run through the Maya driver, repeats R1's test: the outline grows by half over 5 s. `CLAUDE.md` lists
it with the other speed checks.
*Done when:* each `bench_maya.py` median is under 100 ms on both nodes, so is `bench_window.py`'s, the
export is under 2 s, and every acceptance criterion in the spec has a named test.

### 5. What can run side by side
R9 needs only R6, so it can run beside R7 and R8, in its own worktree. Everything else goes in order.

### 6. Where each criterion is checked
The Maya tests run on both nodes.

| Acceptance criterion | Checked by |
|---|---|
| Every block has four streets and four intersections, no piece twice | `test_every_block_is_ringed_and_no_piece_appears_twice` |
| Pieces meet with no gap or overlap | `test_a_whole_city_joins_with_no_gap_or_overlap` |
| Nothing above y = 0, crown highest, gutters lowest | `test_no_point_is_above_the_sidewalk`, `test_the_street_is_crowned_between_flat_gutters` |
| Faces point up, curbs face the road | `test_faces_have_area_and_face_up_or_toward_the_road` |
| No box over a road or gutter | `test_no_box_stands_past_the_curb` |
| One crosswalk and one stop line per street, on the arriving side | `test_each_street_has_one_crosswalk_and_one_stop_line`, `test_the_lines_by_hand` |
| Turning the grid turns the pieces | `test_turning_the_grid_turns_the_pieces` |
| Tiny settings give a whole city, a negative one is refused by name | `test_a_whole_city_joins_with_no_gap_or_overlap` (tiny grid), `test_a_bad_setting_is_refused_by_name` |
| A road setting changes nothing else | `test_a_road_setting_changes_no_lot_box_or_placement`, `test_a_road_setting_changes_only_streets_usda` |
| Maya updates by itself and keeps the roads on reopen | `test_the_roads_follow_the_curve_and_the_settings`, `test_opening_a_scene_draws_its_roads` |
| Clicks and selection boxes pick no road | `test_the_roads_cant_be_picked`, and by hand in Maya's window (R8, R12) |
| A save asks nothing and holds no roads, even when it fails | `test_a_save_leaves_the_roads_in_place_and_out_of_the_file`, `test_a_save_that_stops_midway_leaves_the_roads_in_place`, and by hand for the dialog (R8) |
| `city.usda` opens cleanly and matches Maya | `test_the_export_matches_maya_swaps_included` |
| Both speed targets, and with every shape swapped | `bench_maya.py`, `bench_usd.py` |
| Growing the outline in Maya's window | `bench_window.py` |
| A swap changes its shape only; reset and one undo | `test_every_piece_of_a_swapped_shape_shows_the_asset_and_no_other_does`, `test_reset_and_undo_bring_the_generated_shape_back` |
| A swapped asset's place, turn and true size | `test_the_asset_stands_where_each_piece_does_at_its_true_size`, `test_a_swapped_shape_shows_the_asset_at_true_size_where_its_pieces_are` |
| The size warning, just over and just under 1% | `test_a_swap_that_leaves_a_gap_or_an_overlap_warns_and_again_when_a_setting_changes` |
| Save and reopen keeps swaps | `test_save_and_reopen_keeps_the_swaps` |
| Swaps leave `streets.usda` alone and outlive a regenerate | `test_a_swap_changes_only_placements_usda`, `test_a_regenerate_keeps_the_swap_through_a_layout_without_its_shape`, `test_a_regenerate_from_the_saved_scene_keeps_the_swaps` |

**Speeds measured in R12**, medians on this PC, Python node and C++ node:

| Update | Python node | C++ node | Limit |
|---|---|---|---|
| A center moved or a stroke painted | 46 ms | 38 ms | 100 ms |
| A road setting | 86 ms | 80 ms | 100 ms |
| Every road shape swapped | 51 ms | 43 ms | 100 ms |
| A drag that adds a row | 81 ms | 78 ms | 100 ms |
| Growing in Maya's window, generated roads | not timed | 39 ms | 100 ms |
| The same with every shape swapped | not timed | 40 ms | 100 ms |
| USD export, every shape swapped | 0.61 s, no node involved | | | 2 s |

The first version of the "adds a row" check slid the city 30 rows in one drag and missed the limit,
at 106 and 100 ms. Boxes a drag leaves behind stay in the scene, hidden, so that city held about four
times its usual boxes. The check now times drags of 10 rows, since growing the outline by half adds
about 8. A scene where the outline has moved very far still gets slower.

### 7. Done when
All of R12 holds, the four feedback-loop commands, the USD, C++ and `mayapy` tests pass, CI is
green, and a real drag has been seen updating the roads. Then `road-meshes` is merged as `CLAUDE.md`
describes.

### 8. Risks
- **The in-memory stage isn't saved with the scene.** It's rebuilt from the city's attributes when
  the scene opens. R8 tests that.
- **Autosave and Export All** may take another path than Save. R8 checks both for the dialog.
- **`mayaSelectability` and not saving a connected stage** rely on how mayaUSD 0.38 behaves. The R8
  tests would catch a change in a later version.
- **The C++ node must be rebuilt** for R7 and R10, or Maya loads one without the new attributes. The
  attribute-list test catches it.
