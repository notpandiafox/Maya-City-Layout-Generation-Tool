# What I want

A Maya tool that lays out a stylized, cartoon-style city (think a DreamWorks film city) inside a closed curve I draw. It fills the city with placeholder boxes that are taller and closer together near the city centers and shorter toward the edge. The boxes are a recommendation: they show the artist or layout person where buildings could go. The artist then puts in their own buildings, made as USD assets. The USD pipeline is the point of it all.

It's for artists working in Maya and for the pipeline equally. The same generator runs without the Maya UI and writes USD that other departments can pick up.

## Must have
- The artist draws a closed NURBS curve, and the city fills the inside of it.
- The artist places one or more center points. Boxes near a center are taller and closer together, and they get shorter and sparser toward the edge.
- The artist can paint a map on the ground. Painting raises or lowers height and density on top of what the center points give.
- Only placeholder boxes. The tool doesn't model buildings.
- Live update: the city changes by itself while the artist drags a center point, edits the curve or paints the map.
- Two ways to put in the artist's own USD buildings:
  - select one or more boxes and swap in a USD asset,
  - bring in an asset and place it anywhere. Boxes it overlaps go away.
- A placed asset keeps its own size. The tool warns when it's much bigger or smaller than the box it replaced, or when it overlaps a street.
- Each placed asset has a lock switch. Locked assets stay put when the city updates. Unlocked ones follow their lot.
- Export to USD in layers, the way a USD studio does it: the generated layout, the roads and the artist's placements each in their own layer, with buildings brought in as references. Regenerating never overwrites the artist's placements.
- The same generator runs without the Maya UI (in `mayapy`) and writes the USD layers.
- A C++ Maya node that computes the layout. Python comes first, the C++ node after.
- Live update stays fast for a city of a few hundred boxes.

## Nice to have
- Road and sidewalk meshes between the blocks:
  - The road is slightly curved, like a real road, so water runs down the sides and into the gutters.
  - The sidewalk is raised on each block's edge.
  - Each intersection is its own piece, with painted lines at the intersections.
  - The meshes are rebuilt live, along with the boxes.
  - The generated roads and sidewalks are a starting point, like the boxes. The artist can replace any road shape, such as the four-way intersection, with their own USD asset, and every matching piece uses it. Regenerating never overwrites that choice.
  - In USD they replace the flat street ground in the streets layer. The artist's own road shapes are saved with their placements. The other layers stay as they are.

## For the portfolio
- A demo video: drawing the curve, moving centers, painting, swapping in buildings, exporting.
- A rendered shot of a city made with the tool.
- A public GitHub repo with the intent, spec and plan docs, the tests and CI.
- A breakdown write-up explaining the design and the USD layer setup.

## Later (deferred)
- Big cities (thousands of boxes or more) with live update.
- A MoonRay render of the city's USD stage.

## Not doing (for now)
- Modeling buildings: no generated facades, kit pieces or detailed shapes.
- Scaling the artist's assets to fit a box.
- Open curves (a main road spine). The curve is always the city's outline.

## Answers so far
- **The curve:** the line drawn in Maya is a closed NURBS curve that marks the city's outline. The city fills the inside of it.
- **Maya:** Maya 2027 with mayaUSD, installed on this PC. Its Python (`mayapy`) is 3.13, mayaUSD is 0.38 and USD is 0.25.11.
- **Languages:** Python first. A C++ Maya node comes later.
- **First milestone:** curve and center points in, boxes out. USD assets come after.
- **Streets:** a straight grid first. Streets that bend to follow the curve or the cartoon look come later.
- **Lost lot:** when an unlocked asset's lot disappears after an update, the tool fails hard and loud with a warning. It never deletes something the artist placed.
- **Live update speed:** it doesn't matter how fast, as long as it looks good, smooth and natural. (The spec turns "smooth" into a number a test can check.)
- **Fit warning:** the artist sets how far off the size can be before it warns.
- **Painting the map:** both. Paint vertex colors on a ground plane in Maya, or load a texture image. The tool combines whichever is there.
- **The C++ node:** it does the generating inside Maya, including live update. The Python generator stays as the simple reference that the tests compare the C++ results against.
- **Renderer:** Arnold first, since it's installed. A MoonRay render of the same USD stage comes later.
- **Name:** City Layout Generation.

## Open questions
