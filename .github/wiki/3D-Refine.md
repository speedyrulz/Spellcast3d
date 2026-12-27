# Stage 3: 3D-Refine (optional)

3D-Refine goes over the 3D models you choose **once more**. It carves the shape finer by the prop's picture, for
cleaner surfaces and crisper edges, then makes the texture again on the new shape. Props you don't choose stay as
they are. Arriving here starts nothing.

To pass over the stage, point at **3D-Refine** in the header and press **Skip**.

## Refining

1. On each prop's tile, pick **Skip**, **1024** or **1536**. This is the grid the model is refined at. 1536 is finer
   and takes two to four times as long. A model made at High 1.5K offers 1536 only; 1024 is there for models made at
   Standard 1K and for your own.
   **Include all** and **Skip all**, above the props, do it for every prop at once. Each prop keeps the grid it had.
2. Press **3D-Refine the chosen** in the viewport's lower-left corner. After a model has been refined once, the button
   reads **3D-Refine the chosen more**.

**Textures now: YES | NO** is next to it. With **NO** only the shape is refined, with plain grey maps. It's about a
fifth quicker, and suits props that [Omni-Texture](Stage-3-Omni-Texture) will paint anyway.

The panel's **Refine this model** / **Refine it once more** does the selected prop alone. For a model that was
refined before it is there right away. For any other it appears once the stage's own button has run to its end since you
opened the project.

A prop can't be refined if it has no 3D model yet, is a tileable texture, or its model was made from another picture
than the prop has now (make it again in [3D](Stage-2-3D) first).

## The pictures it reads

The panel's **Front** and **Back** slots show the pictures the refiner reads the shape by. They're the prop's own, or
ones you give instead (click, drag and drop, or **Paste**). [Omni-Texture](Stage-3-Omni-Texture)'s Front and Back
slots use the same ones.

The refiner reads one picture at a time. The first refinement uses **Front**. The next uses **Back**, if there is
one, then Front again. The slot whose turn is next says so.

## Global Refine Settings

These sit at the foot of the panel and hold for the whole project. They're used the next time models are refined.

| Setting | Default | What it does |
|---|---|---|
| **Refiner** | Direct3D-V3 | **Direct3D-V3** or **Hi3D**. Both carve the model finer; their edges and surfaces come out differently. Hi3D keeps to the model closely. |
| **Way** (Direct3D-V3) | Faithful | **Faithful** sharpens your model's shape without changing it. **Bold** redraws what the picture shows: crisper, but its shapes may change. |
| **Unseen side** | Keep | **Keep** leaves what the picture doesn't show as it is. **Redraw** has the refiner guess it anew; it usually comes out smoother. |
| **Think Steps** | Direct3D-V3 15, Hi3D 25 | Direct3D-V3 8 to 40, Hi3D 12 to 50. More take longer. |
| **Refined detail** | 1 000 000 tris | 50 000 to 4 000 000, counted as for a whole model. Higher keeps finer detail and takes longer: a few minutes more per model at 4M. What was kept comes on top. |

If a model needs more video memory than is free, a refiner may give up some detail. The model then carries a note
saying so.

## Downloads

| Refiner | Download | When |
|---|---|---|
| **Direct3D-V3** | 5.2 GB, about 0.7 GB of it shared with Hi3D | asked for at your first pick of it, or your first refinement with it |
| **Direct3D-V3 Bold** | 1.4 GB more | asked for at your first pick of Bold, or your first Bold refinement |
| **Hi3D** | 11.4 GB | by itself once the installation is through (see [3D](Stage-2-3D#hi3d)) |

They go into the models folder in the background. Refine once the download is through. While Hi3D is picked, the
panel shows "Powered by Hi3D 1.0". See [Licences](Licences).

## Original and refined models

Every model is kept: the one as it was made, and the one each refinement made.

- The switch **Original | Refined 1 | Refined 2 | …**, in the viewport's upper-right corner and at the panel's foot,
  picks between them.
- The one with the green tick is the prop's model, which the later stages use. A new refinement starts from that one.

Under the pictures, the panel says how a refined model was made (refiner, grid, side read, and more).

The **Smooth** and **Sharpen** brushes from [3D](Stage-2-3D#touching-up-the-shape) work here too.

Making a model again in 3D replaces it, refinements included. After you refine or switch models, clean meshes,
Omni-Textures and bakes made before belong to the old model and need making again.

## Your own imported models

An [imported model](Stage-2-3D#importing-your-own-3d-model) has no picture, so give it a **Front** picture first.

- If it has a texture, the new texture is painted from a drawing of your model.
  - With the multi-view models downloaded, **Texture from: Front | All sides** picks which side the drawing is seen
    from.
  - *Front* stays closest to your colours. *All sides* guides every side with your texture, but light colours can come
    out paler.
- If it has no texture, only its shape is refined.
