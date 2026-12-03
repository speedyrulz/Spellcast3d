# Stage 4: Retopo

Retopology rebuilds each prop's dense 3D model as a **clean, light mesh with UVs**, the mesh your game engine will
actually use. You can make up to three sizes per prop and keep the best one.

## Methods

Each prop picks its method at the top of the workbench. Your pick is also the **default from then on**: props without
a clean mesh take it, and every new prop in every project starts with it. Until you pick one, the default is TriFlow.

| Method | Runs on | Result | Licence |
|---|---|---|---|
| **[TriFlow](https://github.com/IgorAherne/triflow)** | graphics card (~4 GB VRAM), about a minute per mesh | triangles laid out in quad-like pairs | **non-commercial only** (a chip says so wherever it's picked) |
| **[LATO.2](https://github.com/IgorAherne/LATO2-stableprojectorz)** | graphics card, about a minute per mesh | an even, clean triangle mesh | MIT |
| **[Instant Meshes](https://github.com/IgorAherne/instant-meshes-py)** | processor | quads; can be shaped by hand with guide strokes | BSD-3-Clause |

TriFlow and LATO.2 output triangles without UVs. Instant Meshes then unwraps them on the processor (xatlas) while the
graphics card moves on to the next prop.

Switching a prop to another method keeps the clean meshes the old method made, as long as they're under 50 000
vertices. Switch back and they're there again without being remade.

## Sizes

The small boxes along the bottom of each prop's tile set its **sizes**, in thousands of vertices: `2` is 2 000
vertices and `0.25` is 250. A prop can ask for up to **three** sizes (0.1 to 99), and gets one clean mesh per size.
The default is a single 2k mesh.

If a size is outside what a method can make, the nearest count it can make is used, and the page says so.

## Running it

Arriving at Retopo makes nothing by itself. The first method's tool starts loading as the page opens. Press
**Retopo All** in the viewport's lower-left corner. It queues **one job per method** (TriFlow, then LATO.2, then
Instant Meshes), so each tool loads once.

## Picking a mesh

The viewport shows a clean mesh with its edges drawn, because topology is what you're judging here. **Wireframe**
under the viewport hides the edges. The boxes at the bottom, one per size, show each variant. Click one to **pick**
it, and a green check marks the pick. A prop with a single size has it picked as soon as it's made.

**Project textures ↓** is ready once every prop has a picked, up-to-date clean mesh.

## Method settings

| Method | Settings |
|---|---|
| TriFlow | **Quad pairing** (how strongly triangles line up in quad-like pairs; 0 to 1, default 0.95), **Seed** |
| LATO.2 | **Seed** |
| Instant Meshes | polygon count, **Output mesh** (quads 4/4, triangles 6/3, quad-dominant 2/4), **Smooth flow**, **Follow borders**, crease angle, smoothing; all set in its viewer |

The unwrap's **UV leniency** (xatlas's chart cost, set in Instant Meshes' viewer) applies to all three methods. A
higher value accepts a little more stretch in exchange for larger UV islands. The default is the top of the range. If
you change a setting after a mesh is made, a note says *Settings changed: make it again to use them*.

### Shaping a mesh by hand (Instant Meshes)

**Shape it by hand in the viewer** opens Instant Meshes' interactive viewer inside the workbench. Set the polygon
count and mesh type there, and draw **guide strokes** to steer the edge flow. **Accept** keeps that mesh and stores the
viewer's settings on the prop.

## Placing the model

The **Move / Rotate** handles on the Retopo and Export pages set where the prop stands in its **saved files**.
A model is made centred on its middle, so a character dropped into a game engine would sink half into the floor.
Drag the arrows or rings over the grid (the files' floor, its centre the origin), or press the button that stands the
model on the floor in one go. The placement is stored on the prop and written into every exported file's vertices.
Bakes, paintings and the other stages' views keep the model as it was made.

## Out-of-date meshes

A clean mesh remembers which 3D model it was made from. A new 3D model marks it out of date, and the next
**Retopo All** remakes it. A new clean mesh in turn makes the prop's bake out of date.
