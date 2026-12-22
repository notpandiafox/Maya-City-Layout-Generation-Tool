# Spec: Maya tool

> Derived from [docs/intent.md](../intent.md). Covers the Maya side: reading the scene,
> drawing the city, live update, painting, and placing USD assets. USD export (including the
> `mayapy` run) and the C++ node each get their own spec. **Draft 1, approved: the suggested defaults are confirmed.**

### Definitions
- **City:** one node in the scene holding the settings, plus what it draws. One city per scene.
- **Outline:** a closed NURBS curve the artist drew, sampled into points. Height (Y) is ignored;
  the city lies on the ground, y = 0.
- **Center:** a locator connected to the city.
- **Box:** the placeholder for one built lot, named after its lot id.
- **Placement:** an artist's USD asset in the city, either **on a lot** or **free**.
- **Lock:** a locked placement stays where it is. An unlocked one follows its lot.

### Settings
The city node has one attribute per `Params` field (same names and defaults as the generator),
plus `fit_tolerance` and `grid_angle`. Editing one updates the city. They are saved with the
scene. Create city sets `grid_angle` to the angle the generator picks; after that only
**Refit grid** or the artist changes it, so curve edits never turn the grid.
The city node's inputs are connected, not copied: the curve's world-space shape and each
center's position. The painted map is stored on the node as a grid of values, rewritten when
the paint or image changes. That lets a compute node (the C++ node spec) recompute by itself.

### Window
Buttons: **Create city** (from the selected curve), **Refit grid**, **Add center**,
**Paint ground**, **Load map image**, **Swap asset** (with a **One building** check box),
**Place asset**, **Lock / Unlock**, **Remove asset**, **Export USD**.
It only triggers actions; all state lives in the scene, so closing it changes nothing.

### Drawing and live update
1. Create city samples the curve, places one center at the outline's middle (its area
   centroid), stores the grid angle, and draws one selectable box per built lot, and the streets'
   ground.
2. The city redraws while the artist drags a center, edits the curve, paints the map or changes
   a setting. No button press.
3. Boxes are output: an edit made directly to a box is overwritten by the next update.
4. When the input is bad (open curve, self-crossing, bad setting), the last good city stays
   and a warning says why. It recovers when the input is fixed. Deleting what the city drew
   (its boxes group, hidden cube or street ground) or changing the paint ground's mesh is bad
   input too: the warning says to undo it or make the node again.
5. An outline too small for any lot shows a warning naming `block_size`.

### Painted map
6. Paint ground makes a ground plane covering the outline, ready for Maya's vertex paint tool.
7. Load map image reads a texture laid over the outline's bounding box.
8. Mid grey is 0, white +1, black -1. Unpainted is 0. With both paint and image, they add,
   clamped to [-1, 1].

### Placements
9. **Swap:** select boxes, pick a USD file. Each box is replaced by that asset, centered on its
   lot and turned to the grid. Unlocked by default. With **One building** on, the selected
   boxes get one asset together instead. Their lots must lie in one block. The building covers
   the smallest rectangle of lots holding them (empty lots inside it included), is centered on
   it, and turned to the grid.
10. **Place:** pick a USD file; it appears as a free placement the artist moves anywhere.
    Locked by default.
11. Boxes that a locked or free placement overlaps are hidden, and return when it moves away
    or is removed. An unlocked lot placement hides the boxes of all its lots.
12. An unlocked placement keeps its offset and rotation relative to its lot, so an artist's
    nudge is never undone.
13. Assets are never scaled by the artist's sizes or the box's: only units and up-axis are
    converted, from the USD file's settings to the scene's. An asset's scale, shear, rotateX
    and rotateZ are locked, and so is the placements group's transform, so what an asset hides
    always matches what it shows.
14. **Fit warning:** after a swap, warn if the asset's width, depth or height differs from the
    box's by more than `fit_tolerance`. A one-building swap compares against its rectangle's
    footprint and its tallest box.
15. **Street warning:** warn when a placement's footprint leaves its block or the outline.
16. **Lost lot:** if an update would remove the lot under an unlocked placement, the city stops
    updating, keeps the last good layout, and reports an error naming the placements and lots.
    It resumes once the artist locks or removes them, or reverts the edit. A placement is never
    deleted or moved by this. A placement on several lots counts as lost if any of them is.
17. Each placement stores its asset path, transform, lot ids and lock, for the USD export spec
    to read.

### Scene behaviour
18. Save and reopen restores the city, placements and locks, and live update resumes.
19. A button action is one undo step. Live redraws add no undo steps of their own.

### Non-functional
- Uses `citylayout.generate()` as is (its one addition is the optional `angle`, M0), with no copy
  of its logic. Maya code is a separate package that imports it.
- Python. The C++ node later takes over the computing behind the same attributes.
- **Speed:** one update of a 500-lot city, generate plus redraw, takes under 100 ms in Maya.

### Acceptance criteria
- A circle curve and one center give boxes matching `generate()` on the sampled points.
- A new city has one center at its middle. A curve edit never turns the grid; Refit grid
  turns it to the generator's choice.
- Moving a center, a curve CV, a painted vertex or a setting changes the boxes with no other
  action.
- A bad curve leaves the last good city and warns.
- Painted white raises boxes, black lowers them; image and paint add.
- A swapped asset has scale 1 (after unit conversion) and sits on its lot.
- A placement refuses scale and tilt. Deleting a drawn node or reshaping the paint ground warns
  and keeps the last good city.
- A locked placement doesn't move through any update; an unlocked one follows its lot.
- Fit and street warnings fire just over the limit and not just under.
- A lost lot stops updates, names the placement, and deletes nothing.
- Save and reopen gives the same city, and it still updates.
- One undo reverses a swap.
- Two boxes swapped as one building give one asset centered between them, hiding both. Boxes
  in two blocks are refused with a message naming the street.
- The speed target is met on 500 lots.

### Resolved open questions
| Question | Decision |
|---|---|
| `fit_tolerance` | 0.25 (25%) |
| Scene units | Meters, so the default 60-unit tower is 60 m. Sizes are read in scene units; Create city warns if the scene isn't in meters, giving block_size in its unit |
| How an asset appears in Maya | A mayaUSD stage shape pointing at the file |
| Grid change under unlocked assets (e.g. `block_size`) | Same lot id can then mean a different spot; the asset follows the id |
| Outline sampling | 200 points |
| No centers | Create city places one real center at the middle, so curve edits don't move "downtown" |
| Grid angle | Stored when the city is made; only Refit grid recomputes it, as one undo step |
| A building across a street | Use Place |

### Out of scope
USD export and the `mayapy` run (their own spec, `docs/usd-export/spec.md`), road and
sidewalk meshes, bending streets, several cities in one scene, the C++ node.

### Flagged concerns
- **The grid turns only on Refit grid.** That moves every lot and unlocked asset at once, and
  can lose lots under unlocked placements (the lost-lot rule applies).
- **Redraw cost** is likely the real speed limit, not the generator. The plan should measure it
  first.
- **Scope:** this is large. The plan should build it in slices that each work on their own:
  draw, live update, painting, placements.
