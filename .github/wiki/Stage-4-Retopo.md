# Stage 5: Retopo

Retopology rebuilds each prop's dense 3D model as a **clean, light mesh with UVs**, the mesh your game engine will
actually use. You can make up to three sizes per prop and keep the best one.

## Methods

Each prop picks its method at the top of the workbench. Your pick is also the **default from then on**: props without
a clean mesh take it (not ones you picked a method for yourself), and every new prop in every project starts with it.

Until you pick one, the default is TriFlow.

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

The sizes smaller than the picked one can become the prop's [LODs](Stage-5-Projection-and-Export#lods).

If a size is outside what a method can make, the nearest count it can make is used, and the page says so:

| Method | Vertices |
|---|---|
| TriFlow | 250 to 99 000 |
| LATO.2 | 200 to 10 000 |
| Instant Meshes | 100 to 100 000 |

**Use these sizes for all props**, in the panel on the right, gives every other prop the sizes of the selected one.
Each prop keeps its method and seed. It asks first, and offers to make the clean meshes that are missing. A prop may
switch to another clean mesh; its bake is then out of date. Props whose boxes are all empty stay skipped. Props with a
painted bake or a mesh shaped by hand are left out unless you switch them on in the question.

**Empty all of a prop's boxes** to skip its retopology: no clean mesh is made, Projection leaves it out, and
[Export all](Stage-5-Projection-and-Export#export-all) saves its detailed model only.

## Running it

Arriving at Retopo makes nothing by itself. The first method's tool starts loading as the page opens.

- Press **Retopo All** in the viewport's lower-left corner. It queues **one job per method** (TriFlow, then LATO.2,
  then Instant Meshes), so each tool loads once.
- **Stop** during a mesh: TriFlow and Instant Meshes can't stop in the middle of one, so they finish and save it
  first. No further mesh is started.
- The panel on the right also has a button for the one prop: **Make it again**, or **Make clean mesh** for a method or
  size it has none of yet. It is there as soon as the prop has a clean mesh, of any method. For a prop without one it
  shows once **Retopo All** has done its work since you opened the project.
- **Your work by hand is safe.** A prop with a mesh you [shaped by hand](#shaping-a-mesh-by-hand-instant-meshes) is
  named in a question first, and left out unless you switch it on, whenever it would stop using that mesh: it is made
  again (its 3D model is newer, the prop now uses another method, or its size is made anew), or the new mesh of the
  prop's only size takes its place. Sizes added beside it, while it stays the picked one of several, ask nothing. When
  every prop has its clean meshes, **Retopo All again** also names painted bakes. **Make clean mesh** and
  **Make it again** ask too. A shaped mesh left out stays out of date, so Retopo does not let that prop go on to Projection yet.

## Picking a mesh

The viewport shows a clean mesh with its edges drawn, because topology is what you're judging here.

- **Wireframe** under the viewport hides the edges, and the **High | Low** switch compares with the 3D model.
- The boxes at the bottom, one per size, show each variant. Click one to **pick** it, and a green check marks the pick.
- A prop with a single size has it picked as soon as it's made.

**Project textures ↓** is ready once every prop has a picked, up-to-date clean mesh. If only some have none, it asks
whether to go on without them. A prop with several sizes and none picked is left out of every bake until you pick one,
and so is one whose sizes are all still being made. Only a [night run](Stage-2-3D#night-run) can pick for you: its
question has a switch for that.

### Clean meshes that need a look

A yellow **warning triangle** on a tile, in place of the green check, means the clean mesh is made but worth checking.
Point at the tile to see why; the panel on the right says what to try. It shows when the clean mesh:

- has **holes** (with TriFlow: only if it is more open than the 3D model; with LATO.2: also if the 3D model is just as
  open),
- **folds over**, or has faces that point inward,
- **lacks a part** of the 3D model, or does not line up with it,
- has **no UVs**, so it can't be baked.

Instant Meshes checks only the UVs. Look at its meshes yourself: no triangle does not mean that they have no holes.

Looked at the picked clean mesh and it is good? Press [**Looks fine**](Getting-Started#looks-fine) under the warning. One
without UVs can't be ticked off: it can't be baked.

The clean mesh you picked is the one that counts. While none is picked, every size counts, and the tile names the ones to
check. More or fewer vertices than you asked for marks nothing. The mark stops nothing: apart from a mesh without UVs,
you can bake it as it is.

## Method settings

| Method | Settings |
|---|---|
| TriFlow | **Quad pairing** (how strongly triangles line up in quad-like pairs; 5 to 100%, default 95%), **Seed** |
| LATO.2 | **Seed** |
| Instant Meshes | polygon count, **Output mesh** (quads 4/4, triangles 6/3, quad-dominant 2/4), **Smooth flow**, **Follow borders**, crease angle, smoothing; all set in its viewer |

The unwrap's **UV leniency** (xatlas's chart cost, set in Instant Meshes' viewer) applies to all three methods. A
higher value accepts a little more stretch in exchange for larger UV islands. The default is the top of the range.

If you change TriFlow's **Quad pairing** or a TriFlow or LATO.2 **Seed** after a mesh is made, a note says
*Settings changed: make it again to use them*.

### Shaping a mesh by hand (Instant Meshes)

**Shape it by hand in the viewer** opens Instant Meshes' interactive viewer inside the workbench. Set the polygon
count and mesh type there, and draw **guide strokes** to steer the edge flow. **Accept** keeps that mesh and stores the
viewer's settings on the prop. Renaming the project keeps strokes you have not accepted yet.

## Placing the model

The **Move / Rotate** handles on the left of the view (also on [All Pivots](All-Pivots)) set where the prop stands in
its **saved files**. See [All Pivots](All-Pivots) for how they work.

## Out-of-date meshes

A clean mesh remembers which 3D model it was made from. A new 3D model marks it out of date, and the next
**Retopo All** remakes it. A new clean mesh in turn makes the prop's bake out of date.
