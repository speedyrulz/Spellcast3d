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

### Every prop at once

**Stand all props on the floor**, in the panel on the right, does for every prop what the floor button does for the one
on screen. Spellcast3D measures the props first, then tells you how many will move and asks:

- **Move 12 props** moves all of them. How a prop is turned and how tall it is stay the same.
- **Only the other 9** shows when you moved some of them yourself before, and leaves those where they are. The window names
  them. A prop that still stands where this button put it is not one of them.
- A prop that can't be measured stays where it is, and the window says why.
- A prop without a 3D model is left out.

A prop meant for a wall or a ceiling goes to the floor too. Select it afterwards and move it again.

**Put 12 props back** then shows beside the button. Every prop returns to where it stood before the button first moved it,
except those you placed again since. Stand one of those on the floor again, and it can be put back too. The button is
still there after you reload the page or restart Spellcast3D, until you use it or have placed all of those props anew.
**Ctrl+Z** on this page does the same after a press, until you reload the page. A project opened from a backup starts
without it.

Both buttons wait while the props are being saved. The floor is worked out for the model the workbench shows. When you
make or bake a prop again, its height can change a little: press the button once more. The Export page
[names such props](Stage-5-Projection-and-Export#check-these-props).

## What the placement changes

The placement is stored on the prop and written into the vertices of **every model file saved from then on**: GLB, FBX
and OBJ, low poly and high poly. Bakes and paintings keep the model as it was made, and so do the 3D, 3D-Refine, Omni-Texture and Projection views.

## Real-world size

Type how tall the prop stands in your game into **Height in the saved files**, in metres. The height counts as the
model is turned, and width and depth follow. Every GLB, FBX and OBJ saved from then on has that size; the views and the
bakes keep the size as made. An empty box means as made. The same box is on the Export page.

- **Unreal:** use the FBX. An OBJ holds no unit: its numbers are metres, and Unreal is likely to read them as
  centimetres.
- The low poly and the high poly are scaled alike, so they still lie on top of each other. The low poly can therefore
  differ from the height you typed by a hair.
- A model that can't be measured, or that lies flat, isn't saved at a wrong size: a message says so. Empty the box, or
  turn the model, then save again.

## Going on

Nothing is saved on this page. **Export all**, the call to action, saves every prop and goes on to the
[Export stage](Stage-5-Projection-and-Export#export-all).

You may skip this stage (point at its name in the header and press **Skip**). The models then stand as they were made,
or as you placed them before.
