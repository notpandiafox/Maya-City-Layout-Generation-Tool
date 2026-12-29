# Plan: Maya tool

> Implements [the Maya tool spec](spec.md). **Draft 5, approved.** Draft 5 adds M19 to M32, fixes from the
> second council review of M0 to M18 (spec Draft 3). Draft 4 added M13 to M18, fixes from
> the council review of M0 to M12 (spec Draft 2). Draft 3 added M11 and M12, fixes from
> the review of the finished tool. Draft 2 added M0 (a fixed grid angle), a real center on
> Create city, and gaps found in review: `rotateY` sign, face winding, `lotId` attributes,
> curve sampling and the task-list pointer.

### 1. Measured first
The spec flagged redraw as the likely speed limit. Measured in the Maya 2027 GUI, 530 lots,
290 boxes, one transform per lot:

| Step | Median |
|---|---|
| `generate()` | 13 ms |
| Write every transform (OpenMaya) | 2 ms |
| Viewport refresh | 8 ms instanced, 11 ms separate meshes |

About 25 ms against a 100 ms target, so plain transforms are enough. Not yet measured: whether
an update can run **during** a mouse drag. M4 settles that first.

### 2. Decisions

| Decision | Choice | Why |
|---|---|---|
| City node | `cityLayout`, a Python API 2.0 plug-in node holding attributes, no compute | Maya loads the plug-in when the scene opens, so live update can resume; the C++ node can take over the same name and attributes |
| Install | a module file `citylayout.mod` in the repo, found through `MAYA_MODULE_PATH` | Puts `plug-ins/` and `src/` on Maya's paths without copying files |
| Boxes | one transform per lot, all instancing one cube; named after the lot id | Selectable one by one; fast enough (section 1) |
| Box identity | a `lotId` string attribute on each box; code reads it, never the node name | Maya renames a node whose name is taken |
| Grid angle | stored in the node's `grid_angle`, passed to `generate(angle=...)` | Curve edits don't slide lots under placed assets; Refit grid recomputes it on purpose |
| Box turn | `rotateY = -angle` | Maya's +`rotateY` turns +X toward -Z; the generator's angle turns +X toward +Z |
| Box lifetime | never deleted, only hidden, shown and added | Undo never points at a deleted node; live redraws need no undo entries |
| Redraw writes | OpenMaya, not `cmds` | `cmds` would put every redraw on the undo queue |
| Rules with no Maya in them | `citymaya/rules.py` | Tested in CI, under the 100% coverage gate |
| Maya code tests | pytest in `mayapy`, in `tests_maya/` | Maya can't run on GitHub |

`shortcut:` hidden boxes pile up if the grid turns many times in one session. Delete them on
scene open if scenes get heavy.

**Units:** the OpenMaya API works in centimeters whatever the scene's unit is. Every value
crossing it is converted with `om.MDistance`, and tests run in a meter scene and a cm scene.

### 3. Layout

```
citylayout.mod
plug-ins/cityLayoutPlugin.py   registers the node, reattaches live update on scene open
src/citymaya/
  __init__.py                  imports no maya
  rules.py                     pure: map colors, footprints and overlap, fit, lot frames, lost lots,
                               lot id parsing and the lot rectangle for one building
  node.py                      the cityLayout node and its attributes (from Params' fields)
  scene.py                     reads outline, centers, settings, map
  draw.py                      boxes and street ground
  live.py                      callbacks: what changed, when to redraw
  placements.py                swap, place, follow, lock, remove
  ui.py                        the window; buttons call the functions above
tests/test_rules.py            CI
tests_maya/                    mayapy, with small .usda assets as fixtures
bench/bench_maya.py            one full update, 500 lots
```

In the scene: `city` (the node), group `cityBoxes`, group `cityPlacements`, `cityStreets`,
`cityGround`.

Reused as is: `generate`, `Params`, `PaintedMap`, `LayoutError` from `citylayout`; the outline,
centers and map of `bench/bench_generate.py`; `tools/maya_driver/` for every GUI check.

### 4. Tasks, in build order
One commit each, test first, stopping for you after each. Every task from M2 that adds an action
also adds its window button.

**M0. Fixed grid angle in the generator.** `generate(..., angle=None)`: a given angle is wrapped
into `[0, 90)` and used instead of the computed one; a non-finite angle raises `LayoutError`.
*Tests (CI):* passing the angle `generate()` chose gives the same layout; with a fixed angle, an
outline edit away from a lot leaves its id and corners unchanged; 95 behaves as 5; NaN raises;
the golden layout is unchanged.

**M1. Harness and city node.** `mayapy` pytest setup (dev tools installed into `out/mayadeps`,
Maya's own install untouched), the new command in `CLAUDE.md`, coverage settings for
`citymaya`, the module file, the plug-in and node. `CLAUDE.md`'s current task list points at
this plan's section 4. `seed` is a 32-bit Maya int; `grid_angle` is a plain double.
*Tests:* `citymaya` imports no maya (CI); the node's attributes and defaults match `Params`
plus `fit_tolerance` = 0.25 and `grid_angle`; values survive save and reopen.

**M2. Create city.** Sample the closed curve at 200 points over its parameter range, never
repeating the start (the generator rejects a real overshoot). Place one center locator at
`citylayout.geometry.area_centroid`, store the layout's angle in `grid_angle`, draw boxes and
street ground, add center, the window. `rules.box_transform(box)` gives translate and
`rotateY = -angle`. Street ground faces are wound so their normals point up: lot corners run
counter-clockwise in (x, z), which is clockwise seen from above. Each box gets a `lotId`.
*Tests:* a circle and one center give exactly `generate()`'s boxes; a new city has one center
at its middle; a 30° box turns the right way (CI); ground normals point +Y; a renamed box is
still found by its `lotId`; an open curve, self-crossing curve and bad setting raise a warning
and draw nothing new; too-small outline names `block_size`; non-meter scene warns; one undo
removes the city.

**M3. Bad input, reuse of boxes, Refit grid.** Redraw of an existing city: hide, show, add;
keep the last good city on bad input and recover after. Refit grid recomputes the angle and
redraws, as one undo step.
*Tests:* the four cases above on a redraw; no new undo entries; a CV edit keeps `grid_angle`;
Refit sets it to `generate()`'s choice and one undo puts it back.

**M4. Live update.** First a spike in the GUI with a real mouse drag (computer use): which
callback fires during a drag (attribute or world-matrix change, or a check before each viewport
draw). Then center drag, curve CV edit, setting change, save and reopen. `bench_maya.py`.
*Tests:* each kind of edit changes the boxes with no other call; reopening still updates; a
full update is under 100 ms. A real drag is checked in the GUI and screenshotted.
*If nothing fires during a drag,* stop and come back to you: the spec's "while the artist
drags" would need to change.

**M5. Paint ground.** A plane over the outline with a vertex every `block_size / 4`, read as a
`PaintedMap`. Grey 0.5 is 0, unpainted is 0.
*Tests:* white raises, black lowers, unpainted changes nothing; repainting updates.

**M6. Map image.** Sampled onto the same grid, added to the paint, clamped.
*Tests:* a small made-up image lands the right way up (top is -Z); image plus paint add.

**M7. Swap, place, remove.** A placement is a transform (asset path, lot ids, lock) over a
mayaUSD stage shape; units and up-axis are converted on a node in between.
*Tests:* a cm, Z-up asset comes in at true size with placement scale 1; swapping several boxes;
remove brings the box back; one undo reverses a swap.

**M8. One building across lots.** `rules.lot_rectangle(lot ids, layout)` reads each id's block
and lot numbers (`lot_{i}_{j}_{a}_{b}`, `m` for minus) and returns the covering rectangle, its
center and size, or an error naming the reason. The swap and the check box use it.
*Tests (CI):* two side-by-side lots, two diagonal lots (rectangle takes in the other two), one
lot (same as a normal swap), lots in two blocks refused, ids with `m`. *(mayapy):* one asset,
centered, both boxes hidden, one undo reverses it.

**M9. Follow, lock, lost lot.** Each placement remembers the lot frame it was last set from (for
several lots, their rectangle's), so the artist's offset is what's left over.
*Tests:* unlocked follows with its nudge kept, single and multi-lot; locked never moves; a lost
lot, or one lost lot of several, stops updates, names placements and lots, deletes nothing, and
resumes after lock, remove or undo.

**M10. Hiding and warnings.** Hide boxes under free and locked placements; fit and street
warnings (a multi-lot swap is measured against its rectangle and tallest box).
*Tests:* boxes return when the placement moves away; warnings fire just over the limit and not
just under (the maths in CI, the wiring in `mayapy`).

**M11. Locked asset transforms.** In `placements._new`, lock `scale`, `shear`, `rotateX` and
`rotateZ` on the placement; in `placements._group`, lock the group's translate, rotate and
scale. Translate and rotateY stay free, so the artist still moves and turns an asset, and
`scene._follow` can still set them. Footprints read only translate and rotateY, so a scaled
asset or a moved group hid the wrong boxes.
*Tests (mayapy):* swapped and placed assets refuse each locked channel and still take translate
and rotateY; the group refuses a move; one undo still reverses a swap.

**M12. Clear errors for broken inputs.** Each of these goes through CityError, so live update
and the buttons show a warning, never a raw Python error:
- `draw._linked`: nothing linked raises "the city's {boxes group / street ground} was deleted:
  undo the delete, or delete the city and make it again". `draw.update` reads both links before
  changing anything.
- `draw.update`: it looks for the hidden cube only when a box is missing, and if the cube is
  gone, refuses naming `cityBox`. An edit that needs no new box still redraws.
- `scene._paint`: a vertex count other than `map_columns × map_rows` raises "the paint ground's
  mesh was changed (N vertices, the map grid has M): undo that edit, or delete the paint ground
  and press Paint ground again".
- `scene.create_city`: the unit warning reads "the scene unit is {unit}; sizes are read in scene
  units and the defaults suit meters (block_size {default} is {default} {unit} here)", with the
  default from `Params().block_size`.

*Tests (mayapy):* deleting the cube, then an edit needing a new box, warns and undoing the
delete recovers; an edit needing no new box still redraws; deleting `cityBoxes` or
`cityStreets` warns; through `live.tick()` each shows as one warning. A smoothed paint ground
warns, with and without an image. A cm scene's warning says "20 cm here".

**M13. Check before writing.** `scene.redraw` reads and checks everything first: the outline,
the connected centers, the drawn nodes and cube, each placement, and that every channel it will
write is settable. Only then does it write (assets, `draw.update`, the map). `outline()` refuses a
deleted curve ("the city's curve was deleted: undo the delete"); `centers()` reads only connected
elements, as `_placed` does. `live._redraw` turns any other exception into one warning naming the
city. The one-building swap checks each box's lot as the normal swap does. M12's messages drop
"or delete the city and make it again", which orphans every asset.
*Tests (mayapy):* a refused redraw moves no asset and changes no box; a locked translate or
rotateY on an unlocked asset warns, with no traceback and no drift; a deleted curve warns; a
deleted center stops pulling; a one-building swap of a lot with no box is refused.

**M14. Real asset position.** One reader builds a typed record per placement (path, name, locked,
lot ids, world x, z and yaw, extent, link index); redraw, warnings and export use it.
`placement_matrices` takes `worldMatrix[0]`, so a parent or offset-matrix move dirties the city.
The world matrix is split into ground x, z and yaw, and any tilt, scale or shear left refuses
naming the asset. `export._records` uses the same values. `cityBoxes`, `cityStreets` and the
`cityGround` transform get translate, rotate and scale locked. *Spike first:* lock each asset's
USD layers and check that moving a prim inside the stage is refused; if that isn't clean, stop and
come back to you.
*Tests:* after a moved pivot, a rotate axis, an offset matrix, a reparent, a parent group above
`cityPlacements` and a shear on the units child, each asset's footprint matches
`exactWorldBoundingBox`, or the city refuses naming it, and each edit dirties the city; the
export records match the world; moving a drawn group is refused.

**M15. Lot frames.** Each unlocked lot asset is the child of `<name>Frame` under
`cityPlacements`, with locked channels, set from `rules.lot_frame` (translate, `rotateY = -angle`)
on each redraw, with undo off. Lock moves the asset to `cityPlacements` and deletes its frame;
Unlock makes a frame and moves it in, both keeping where it stands, each one undo step. Swap makes
the frame, Remove deletes it. `rules.follow`, the `frame` attribute and `scene._follow` are
deleted. The lost-lot rule and the USD export are unchanged.
*Tests:* M9's follow tests on frames; a nudge, a setting change and two undos before a tick
leave the asset exactly where it was; Lock then Unlock keep the world position; save and reopen
keep the frames.

**M16. Nodes found by their links.** The city node gets a `cube` message link to the cube's shape,
read with `draw._linked`. A box is a child of `cityBoxes` that instances that shape and has a
`lotId`; a copy (which has its own shape) is ignored, with a warning naming it. Remove and Lock act
only on the city's linked placements and their frames. Each redraw links the placements linked to
no city, which are copies, as locked free ones where they stand; adding a stage shape queues one. A
copy stays in its original's lot frame but stops following it, through its offset matrix, as undo
and redo put it back there. Undoing a copy cuts its links, which Maya would crash on.
*Tests:* Remove on a box under a group with an `asset` attribute deletes nothing; a stray child of
`cityBoxes` never becomes a box; a copied box is ignored and the original still updates; a
copied asset hides the boxes under it and is in the export records.

**M17. One asset size.** One `cityusd` function gives an asset file's extent and units, counting
the default, proxy and render purposes on its default prim, at the first frame of an animated one;
Swap, Place and `cityusd.covers` all use it. On scene open (an after-open callback in `live.start`)
and before Export USD, every asset's extent and units are read again and its layers reloaded, but
for one with unsaved edits. A file that can't be used keeps its size with a warning on open, and
stops the export. Swap and Place refuse an asset with no default prim, and warn when it has its own
transform.
*Tests (mayapy and USD):* a proxy-only asset gets its real size; an asset file made bigger hides
the same boxes in Maya after reopen as in the export; a default-prim transform warns.

**M18. Street warning past a flush edge.** `rules.leaves` also counts any footprint corner
strictly outside the polygon. The footprint is first drawn in by a millionth, since on a turned grid
rounding puts a flush corner a hair outside.
*Tests (CI):* `[-10,30]×[0,20]` in the block `[0,20]²` warns; flush on all sides doesn't, at any
grid turn; just inside doesn't.

**M19. One placement module.** No behaviour changes. `Placed`, `placed`, `_stand`, `_copies`,
`link`, `cut_links`, `_join`, `_lock_stages`, `_street_warnings`, `_frame_moves` and
`lot_frame_of` move from `scene.py` to `citymaya/placed.py`, which imports only `draw` and
`rules`; `scene.redraw` stays the orchestration. `_undo_off` and `_one_undo_step` become public
in `citymaya/undo.py`, and every caller uses those.
*Tests (CI):* every suite passes unchanged; a test fails when a `citymaya` module uses another
module's underscore name.

**M20. Left-behind placements aren't copies.** A placement stores its own node UUID in
`placementId` when it is made. A copy is a placement whose stored id isn't its own UUID; joining
writes its own. A placement whose id is its own but that no city links to (its city was deleted)
is never written to, and gets one warning naming it: "hall belongs to no city: undo the city's
delete, or delete it". A placement made before M20 has no id and counts as a copy.
*Tests:* delete the city, then Create city: the old placement keeps its `lotIds` and `locked`, and
the warning names it; undoing both gives back the original exactly; Ctrl+D still joins.

**M21. Copies checked first, in any namespace.** The read phase checks that each copy's
`offsetParentMatrix`, `inheritsTransform`, `lotIds`, `locked` and `placementId` can be set, and
refuses naming the copy before anything is written. `_copies` finds placements in every
namespace.
*Tests:* lock `inheritsTransform` on a placement, then Ctrl+D: one warning naming the copy, no
traceback, nothing written; unlocking it lets the copy join. A copy renamed into a namespace joins.

**M22. The innermost placement.** `placements._owners` maps each selected node to its nearest
placement only. `toggle_lock` follows its placements by UUID across reparents, and anything it
refuses is a CityError.
*Tests:* with placement B parented under A, Remove on B deletes only B, and Lock on B locks only
B with no `ValueError`; selecting a node inside A's units child acts on A.

**M23. Box channels checked.** `draw.ready` checks that translate, rotate, scale and visibility
are free on every box, and refuses naming the box.
*Tests:* a locked `translateX` and a keyed `rotateY` each stop the city naming the box, and nothing
changes.

**M24. Redraw once the cause is fixed.** A city stopped by a drawn node (`draw.ready` or a
deleted drawn node) stays in `live._pending` and is retried at most once a second until it
redraws; its warning shows once (`_warned`).
*Tests:* lock a box's visibility, edit a setting and tick: one warning. Unlock it and advance the
clock: the city redraws with no other edit.

**M25. Groups fully locked.** `_WHOLE_TRANSFORM` moves into `draw`, and `cityBoxes`,
`cityPlacements` and `cityGround` are locked with it. A group whose world matrix isn't identity
stops the city: "cityBoxes was moved or parented: undo that".
*Tests:* an offset matrix on `cityBoxes`, and `cityPlacements` parented under a moved group, each
stop the city naming the group.

**M26. A deleted paint ground refused.** Paint ground sets the city's `has_ground` in its own undo
step. A city with `has_ground` set and no ground connected refuses: "the city's paint ground was
deleted: undo the delete". M12's reshaped-mesh message drops "or delete the paint ground and press
Paint ground again".
*Tests:* paint, then delete the ground: a warning, and `map_values` and box heights don't change;
undo brings the paint back; undoing Paint ground itself leaves no warning.

**M27. Export brings the city up to date.** `export.check` runs `scene.redraw` first and refuses
with its warning.
*Tests:* a locked box visibility and a grid turn: Export refuses naming the box. An edit with no
tick yet, then Export: each unlocked asset in `placements.usda` stands where Maya shows it.

**M28. Layers locked while stopped.** `_lock_stages` runs right after the placements are read,
before any refusal. Layer permissions aren't scene edits, so a refused update still changes
nothing.
*Tests:* save a city stopped on a lost lot and reopen it: the assets' layers are locked; a Swap
while the city is stopped is locked too.

**M29. The stage's file is the asset.** Each placement's stage `filePath` is linked to the city
(`placement_files[i]`, as `placement_matrices` is), so relinking dirties it. `asset` becomes the
path its size was read from: when `filePath` differs, the redraw reads the size again and sets
`asset`. The export writes `filePath`.
*Tests:* relinking a stage to a bigger file hides more boxes after a tick, and the export hides the
same ones.

**M30. Place refuses a crossed outline.** `placements.place` reads the outline inside
`_refused()`, as `add_center` does.
*Tests:* Place with a self-crossing outline warns; no `LayoutError` reaches the button.

**M31. A map image refits.** `scene._grid` keeps the stored grid only while a paint ground is
connected.
*Tests:* load an image, scale the curve 3×, load it again: the grid covers the new bounding box;
with a paint ground connected it stays.

**M32. One frame-center rule.** `citylayout.footprint.lots_rectangle(lots, angle)` gives the
center, width and depth of the rectangle lots fill on the grid. `rules._span` and `lot_frame`, and
`cityusd.layout.frame_center`, call it, and their own copies are deleted.
*Tests (CI and USD):* one lot and a 2×1 rectangle on a turned grid give the same frame center in
Maya's rule and in the export.

### 5. Done when
Every acceptance criterion in the spec has a passing test, the four feedback-loop commands, the
`mayapy` tests and both benchmarks pass, CI is green, and a real drag has been seen updating.

### 6. Risks
- **Drag callbacks** (M4) are the one unproven point. M1 to M3 are needed either way.
- **Grid turning** now happens only on Refit grid. It moves every unlocked placement at once
  and can trigger lost lots, which M9's rule handles.
- **Large ground planes** make painting reads slow. M5 times it on the benchmark outline.
- **The lot id format is now an interface.** M8 parses it, so a change to it in the generator
  breaks multi-lot placements. A CI test pins the format from both sides.
- **Scenes saved before M11** keep unlocked scale on their placements. There are no real users
  yet, so they aren't migrated.
- **Scenes saved before M15** have no lot frames. They aren't migrated either.
- **Locking an asset's USD layers:** M14's spike showed move, rotate, hide, delete and attribute
  edits all refused. mayaUSD doesn't save the locks with the scene, so each redraw sets them. An
  asset's file is locked for the whole scene, so another stage of it there is read-only too.
- **Placements made before M20** have no `placementId`, so they still count as copies: in such
  a scene, deleting the city and making a new one still adopts them. They aren't migrated.
- **A city stopped by a drawn node** retries once a second (M24), so it costs one `generate()` a
  second until the artist fixes it.
