# Stage 7: All Pivots (optional)

All Pivots sets **where each prop stands in its saved files**. A model is made centred on its middle, so a character
dropped into a game engine would sink half into the floor. Here you stand it on the floor, or move and turn it.

The workbench shows the prop's finished model: its bake, else its clean mesh, else its 3D model (or its Omni-Texture
while that is used). The map bar under it works as in the other viewers; **All** is lit by two still lights from
above, so the shading doesn't move while you place the model.

## Placing a model

The grid is the **floor of the saved files**, and its centre is their **origin**. The buttons are on the left of the
view:

| Button | Key | What it does |
|---|---|---|
| **Move** | **W** | drag an arrow, or a square between two |
| **Rotate** | **E** | drag a ring |
| **Stand it on the floor** | | puts the origin under the middle of the model, in one press |
| **Back as it was made** | | centred on its middle, not turned |

**Ctrl+Z** takes a placement back and **Ctrl+Y** brings it back.

The same buttons are on the [Retopo](Stage-4-Retopo) page. There the Move and Rotate handles start put away; on All
Pivots the Move handles are up from the start.

## What the placement changes

The placement is stored on the prop and written into the vertices of **every model file saved from then on**: GLB, FBX
and OBJ, low poly and high poly. Bakes and paintings keep the model as it was made, and so do the 3D, 3D-Refine, Omni-Texture and Projection views.

## Going on

Nothing is saved on this page. **Export all**, the call to action, saves every prop and goes on to the
[Export stage](Stage-5-Projection-and-Export#export-all).

You may skip this stage (point at its name in the header and press **Skip**). The models then stand as they were made,
or as you placed them before.
