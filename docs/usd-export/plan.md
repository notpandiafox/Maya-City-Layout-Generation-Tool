# Plan: USD export

> Implements [the USD export spec](spec.md). Draft 1.

### 1. Scope
The package `cityusd`: writing and reading the four layers, the lost-lot check, the Export USD
button and the headless regenerate. `cityusd` imports `pxr` and `citylayout`, never `maya`; the
two Maya-facing files (section 3) sit outside it. Nothing here edits `src/citylayout/`, and of
the Maya tool's files only `ui.py` gets the button; where it needs the Maya tool, it waits for
that task.

### 2. Decisions

| Decision | Choice | Why |
|---|---|---|
| USD library in tests | `usd-core==25.11` from pip, pinned in `requirements-usd.txt` | Same USD as Maya's; runs on GitHub. U1 checks the versions match |
| CI | a second job, `usd`, on Python 3.13 only | `usd-core` 25.11 has no 3.14 wheel. The main job doesn't install it |
| Coverage | `cityusd` at 100% lines and branches, in the `usd` job | Same bar as the generator |
| Input to the writers | a `Layout` from `generate()` and a tuple of `Placement` records | Plain data, so most tasks need no Maya |
| `Placement` record | name, asset path, world translate and rotateY, lot ids, locked, source node | What Maya spec req 17 stores. The writer works out offsets from lot frames itself |
| Asset unit and up-axis | read from the asset file when writing | One source of truth: the asset says what it is |
| Box ids | `citylayout.rng.fnv1a64(lot id)` as a signed int64 | Reuses the generator's hash; stable like lot ids |
| Lot rectangle frame | center of the lots' corners in the grid frame, turned to the grid | A few lines; checking that lots lie in one block is Maya task M8's job |
| Safe writes | write `name.tmp`, then `os.replace` for every file at the end | A failure leaves the old city whole (spec rule 18) |
| Same bytes every time | fixed prim order (sorted), fixed float formatting from USD, no timestamps | Spec: layout and streets diff cleanly |

### 3. Layout

```
requirements-usd.txt        usd-core==25.11
src/cityusd/
  __init__.py               write_city, write_layout, read_placements, LostLot, Placement
  model.py                  Placement (frozen dataclass)
  city.py                   write_city, write_layout: checks, which boxes to hide, the layers
  stage.py                  stage settings, kinds, safe writes, prim names
  layout.py                 layout.usda: lot frames, rectangle frames, the box PointInstancer
  placements.py             placements.usda: write, read back, offsets from frames
  streets.py                streets.usda, from the shared street ground function (U7)
  lost.py                   lost-lot check
src/citymaya/export.py      Export USD: Maya scene to Placement records (Maya-facing)
tools/regenerate.py         the headless run (Maya-facing)
tests_usd/                  CI (usd-core) and mayapy; .usda asset fixtures (cm/m, Y-up/Z-up)
bench/bench_usd.py          export of a 500-lot city
```

Reused as is: `generate`, `Layout`, `Lot`, `Box` from `citylayout`; `fnv1a64` from
`src/citylayout/rng.py`; the city in `bench/bench_generate.py`; `tests_maya/conftest.py` for the
mayapy tasks; `tools/maya_driver/` for the GUI check.

### 4. Tasks, in build order
One commit each, test first, stopping for you after each.

**U1. Harness.** `requirements-usd.txt`, the `usd` CI job, coverage for `cityusd`, an empty
package.
*Tests:* `cityusd` imports no `maya`; the `pxr` version in CI and in `mayapy` is 0.25.11 (the
mayapy check runs here once and is recorded in the commit).
*Prove the gate:* an untested function turns the `usd` job red on a throwaway branch.

**U2. Stage and root.** Stage settings (spec rules 1-2), safe writes, prim names (rule 13),
`city.usda` sublayering the three files strongest first.
*Tests:* every layer has the same `metersPerUnit`, `upAxis` and `defaultPrim`; the root's layer
order; kinds; a write that fails halfway leaves the old files; names with spaces or a leading
digit become valid, and clashes get `_1`, `_2`.

**U3. layout.usda.** Lot frames, the PointInstancer, box ids, `city:lotIds`, `invisibleIds`
(given as input for now), settings in custom data (rules 3-6).
*Tests:* the composed boxes match `generate()` for the benchmark city (ids, positions, sizes,
angle); a box's world corners equal the lot's corners shrunk by `gap`; two writes give the same
bytes; `UsdStage.Open` reports no composition errors.

**U4. placements.usda.** Write from `Placement` records: unlocked under their lot frame with
the offset, locked and free under `/City/Placements`, references, `instanceable`, unit and
up-axis ops, relative paths, custom attributes (rules 8-13).
*Tests:* a cm, Z-up asset composes at true size; an unlocked placement's world transform equals
its record; **after writing a new layout with a different `block_size`, the unlocked placement
moves with its lot while `placements.usda` stays byte-identical**; a locked one doesn't move.

**U5. One building across lots.** Rectangle frames `<first>__<last>` in the layout for
placements on several lots.
*Tests:* a two-lot placement sits centered between them, and follows both when the layout
changes.

**U6. Read back, lost lot, hiding.** `read_placements` gives back the records; the lost-lot
check (rule 17); which lot frames and rectangles the layout needs, and which boxes lot
placements hide (rules 5, 16).
*Tests:* records round-trip exactly; a layout missing a placement's lot, or one lot of a
rectangle, raises `LostLot` naming the placement and lots, and nothing is written; boxes under
lot placements are in `invisibleIds`.

**U7. streets.usda.** *Waits for Maya task M2.* One Mesh from the street ground function M2
uses, normals up (rule 7).
*Tests:* the mesh equals M2's street ground; its normals point up; same bytes on every write.
*Needs from M2:* the street ground as a plain function of the layout, with no `maya` import.
If M2 builds it inside Maya code, this task moves it out first.

**U8. Hiding under free and locked placements.** *Waits for Maya task M10.* M10's footprint
overlap rule, in `cityusd`'s `_layout` with the placement's footprint from USD's bounding box
of its asset, so `write_city` and `write_layout` work it out from the same records (rule 5)
and a regenerate hides what the export hid. Nothing is passed in from Maya.
*Tests:* a free placement over two boxes hides exactly those two, on export and through a
regenerate; a locked placement on a lot that moved hides what it overlaps, not its old lot.

**U9. Export USD button.** *Waits for Maya tasks M2 (window) and M9 (placements).*
`citymaya/export.py` turns the scene's placements into records and calls `write_city`; the folder
dialog defaults to `usd/<scene name>/` next to the scene; refused while the city is stopped on a
lost lot (rule 14).
*Tests (mayapy):* export of a scene with a swap, a one-building swap and a free placement
opens with no composition errors and matches the scene; the refusal. *GUI:* the button pressed
through the Maya driver.

**U10. Headless regenerate.** *Waits for Maya tasks M1 and M2.* `tools/regenerate.py` opens
the scene, generates, reads `placements.usda`, and writes layout and streets (rules 15-18).
*Tests (mayapy):* after a setting change, `placements.usda` is byte-identical and unlocked
placements moved; a lost lot exits with 1, names it and changes no file; `city.usda` is written
only when missing.

**U11. Speed.** `bench/bench_usd.py`: exporting the 500-lot benchmark city with 20 placements,
median of 10, under 2 s.

### 5. How the two plans fit

| USD task | Waits for | Can run alongside |
|---|---|---|
| U1-U6 | nothing | M2-M10 |
| U7 | M2 | M3 on |
| U8 | M10 | — |
| U9 | M2, M9 | M10 |
| U10 | M1, M2 | M3 on |

The two plans touch different files. The one shared thing is the `Placement` record, which U9
fills from what Maya task M7 stores.

### 6. Done when
Every acceptance criterion in the USD spec has a passing test, both CI jobs are green, the
mayapy tests and the speed check pass, and the exported city opens in `usdview` (by hand, if
it's installed) with boxes, streets and placements.

### 7. Risks
- **`usd-core` and Maya's USD differ** in a detail that changes the written bytes. U1 checks the
  versions; U9 compares an export from Maya with one from CI's code on the same input.
- **The record shape** may need a field M7 discovers. Then U4 and U6 change; they're small.
- **Street ground** may be built inside Maya code in M2 (U7's note).
- **Silent drops:** USD hides a placement whose frame is gone. U6's test is the guard, and U10
  repeats it end to end.
