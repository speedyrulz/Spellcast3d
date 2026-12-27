# Stages 6 and 8: Projection and Export

**Projection** bakes the detailed high-poly model's surface onto the picked clean mesh's UVs. The high poly is the
prop's 3D model, or its [Omni-Texture](Stage-3-Omni-Texture#what-the-later-stages-use) while that is used. The output
is a game-ready low poly with PBR maps, exported as GLB, FBX and OBJ. [Export](#export-all) saves every prop, after
[All Pivots](All-Pivots).

## Running the bake

Press **Project textures ↓** on the Retopo page. It bakes every prop that lacks a fresh bake. In the Projection
stage:

- **Bake N props** bakes the ones still waiting.
- A prop you painted keeps its painting (see [Baking a painted prop again](#baking-a-painted-prop-again)). If
  **Project textures** or **Bake N props** can't keep it, it asks first and names those props. They are left out unless
  you switch them on in the question.
- **Bake textures** (or **Bake again**) bakes the selected prop with its *Bake settings* (it appears once the props
  were baked together, or once no prop is left to bake).
- A bake made before the 3D model, its Omni-Texture or the clean mesh changed gets an out-of-date chip.
- The **High | Low** switch compares the high poly with the bake. A prop with [LODs](#lods) has a button for each.

The bake runs on the **processor**, in Spellcast3D's own baker (*spellbake*, inside Instant Meshes' process). A large
bake is split into bands shaded by several worker processes. The same inputs always give byte-identical files.

### How a texel is baked

For every texel, rays find the matching point on the high poly, and its colour, normals and other values are read
there.

<details><summary>The steps in detail</summary>

1. The low poly is cleaned, its UVs optionally repacked, and its tangent frame computed (MikkTSpace).
2. For every sample in a texel, a ray is cast from just outside the low poly back towards it, and the first
   front-facing hit on the high poly is used. A ray that would start inside another part of the low poly starts past
   it, so a finger resting on a thigh doesn't print onto the thigh.
3. At the hit, the high poly's colour, alpha, roughness, metallic, AO, emissive and detail normal are read.
   Ambient occlusion is ray traced where the high poly has no AO map. A 3D model made in the app keeps its
   full-detail surface beside it: the shape and normals then come from that surface and the paint from the high poly.
   An imported model, or one you shaped with the brushes, is read as it is.
4. Samples are averaged. Texels no ray reached are filled outward from their neighbours, so seams and mip levels
   stay clean.

</details>

## Settings

| Setting | Default | What it does |
|---|---|---|
| **Texture size** | 4K | width and height of every map: 512, 1K, 2K or 4K |
| **Quality** | Good | samples per texel: **Fast** 1, **Good** 4 (smooth edges), **Best** 9 (slowest) |
| **Ray distance** | Automatic | how far rays search: measured from how far the clean mesh lies from the detailed one, or set by hand as a % of the model's diagonal |
| **Ambient occlusion** | on | bake soft contact shadows into the AO map (skipped when the model brings its own AO map) |
| **Normal map for** | OpenGL | **OpenGL** (Blender, Unity, Godot, glTF) or **DirectX** (Unreal, 3ds Max) |
| **Tangent basis** | MikkTSpace | **MikkTSpace** (Blender, Unreal, Unity, Godot 4.4 or newer, Substance) or **Per vertex** (three.js, xNormal) |
| **Hard edges at UV seams** | on, 60° | where a UV seam runs along a bend sharper than the angle, the shading breaks there |
| **Repack UVs** | on | repack the clean mesh's UV islands before baking |
| **Height map** | off | also bake a 16-bit height map |
| **Also bake the smaller sizes as LODs** | off | see [LODs](#lods); shown for a prop with more than one size |
| **Keep my painting** | on | see [Baking a painted prop again](#baking-a-painted-prop-again) |
| **Also write FBX** / **Also write OBJ** | on | write these formats beside the GLB |

*Tangent basis*, the hard edges, *Repack UVs*, the height map and the two *Also write* settings are under **Advanced**. Once a prop's bake is fresh, the save buttons lead
and the settings fold away.

A bake stays as it was made. When you change **Texture size** or **Quality** afterwards, the panel says so, for
example *Baked at 4K, now set to 1K: bake again to use it*, and the [export check](#check-these-props) names the prop.
The tile stays green, and **Bake N props** doesn't bake it again: press **Bake again** for that prop, or switch that on in
the question of a [night run](Stage-2-3D#night-run).
One case is not listed: a 2K bake of a prop set to 4K, because opening a project from before 4K became the default
changes a 2K setting to 4K once.

### The same settings for all props

**Use these settings for all props**, at the end of the bake settings, gives every other prop this prop's settings,
the ones under *Advanced* too. It asks first and names the props whose settings are replaced. Ctrl+Z does not bring
those back. If LODs are off here, props that had LODs no longer export them.

New settings don't change a bake that is already made. So the question also offers to **bake these props again now**.
Props whose painting would not fit the new settings are left out of that unless you switch them on there. Props that
are being worked on, and tileable textures, are left as they are. **Keep my painting** is not taken over: each prop keeps
its own.

## Bakes that need a look

A yellow **warning triangle** on a tile, in place of the green check, means the bake is done but worth checking. Point
at the tile to read why. It shows when, in the bake or one of its [LODs](#lods):

- more than 0.5 % of the texture was missed. If you can see the spots, raise **Ray distance** and bake again.
- some triangles have no UVs and got no texture. Run [Retopo](Stage-4-Retopo) again, then bake.

The prop still counts as done and can be saved. Painting over the spots doesn't remove the triangle; only a new bake
does. Bakes from old versions that saved no such numbers are not marked.

The panel on the right says the same, with [**Looks fine**](Getting-Started#looks-fine) under it: press it once you have
looked and the bake is good.

## LODs

LODs (levels of detail) are smaller versions of a prop that a game engine shows from further away.

1. In [Retopo](Stage-4-Retopo#sizes), give the prop two or three sizes and pick the **largest**.
2. In Projection, open *Bake settings* and turn on **Also bake the smaller sizes as LODs**. It is off for every new
   prop.
3. Bake. The prop's own bake comes first and is **LOD0**. Every size smaller than the picked one becomes LOD1, then
   LOD2.

Good to know:

- Each LOD has its own UVs and textures, at the same texture size. It takes about as long as one more bake, and
  its own disk space.
- **Low** in the switch over the viewport becomes **LOD0 | LOD1 | LOD2**. The numbers in the panel are those of the
  one on screen.
- **Bake the LODs** shows when the bake is up to date and only LODs are missing. It leaves the bake and your painting
  as they are, and uses the settings that bake was made with. **Bake again** makes the bake and all its LODs new.
- Each result is saved as soon as it is made. If you cancel, or a LOD fails, you keep what was made, and
  **Bake the LODs** makes the rest.
- **Only LOD0 can be painted.** The LODs take their textures from the 3D model, without your painting.
- A clean mesh without UVs can't become a LOD.

They are saved as separate files, `L_Prop_name_LOD1` and `L_Prop_name_LOD2` (see [Saving files](#saving-files)). Add
them to the model's LOD slots in your engine by hand.

## Maps

The bake writes, as available: **Base colour**, **Normal** (and a DirectX copy), **Roughness**, **Metallic**,
**AO**, **ORM** (occlusion / roughness / metallic packed), **Emissive**, **Opacity** and **Height**. The map bar
under the viewer shows them on the model (ORM and the DirectX copy have no button).

## Painting on the bake

The baked low poly can be touched up right in the viewport with the **marker** and the **clone stamp** (see
[Viewer and Shortcuts](Viewer-and-Shortcuts#painting-tools)).

- They paint the map the view shows: base colour, roughness, metallic, AO, normal or emissive.
- Strokes are saved into the bake's files a moment after each change.
- A prop can't be painted while it is being baked.
- Painted in two windows at the same time, a map keeps both paintings: the window that saves later takes in what the
  other one painted, and a message says so. Where both painted the same spot, the later one shows. Where you only took a
  stroke back with **Ctrl+Z**, the other window's painting stays. **Ctrl+Z** can't go back past that point on this map.

### Editing a map in another program

At the end of the map bar are two buttons, for the map the view shows (*All* counts as base colour):

- **Save this map** downloads the map as it is now, with your painting, as a PNG.
- **Use my edited map…** loads it again after you changed it in Photoshop, Krita or another program.

The picture must be a PNG with 8 bits a channel, in exactly the map's size. Anything else is refused, with the reason. Its
colours are taken exactly as they are in the file; a colour profile is ignored. The map keeps its own transparency: half
transparent spots of the picture are mixed with the map, and fully transparent ones leave it as it is.

- **Roughness, metallic and AO** need a grey picture. Only that one map changes.
- **Normal**: the map is saved the OpenGL way (green up), whatever **Normal map for** is set to, so edit it the
  OpenGL way too. A picture made for DirectX (green the other way round) is turned over when it clearly fits only that
  way, and a message says so. On a nearly flat map that can't be told: if bumps look like dents, turn over the picture's
  green channel and load it again.
- A loaded map counts as painting: **Ctrl+Z** takes it back, **Ctrl+Y** brings it again, and a new bake keeps it as
  described below. If almost every pixel changed, the whole map counts as painted, so a new bake keeps your picture
  instead of making this map anew.
- If the map was painted on after **Save this map**, here or in another window, Spellcast3D asks before your picture
  replaces that painting. It knows this until you reload the page.
- If there isn't enough memory to keep the old map for **Ctrl+Z**, Spellcast3D asks before it loads the picture.

### Baking a painted prop again

A new bake starts from fresh textures. With **Keep my painting** on (it is, for every prop), what you painted is then put
onto them: for example at 4K instead of 2K, in a better quality or after a new Omni-Texture. Only the spots you painted
are taken over, the rest is the new bake. At another size the painted spots are enlarged or reduced with it.

It works while the new bake has the same UVs. Your painting **can't be kept** if:

- the prop has another clean mesh now, or its clean mesh was made again,
- **Repack UVs** was switched, or with *Repack UVs* on, the **Texture size** changed from or to 512 or 1K (2K and 4K share
  their UVs),
- you painted the normal map, and the **Tangent basis** or the **Hard edges** changed,
- you painted the AO map, and the new bake has none,
- you painted it in an older version that kept no copy of the textures without your painting, or that copy is missing or
  damaged.

Then, or with *Keep my painting* off, Spellcast3D asks before it replaces the painting. If it only turns out while baking,
the bake stops with a message and the prop keeps its painted bake. Only if you said yes before is the rest replaced; what
still fits is kept, and the message says what is missing. The bake you had, with all its painting, is then still there
as [the bake before](#going-back-to-the-bake-before).

If the colours under your painting changed a lot, as after a new Omni-Texture, a message says so: soft edges and light
strokes may then show the old colours. Look at the painted spots. A spot you painted in exactly the colour it already had
does not count as painted.

## Going back to the bake before

When you bake a prop again, the bake it had is kept beside the new one, with its painting and its [LODs](#lods). Press
**Go back to the bake before**, under **Bake again**, to swap the two. The button then says **Go to the newer bake** and
brings that one back, so you can compare them as often as you like. The line under it tells what the other bake is, for
example *2K · baked 3 May, 14:05 · painted · out of date*.

- The view stays as you turned it, and nothing is asked: a swap loses nothing.
- What you paint stays on the bake you painted it on.
- The bake settings that bake was made with come back too. **Also bake the smaller sizes as LODs** and **Keep my painting**
  don't change: they are about the prop's next bake.
- What you marked with **Looks fine** stays with its bake.
- A bake that no longer fits the 3D model, its Omni-Texture or the picked clean mesh comes back marked out of date. You
  can still paint it and save it.
- What you save, and **Export all**, is the bake on screen.
- You can't swap while a bake of the prop waits or runs. While the project is being exported or something in it is still
  being saved, the swap waits, and until then you can't paint on the bake or change its settings.

**A prop keeps two bakes.** Bake again, and the bake on screen becomes the one before; the other one is deleted, unless the
new bake fails or you cancel it. So the next bake always replaces the one you don't see, also from **Project textures** and
in a night run, and also when the one you don't see is the newer one.

If the other bake has painting that did not come onto the bake you see in full and as sharp, **Bake again** asks first.
**Project textures** and **Bake N props** name such props and leave them out unless you switch them on; a night run leaves
them out. One case is not noticed: if all your painting did come along and you then paint over it on the bake you see, the
older bake is deleted without a question, though it is the only one that still has what you painted over. To keep that,
[save the map](#editing-a-map-in-another-program) from the older bake first.

Props baked again before this button existed have no bake before, until you bake them once more. If you delete the other
bake's files yourself, the button goes. If only its model is gone and its painted maps are still there, they are kept in the
prop's folder, in `projection/painted_NNN`.

If you also open the project with an older Spellcast3D that knows only one bake and change the prop there, the other bake
comes back marked out of date.

## Saving files

The **[.glb] [.fbx] [.obj]** buttons (3D and Projection stages) save the selected prop's model and open your file
manager on the result. In Projection they save the model on screen: **Low** is the bake, **High** the high poly.
These files never go through the browser's downloads (only [Save this map](#editing-a-map-in-another-program) does).
Everything goes into the `exports` folder:

```
exports/<project name>/<Prop_name>/
    L_Prop_name.glb                   the low poly: the bake
    L_Prop_name.fbx                   maps embedded
    L_Prop_name.obj + .mtl + L_Prop_name_<map>.png
    L_Prop_name_LOD1.glb / .fbx / .obj, L_Prop_name_LOD2 …   its LODs, each with its own .mtl and maps
    L_Prop_name_retopo.obj            the clean mesh alone (Export all, for a prop that isn't baked)
    H_Prop_name.glb / .fbx / .obj     the high poly (with its .mtl and maps)
    Prop_name_picture_<n>.png         a picture saved with Save in Images (or _marked_<n>.png)
```

`L_` files are the low poly and `H_` files the high poly, so sorting by name keeps each version together. The 3D
stage's buttons save the 3D model itself as the `H_` files.

A LOD that isn't baked is left out, and a message says which one and why. The others keep their numbers.

Names come from the prop's name with spaces turned into underscores. A prop that gets a name another one has already is
[numbered at once](Stage-1-Images#prop-names), so every prop keeps its own folder. Props that share a name from an older
project get `_2`, `_3` in project order. A file of the same name is replaced, and nothing else in the folder is
touched. Renaming a project renames its export folder too.

## Made for: your game engine

**Made for** says which files the project is saved as. It is in Projection, All Pivots and Export, starts at
*All formats*, and is kept with the project. It works at saving only: your bakes and their settings don't change, and
switching needs no new bake.

| Made for | Export all saves |
|---|---|
| **All formats** | GLB, FBX and OBJ, with all maps |
| **Unreal** | FBX with a DirectX normal map, and loose PNGs: base colour, normal, ORM, emissive, opacity, height |
| **Unity** | FBX with an OpenGL normal map, and loose PNGs: base colour, normal, metallic, roughness, AO, emissive, opacity, height |
| **Godot**, **Blender** | GLB with its maps inside (a height map does not fit in a GLB) |

- This goes for the low poly, its LODs and the high poly (see [Without the high poly](#without-the-high-poly)). Only maps the model has are saved.
- **Unreal** and **Unity** decide the direction of the normal map in the saved FBX and OBJ, whatever *Normal map for*
  says.
- The **.glb**, **.fbx** and **.obj** buttons all stay. For Unreal and Unity, **.fbx** comes with the loose maps.
- In the ORM map, red is AO, green roughness and blue metallic. Turn *sRGB* off for it in Unreal.
- Unity's Lit materials read smoothness from a packed map. Spellcast3D doesn't make that one, so the roughness map has
  to be converted by hand.
- A bake made with the *Per vertex* tangent basis is saved with a warning: these engines read MikkTSpace.
- Files an earlier save left in another format stay in the folder.

The engine rules come from the engines' documentation and source code. Tell us if an import looks wrong.

### Collision

**Add collision**, under *Made for*, also saves simple shapes that the engine uses for physics. It is off at first, is
kept with the project, and needs no new bake.

| Made for | Where the shapes go |
|---|---|
| **Unreal** | inside the `.fbx`, as `UCX_` parts, which Unreal takes as the mesh's simple collision |
| **Unity** | in a second file, `L_<Prop>_collision.fbx`: use its parts in Mesh Colliders with *Convex* on |
| **Godot** | inside the `.glb`, as `-convcolonly` nodes, which Godot turns into a static body |
| **All formats**, **Blender** | none: the switch is greyed out, and your choice is kept for the next engine |

- A prop gets 1 to 8 convex shapes. A chair's legs and an arch's opening stay free; small holes are closed.
- They go with the low poly, never with its LODs. A prop without a bake, or whose retopology is skipped, gets them with
  its high poly.
- The save buttons follow the switch too: **.fbx** for Unreal and Unity, **.glb** for Godot.
- A completely flat model is saved without collision, and a message says so.
- A prop that leans over as it was made gets shapes that fit less closely. Turning it in All Pivots changes nothing.
- Making the shapes takes a few seconds per prop, and for Godot it needs the retopology tool installed.
- After you turn it off, a `_collision.fbx` from an earlier save stays in the folder.

## Export all

**Export all**, the call to action on the [All Pivots](All-Pivots) page (on Projection if All Pivots is skipped), saves
**both versions of every prop that has a 3D model**:

- the low poly (`L_`): the bake with its [LODs](#lods), else the clean mesh alone (`L_…_retopo.obj`)
- the high poly (`H_`): the 3D model, or its Omni-Texture while that's in use

A prop without a clean mesh, or whose retopology is skipped, gets the high poly only.

### Without the high poly

**Also save the high poly**, under *Add collision*, is on at first and is kept with the project. Turn it off when your
game only needs the low poly:

- **Export all** then saves no `H_` files for a prop whose bake it saves.
- A prop without a bake, or whose retopology is skipped, still gets its `H_` files (and its collision), so no prop is
  left out. A prop whose bake could not be saved gets its `H_` files too.
- `H_` files of earlier exports stay in `exports` and in your game folder. Remove them yourself if you don't want them.
- The **.glb**, **.fbx** and **.obj** buttons are not changed.

With an engine picked under [Made for](#made-for-your-game-engine), only that engine's files are saved. A change of it, or
of *Add collision* or *Also save the high poly*, on the Export page saves nothing by itself: press **Export all again**.

The page goes to the **Export All** stage at once and saves the props one after another. Each tile says how its prop
did, and the panel lists anything that could not be saved.

The file manager doesn't open by itself: press **Open the exports folder**, then drag the files into your game engine.
**Export all again** saves once more.

**Export this prop** saves only the prop on screen, into `exports` and into your game folder if you chose one. Its files
and folder have the same names as in **Export all**. The other props' tiles keep the result of the last export, and the
messages and **Replace them…** that follow are about this prop only.

### Check these props

**Export all** saves what each prop has, an out-of-date bake too. The Export page names the props worth a look, and
those with a picture but no 3D model, which it can't save, the worst first:

| Listed as | A click on the name opens the prop in |
|---|---|
| **No 3D model yet, so not exported**: the prop has a picture, but nothing to save | 3D |
| **Bake out of date** | Projection, or Retopo while its clean mesh can't be baked |
| **Only the heavy 3D model**: no clean mesh, while other props have one | Retopo |
| **Clean mesh, but no bake** | Projection, or Retopo while its clean mesh can't be baked |
| **Texture size or Quality changed since the bake** (see [Settings](#settings)) | Projection |
| **LODs missing** | Projection |
| **Baked, but check it** (see [Bakes that need a look](#bakes-that-need-a-look)) | Projection |
| **Clean mesh, but check it** (see [Clean meshes that need a look](Stage-4-Retopo#clean-meshes-that-need-a-look)) | Retopo |
| **3D model may be stretched** (see [Models that need a look](Stage-2-3D#models-that-need-a-look)) | 3D |
| **No longer on the floor** (see below) | All Pivots |
| **No real-world height, unlike the others** (some props have one) | Export, where its height box is |
| **Same name** (with the numbered folder a prop gets) | Export: rename it on its tile |

- The list never stops the export. It stays after the saving, and shows nothing when all is well.
- A long line ends in **and N more**: click it to see the rest.
- Once the saving has warned that a prop's LOD was not saved, that prop is not listed again under **LODs missing**.
- **Only the heavy 3D model** leaves out props whose size boxes on Retopo are all empty, and your own models under
  50 000 triangles. Nothing is listed there while Retopo is skipped in the header.
- A clean mesh that only lacks UVs is not listed (its missing or old bake is). One with another fault is listed even if its
  bake is under **Baked, but check it** too: more **Ray distance** doesn't mend the mesh.
- **No longer on the floor**: [Stand all props on the floor](All-Pivots#every-prop-at-once) placed the prop, and a newer
  model of it would stand elsewhere by more than 1 % of its size. Nothing moves by itself: press that button again. If you
  placed other props yourself, choose **Only the other …** in its window, and yours stay where they are. Props you placed
  yourself are never listed.
- Props whose retopology is skipped are not listed for bakes or LODs. Tileable textures are not listed.
- Props of an older project may share a name. Their folders are numbered in project order, so renaming or deleting the
  first gives its folder to the second (undoing the deletion gives both their own back). Rename those in numbered
  folders once, and each keeps its own.
- A prop whose bake is out of date has an amber dot on its tile here, not the green check.

### Your game folder

**Game folder**, on the Export page, lets **Export all** put the files straight into your game project. Press
**Choose folder…** and pick a folder there, for example `Assets/Props`. Everything is still saved into `exports` first.

- Each prop gets a folder of its own, as in `exports`. Pick your engine under
  [Made for](#made-for-your-game-engine) as well: with *All formats* the engine would get each model three times.
- The high poly (`H_`) files go there too, unless [you leave them out](#without-the-high-poly).
- A file is replaced only while it is still what Spellcast3D last put there for that prop. Files that did not change are
  left alone.
- A file you changed there, one from somewhere else, or one that now belongs to another prop of the same name stays.
  The page says so, and **Replace them…** lists all these files and asks you first.
- **Nothing there is ever deleted.** After you rename or delete a prop, or change *Made for*, the old files stay:
  remove them in your engine.
- The folder belongs to this project on this PC. It is not in the project's files, so a backup opened elsewhere starts
  without one.
- It can only be chosen and filled from a page opened at `127.0.0.1` on the PC Spellcast3D runs on.
- A whole drive, or a folder of Spellcast3D itself, can't be picked.
- The **.glb**, **.fbx** and **.obj** buttons save into `exports` only.
- Whether the engine imports the changed files by itself is up to the engine.

The viewport shows each prop's finished model where it stands in its saved files (see [All Pivots](All-Pivots)).
Rigging (skeletons for characters) is planned.
