# Spec: USD export

> Derived from [docs/intent.md](../intent.md) and [the Maya tool spec](../maya-tool/spec.md).
> Covers writing the city as USD layers, from Maya and from a headless `mayapy` run.
> **Draft 1, approved: the suggested defaults are confirmed.**

### Overview
A city is exported as four `.usda` files in one folder. The artist's work and the generated
city live in different files, so regenerating the city can never touch what the artist placed.

```
city.usda          root: sublayers the three below, strongest first
  placements.usda    the artist's assets. Written only by Export USD in Maya
  streets.usda       the roads and sidewalks. Written by every export and every regenerate
  layout.usda        lot frames and placeholder boxes. Written by every export and every regenerate
```

### Why three layers
- **One owner per file.** Layout and streets belong to the generator; placements belong to the
  artist. A file with one owner can be rewritten whole, with no merging. That's how
  "regenerating never overwrites placements" becomes true by construction, not by care.
- **Strength order does the overriding.** USD reads the strongest layer first, so anything the
  artist says in `placements.usda` wins over what the generator wrote, with no code deciding it.
- **Departments can take what they need.** Lighting or set dressing can open the layout alone,
  or the full city through the root, without the Maya scene.
- **Why streets is its own file:** it's the start of the road work in the intent's "nice to
  have". Road meshes can later replace that one layer without touching the other two.
- **Why not more:** every extra layer is another file to keep in step. Three matches the three
  kinds of thing in the intent (generated layout, roads, placements). Splitting further (say,
  one layer per block) only pays off for cities far bigger than this tool targets.

### Definitions
- **Box id:** a 64-bit number from the lot id, `fnv1a64(lot id)` from `citylayout/rng.py` read
  as a signed int64. Stable between runs, like the lot id.
- **Lot frame:** an Xform at a lot's center, turned to the grid. Unlocked placements hang under
  it, so they move when the lot moves.

### Stage settings
1. `metersPerUnit` from the Maya scene's unit (meters gives 1.0), `upAxis` Y, `defaultPrim`
   `/City`. All four files carry the same settings.
2. `/City` is kind `assembly`. `/City/Layout`, `/City/Streets` and `/City/Placements` are kind
   `group`.

### layout.usda
3. `/City/Lots/<lot id>`: one Xform per lot (built or empty) at its lot frame.
   `/City/Lots/<first id>__<last id>`: one Xform per one-building lot rectangle in use, at the
   rectangle's center.
4. `/City/Layout/Boxes`: a PointInstancer with one cube prototype of size 1. Per box: position
   (center, at half height), orientation (the grid angle about Y), scale (width, height,
   depth), `ids` = box id, and `string[] city:lotIds` in the same order.
5. Boxes under a placement are listed in `invisibleIds`: every lot of an unlocked lot
   placement, and the boxes a locked or free placement overlaps. They're worked out from the
   placement records, never passed in from Maya, so an export and a regenerate hide the same.
6. Custom data on `/City`: the generator settings, grid angle and seed, so the file says how it
   was made.

### streets.usda
7. The roads and sidewalks, as [the road meshes spec](../road-meshes/spec.md) says (rules 19 to
   22): each road shape in use once, as a `class` prim under `/City/Streets/Kit`, and an
   instanceable reference to it for each block, street and intersection. Its normals keep the
   curbs' edges sharp and the road smooth. (This was one flat
   Mesh, `/City/Streets/Ground`, until task R6.)

### placements.usda
8. An unlocked lot placement is a prim under its lot frame
   (`over "City" { over "Lots" { over "lot_…" { def Xform "<name>" … } } }`), with its offset
   from that frame. A locked or free placement is a prim under `/City/Placements` with its world
   transform.
9. Each placement prim references its asset file's default prim, and is an `instanceable` Xform.
   If that default prim is itself geometry (a `Gprim`, such as a Mesh), the placement prim takes
   its type and isn't `instanceable`: as an Xform, or as an instance, it would draw nothing.
10. Transform ops: translate, rotateY, then the asset's unit and up-axis conversion as separate
    ops. Never a scale chosen by the artist or the box (Maya spec req 13).
11. Custom attributes: `string[] city:lotIds` (empty for free), `bool city:locked`,
    `string city:source` (the Maya node name).
12. Asset paths are written relative to `placements.usda` when they can be, otherwise absolute.
13. Prim names come from Maya node names made into valid USD names. Two that clash get `_1`,
    `_2`.

### Export in Maya
14. **Export USD** asks for a folder (default: `usd/<scene name>/` next to the scene) and writes
    all four files. It's refused while the city is stopped on a lost lot.

### Headless regenerate
15. `mayapy tools/regenerate.py <scene> <folder>` opens the saved scene, generates the city from
    its curve, centers, settings and map, and writes `layout.usda` and `streets.usda`, plus
    `city.usda` if it's missing. It reads `placements.usda` and never writes it.
16. From `placements.usda` it takes which lots and rectangles need frames (rule 3) and which
    boxes to hide (rule 5).
17. **Lost lot:** if a lot or rectangle an unlocked placement hangs under no longer exists, it
    writes nothing, exits with 1 and names the placements and lots. Without this, USD would drop
    the placement silently.
18. Files are written to temporary names and renamed at the end, so a failure while writing
    leaves the old city whole and no temporary file behind. The renames go generated layers
    first, `placements.usda` and `city.usda` last: if one fails (a file held open, on Windows),
    the city is a newer layout under the old placements, which the next regenerate repairs.

### Non-functional
- `pxr` as shipped with mayaUSD (USD 0.25.11). No other dependency.
- **Deterministic:** the same scene gives byte-identical `layout.usda` and `streets.usda`, so
  the files diff cleanly in version control.
- **Speed:** exporting a 500-lot city takes under 2 s.

### Acceptance criteria
- `city.usda` opens in `usdview` and `UsdStage.Open` with no composition errors, showing boxes,
  streets and placements.
- The composed boxes match `generate()` for the scene: same lot ids, positions, sizes and
  angle.
- Regenerating after a setting change leaves `placements.usda` byte-identical, and the unlocked
  placements in the composed stage move with their lots.
- A locked placement's world transform doesn't change through a regenerate.
- A regenerate that would lose a lot writes nothing, exits with 1 and names the placement.
- A cm, Z-up asset composes at its true size.
- Two exports of the same scene give byte-identical layout and streets files.
- The speed target is met on 500 lots.

### Resolved open questions
| Question | Decision |
|---|---|
| File format | `.usda` (text): readable, diffs cleanly |
| Reference or payload | Reference, as the intent says. Payloads later, for big cities |
| Placement prims instanceable | Yes: one copy of each asset in memory however often it's used. Not for an asset that is a single geometry prim (rule 9) |
| Export folder | `usd/<scene name>/` next to the scene |

### Out of scope
Road and sidewalk meshes, materials and looks, asset variants, payloads, animation, the Arnold
and MoonRay renders, the C++ node, a JSON input.

### Flagged concerns
- **USD drops a placement whose lot frame is gone** without an error. Rule 17 is the only
  guard, so it needs its own tests.
- **Editing `placements.usda` by hand** works, but the next Export USD from Maya overwrites it:
  the Maya scene is the source of truth for placements.
- **Headless needs Maya.** Reading a saved scene means running `mayapy` with mayaUSD wherever
  the regenerate runs, such as a render farm.
