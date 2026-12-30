# Spec: Maya tool

> Derived from [docs/intent.md](../intent.md). Covers the Maya side: reading the scene,
> drawing the city, live update, painting, and placing USD assets. USD export (including the
> `mayapy` run) and the C++ node each get their own spec. **Draft 3, approved.** Draft 3 adds the second council's fixes (reqs 4, 7, 13, 17, 18, 21, 22).
> Draft 2 added the first council's fixes (reqs 4, 12, 13, 15, 18, 19).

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
plus `fit_tolerance`, `grid_angle` and the five road settings of
[the road meshes spec](../road-meshes/spec.md). Editing one updates the city. They are saved with
the scene. Create city sets `grid_angle` to the angle the generator picks; after that only
**Refit grid** or the artist changes it, so curve edits never turn the grid.
The city node's inputs are connected, not copied: the curve's world-space shape and each
center's position. The painted map is stored on the node as a grid of values, rewritten when
the paint or image changes. That lets a compute node (the C++ node spec) recompute by itself.

### Window
Buttons: **Create city** (from the selected curve), **Refit grid**, **Add center**,
**Paint ground**, **Load map image**, **Swap asset** (with a **One building** check box),
**Place asset**, **Lock / Unlock**, **Remove asset**, **Swap shape** and **Reset shape** (for the
road shape picked in a list above them), **Export USD**.
It only triggers actions; all state lives in the scene, so closing it changes nothing.

### Drawing and live update
1. Create city samples the curve, places one center at the outline's middle (its area
   centroid), stores the grid angle, and draws one selectable box per built lot, and the
   roads ([road meshes spec](../road-meshes/spec.md), rules 14 to 17).
2. The city redraws while the artist drags a center, edits the curve, paints the map or changes
   a setting. No button press.
3. Boxes are output: an edit made directly to a box is overwritten by the next update.
4. When the input is bad (open curve, self-crossing, bad setting), the last good city stays
   and a warning says why. It recovers when the input is fixed. Deleting the curve or
   what the city drew (its boxes group, hidden cube or roads), deleting the paint
   ground, or changing its mesh, is bad input too: the warning says to undo it. So is a box whose
   translate, rotate, scale or visibility is locked, keyed or connected: the warning names it.
   Deleting a center is a normal edit: it stops pulling the city. A refused update changes
   nothing in the scene, assets included. Once the cause is fixed, the city redraws by itself,
   with no other edit.
   Only the city's own nodes count, found by their links to it: a copy of a box, or anything
   else put under the city's groups, is never drawn or moved, and a copied box gets a warning.
5. An outline too small for any lot shows a warning naming `block_size`.

### Painted map
6. Paint ground makes a ground plane covering the outline, ready for Maya's vertex paint tool.
7. Load map image reads a texture laid over the outline's bounding box. Loading one again lays
   it over the bounding box as it is now, unless a paint ground is connected: that keeps the grid,
   so paint and image line up.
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
    nudge is never undone. It is the child of a **lot frame**, a transform the city moves to
    its lot, and the nudge lives in the asset's own translate and rotateY, so undo always puts
    it back exactly. Lock moves it out of its frame to the placements group, and Unlock back
    into a frame, both keeping where it stands.
13. Assets are never scaled by the artist's sizes or the box's: only units and up-axis are
    converted, from the USD file's settings to the scene's. What an asset hides always matches
    what it shows: footprints come from where it stands in the world. A scale, shear or tilt
    from any source (a pivot, a parent, a rotate axis, an offset matrix) stops the city with a
    warning naming the asset. An asset's scale, shear, rotateX and rotateZ are locked, and so
    is the whole transform of the city's groups and the paint ground, offset matrix included. A
    group parented or moved anyway stops the city. Edits inside an asset's USD stage are
    refused: the city keeps every asset's USD layers locked, even while it is stopped, so an
    asset file is edited in a scene without the city.
14. **Fit warning:** after a swap, warn if the asset's width, depth or height differs from the
    box's by more than `fit_tolerance`. A one-building swap compares against its rectangle's
    footprint and its tallest box.
15. **Street warning:** warn when any part of a placement's footprint leaves its block or the
    outline. A footprint flush with an edge is inside.
16. **Lost lot:** if an update would remove the lot under an unlocked placement, the city stops
    updating, keeps the last good layout, and reports an error naming the placements and lots.
    It resumes once the artist locks or removes them, or reverts the edit. A placement is never
    deleted or moved by this. A placement on several lots counts as lost if any of them is.
17. Each placement stores its asset path, transform, lot ids and lock, for the USD export spec
    to read. Its asset is the file its stage shows: relinking the stage to another file is a
    normal edit, and the city reads the new file's size.
18. **Copies:** a placement duplicated in Maya (Ctrl+D) joins the city at the next update, as a
    locked free placement where it stands, whatever namespace it is in. A copy the city can't
    join, because an attribute joining sets is locked, stops the city with a warning naming it.
    A placement a deleted city left behind isn't a copy: the city never changes it, and warns
    once naming it. Lock and Remove act only on the city's placements.
19. **Asset size:** an asset's size comes from its file, counting its default, proxy and render
    geometry, by the same rule the USD export uses. It is read again when the scene opens and
    before Export USD, so an asset re-published bigger hides the same boxes in Maya and in the
    export. Swap and Place warn when the asset's default prim has a transform of its own, since
    the city replaces it.

### Scene behaviour
20. Save and reopen restores the city, placements and locks, and live update resumes.
21. A button action is one undo step. Live redraws add no undo steps of their own. Lock and
    Remove act on the placements selected, or on the innermost placement holding the selection,
    never on a placement around it.
22. Export USD first brings the city up to date, and refuses with the city's warning while the
    city is stopped, so the export always matches what Maya shows.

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
- After a moved pivot, a parent, a rotate axis or an offset matrix, an asset's footprint matches
  its bounds in the world, or the city warns naming it.
- A refused update moves no asset. Deleting the curve warns with no traceback; a deleted center
  stops pulling. Two undos before a redraw put an unlocked asset back exactly.
- Remove under a group the city doesn't own deletes nothing of it. A copied box is ignored; a
  copied asset hides the boxes under it and is exported.
- An asset with only proxy or render geometry has its real size. An asset file made bigger hides
  the same boxes in Maya after reopen as in the export.
- A locked placement doesn't move through any update; an unlocked one follows its lot.
- Fit and street warnings fire just over the limit and not just under.
- A lost lot stops updates, names the placement, and deletes nothing.
- Save and reopen gives the same city, and it still updates.
- One undo reverses a swap.
- Two boxes swapped as one building give one asset centered between them, hiding both. Boxes
  in two blocks are refused with a message naming the street.
- Deleting the paint ground warns and keeps the painted map. A box with a locked or keyed
  channel stops the city naming it, and freeing it redraws the city with no other edit.
- Loading a map image again after the outline grew covers the new bounding box.
- An offset matrix or a parent on the city's groups stops the city. A city reopened stopped
  keeps its assets' USD layers locked.
- Relinking a stage to a bigger file hides more boxes, in Maya and in the export.
- A copy in a namespace joins. A copy that can't be joined warns naming it, with no traceback.
  Deleting the city and making a new one leaves the old placements' lots and locks as they
  were, with a warning naming them.
- With one placement parented under another, Lock and Remove on the inner one leave the outer
  one alone.
- Export USD while the city is stopped refuses with the city's warning; after an edit with no
  redraw yet, it writes each asset where Maya shows it.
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
| How an unlocked asset follows its lot | As a child of a lot frame the city moves, as in the USD export, so undo is always exact |
| A copied asset (Ctrl+D) | Joins the city as a locked free placement |
| Where an asset's size comes from | Its file, read again on open and before Export USD |
| Edits inside an asset's USD stage | Refused: each redraw locks the asset's USD layers (M14's spike) |
| Placements a deleted city left behind | Ignored and warned about, never adopted: their lots may mean other spots in a new city |
| Deleting the paint ground | Refused: undo the delete. To clear the paint, paint it grey |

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
