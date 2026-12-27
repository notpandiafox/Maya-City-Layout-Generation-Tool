# Spec: road and sidewalk meshes

> Derived from [docs/intent.md](../intent.md), [the generator spec](../layout-generator/spec.md),
> [the Maya tool spec](../maya-tool/spec.md) and [the USD export spec](../usd-export/spec.md).
> Replaces the flat street ground in Maya and in `streets.usda`. **Draft 3, approved.** Draft 2
> lets the artist swap a road shape for their own asset (rules 23 to 30). Draft 3 draws every road
> piece through one USD stage in Maya, after R1's timings (rules 14 to 17).

### Overview
The streets become real geometry: curved roads with gutters, raised sidewalks with rounded
corners, and intersections with painted lines. The grid is regular, so a city needs only a few
different shapes, repeated. Those shapes are the **kit**. A pure Python function makes the kit and
says where each piece goes; Maya and the USD export both draw from it. The generated
shapes are a starting point: the artist can swap any of them for their own USD asset.

### Definitions
- **Block piece:** one block's sidewalk, curb and inner ground.
- **Intersection piece:** the road where streets cross, reaching into each street far enough to
  hold its painted lines.
- **Street piece:** the plain road between two intersection pieces.
- **Kit:** the distinct shapes. At most seven: one block, one street, and five intersections, by
  which of its four corners have a block (one, two side by side, two opposite, three, four).
- **Crown:** the road's height in the middle above its edges.

### Heights
1. The top of the sidewalk and the block's inner ground are at y = 0, where the flat ground is
   today. The road is sunk below them by `curb_height`. So boxes, placements and the other USD
   layers don't move, and no generated piece is above y = 0.

### Settings
2. Five new city settings, in scene units, saved with the scene like the others:

| Setting | Default | Meaning |
|---|---|---|
| `sidewalk_width` | 1.0 | Sidewalk strip along the inside of the block's edge |
| `curb_height` | 0.15 | How far the gutter lies below the sidewalk |
| `corner_radius` | 1.5 | Rounding of the block's corners. 0 is square |
| `gutter_width` | 0.3 | Flat strip along each side of the road |
| `crown_height` | 0.1 | How far the road's middle rises above the gutter |

3. They are separate from the generator's `Params`: they never change a lot or a box, and the
   golden file stays as it is.
4. A negative or non-finite value is bad input (Maya spec req 4). A value that is only too big is
   cut to what fits, so roads never stop a city that works today: `sidewalk_width` to
   `block_size / 4`, `gutter_width` to `street_width / 4`, `crown_height` to `curb_height`, and
   `corner_radius` to the smaller of `block_size / 4` and `3.4 × gap`. Past `3.4 × gap`, a box's
   corner would hang over the road.

### Where pieces go
5. Every block has a street on all four sides and an intersection at all four corners, so the
   city is ringed by road and has no dead ends. Neighbouring blocks share theirs.
6. Pieces are named by grid position, like lots: `block_3_m2`, `street_x_3_m2`,
   `street_z_3_m2`, `intersection_3_m2`. The name stays the same between runs.
7. The outer side of the ring road has a gutter and no curb. Nothing is cut to the outline: the
   ring road can reach past it by up to a block and a street.

### Shapes
8. **Road:** flat gutters at `-curb_height`, and between them a smooth curve rising to
   `crown_height` in the middle, so water runs to both sides.
9. **Intersection:** the crowns of the streets that meet there blend with no step. At each edge
   shared with a street piece, both have the same points.
10. **Block:** sidewalk strip, inner ground, and a vertical curb down to the gutter all the way
    round. Where a corner is rounded, the intersection piece fills the space with gutter.
11. **Painted lines:** on each street an intersection meets, going outward from the crossing: a
    zebra crosswalk past the rounded corner, then a stop line on the half where traffic arrives
    (driving on the right). Their sizes follow `street_width`. On a short block they shrink, so at
    least a fifth of the block's length is plain street.
12. Lines are faces of the road itself, not a sheet floating over it, so they never flicker.
13. Every face belongs to one part: `road`, `gutter`, `line`, `curb`, `sidewalk` or `ground`. Each
    part has a fixed flat color.

### In Maya
14. The roads replace the flat ground under `cityStreets`. All of them are drawn by one mayaUSD
    stage shape, `cityRoads`, on a stage that lives in memory: each shape in use is stored once and
    repeated at every place it's needed. A swapped shape shows the artist's asset instead. Maya has
    no separate node per piece; the names in rule 6 are used in the USD export.
15. The roads update live with the boxes: dragging a center or curve, or changing any setting. A
    shape's mesh is rebuilt only when a setting that shapes it changes.
16. The roads are output, like boxes: an update adds no undo step and doesn't mark the scene as
    changed. They can't be picked in the viewport, so a click or a selection box picks only boxes
    and assets.
17. The stage is never saved. Saving the scene asks nothing about USD edits and leaves no road
    geometry in the file; opening it draws the roads again from the city's settings. A deleted
    `cityStreets` or `cityRoads` is refused as the street ground is today (Maya spec req 4).
18. Both the Python and C++ nodes get the five settings. The meshes are built in Python from the
    layout either node gives.

### In streets.usda
19. The kit is stored once, as `class` prims under `/City/Streets/Kit`, only the shapes in use.
20. Each piece is an Xform at `/City/Streets/Blocks/<name>`, `/City/Streets/Roads/<name>` or
    `/City/Streets/Intersections/<name>`, referencing its kit shape and `instanceable`. Another
    department can swap or hide one intersection by its path. `/City/Streets/Ground` is gone.
21. Each kit mesh has `displayColor` per face and one `GeomSubset` per part, ready for look
    development to bind materials to.
22. The road settings are custom data on `/City/Streets`. `layout.usda` is written exactly
    as before, and so is `placements.usda` unless a shape is swapped (rule 30). The headless
    regenerate writes the same streets as Maya.

### Swapping a shape
23. **Swap:** the window gets a list of the seven shapes, with **Swap shape** (pick a USD file)
    and **Reset shape** (back to the generated one). Every piece of that shape uses the asset.
    Each action is one undo step.
24. **Fit:** the asset's origin goes where the generated shape's origin is, with y = 0 at the top
    of the sidewalk, and it turns with each piece. Blocks and intersections have their origin in
    the middle. A street's is halfway along it, and the street runs along X.
25. **Template:** `streets.usda` always holds the generated shapes in use, swapped or not, so the
    artist can open one from an export and model over it.
26. **Size:** the asset is never scaled; only units and up-axis are converted (Maya spec req 13).
    The city warns when its width or length differs from the generated shape's by more than 1%,
    since that leaves a gap or an overlap. It checks again when a setting changes the shape.
27. The road settings don't change a swapped shape, and the tool doesn't reshape its neighbours to
    meet it. An asset brings its own painted lines and colors.
28. A file that a placement would refuse (it can't be opened, or has no default prim) is refused
    here too, and its size is read again at the same times (Maya spec req 19).
29. **Saved in the scene:** the city node stores one asset path per shape, on both nodes. A swap
    stays when no piece uses that shape, and applies again when one does.
30. **In USD:** a swap is written to `placements.usda`, the artist's layer, as an override on the
    kit shape: it references the asset and turns the generated mesh off. `streets.usda` is the
    same with or without swaps, and a regenerate never touches the artist's choice.

### Non-functional
- The kit and piece positions come from pure Python with no `maya` or `pxr` import, tested in CI.
- **Deterministic:** the same scene gives a byte-identical `streets.usda`.
- **Speed:** one live update of a 500-lot city, roads included, stays under 100 ms, and its USD
  export under 2 s. This is measured in the Maya window too, while the outline grows, because
  adding pieces costs far more there than headless. The 530-lot benchmark city needs 142 blocks,
  171 intersections and 312 streets.

### Acceptance criteria
- Every block has four streets and four intersections, and no piece appears twice.
- The pieces meet with no gap or overlap: along each shared edge, both have the same points.
- No generated point is above y = 0. The crown is highest mid-street and the gutters are lowest.
- Every upward face's normal points up, and every curb faces the road.
- No box stands over a road or gutter, for any allowed `gap` and `corner_radius`.
- Each street meeting an intersection has one crosswalk and one stop line, on the arriving side.
- Turning the grid turns the pieces with it.
- A tiny `block_size` or `street_width` still gives a whole city; a negative road setting is
  refused, naming it.
- Changing a road setting changes no lot, box or placement, and leaves `layout.usda` and
  `placements.usda` byte-identical.
- In Maya, on both nodes, changing a setting or dragging the curve updates the pieces with no
  other action, and they match the pure function's. Save and reopen keeps them.
- A click and a selection box over the city pick no road.
- Saving opens no dialog, adds no road geometry to the scene file, and the roads are still there
  after it, even when the save fails.
- `city.usda` opens with no composition errors, and its pieces match those on Maya's stage.
- Both speed targets are met.
- Growing the outline by half over 5 s in the Maya window keeps the median update under 100 ms.
- Swapping a shape changes every piece of it and no other piece. Reset brings the generated one
  back, and one undo reverses either.
- A swapped asset sits at each piece's position and turn, unscaled. A cm, Z-up asset has its
  true size.
- The size warning fires just over 1% and not just under.
- Save and reopen keeps swaps, on both nodes.
- With a swap, `streets.usda` is byte-identical to the one without. A regenerate leaves
  `placements.usda` byte-identical, and the composed city still shows the asset, including after
  its shape went out of use and came back.
- The live update target is also met with every shape swapped.

### Resolved open questions
| Question | Decision |
|---|---|
| Painted lines | Zebra crosswalk and stop line (your choice) |
| City edge | A street all around (your choice) |
| Sidewalk corners | Rounded (your choice) |
| Raise the sidewalk or sink the road | Sink the road, so nothing standing on a block moves |
| Where the sidewalk is | Inside the block. Taken from the street, it would leave a 6-unit street too narrow |
| Separate meshes or shared shapes | Shared shapes, all in one stage: a redraw only rewrites where the pieces go |
| One Maya object per piece, or one stage | One stage (your choice). R1: 12 to 13 frames per second against 4 while the city grows |
| Picking pieces in the viewport | Off, for clicks and selection boxes |
| Who makes the roads | The tool, and the artist can replace any shape (your choice) |
| Swap one piece or every matching piece | Every matching piece. One piece can still be overridden in USD |
| Which layer holds a swap | `placements.usda`: it's the artist's choice, and that file has one owner |
| An asset of the wrong size | Warn, never scale or refuse |

### Out of scope
Materials and textures, lane lines along streets, curb ramps, drains, street furniture, driving on
the left, cutting roads to the outline, terrain, bending streets, building the meshes in C++,
converting scenes saved with the flat ground, swapping a single piece in Maya, and reshaping
generated pieces to meet an artist's asset.

### Flagged concerns
- **An artist's own ground plane at y = 0 would cover the roads.** It has to sit below
  `-curb_height`.
- **A scene opened without the city's plug-in shows no roads**, since they aren't in the file. The
  exported USD always has them.
- **Every city now needs mayaUSD**, not only one with assets. It ships with Maya 2027.
- **Very fast drags can still pass 100 ms**, because adding boxes does so without any roads.
- **Bending streets would outgrow the kit**, since pieces would stop being identical. The rules on
  heights, parts and names would still hold.
- **Two approved specs go out of date:** USD spec rule 7 and Maya spec req 1 describe the flat
  ground. The tasks that replace it update them.
- **Swapping one shape can show seams** where its curb or road height differs from the generated
  neighbours. Swapping the whole set avoids it.
- **The USD side is tested** in a small sample on Maya's USD: the override reached every matching
  piece, with no composition errors, and survived regenerates.
