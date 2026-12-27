# Stage 2: 3D

Each prop's chosen picture, or the views sliced from it, becomes a **textured high-poly 3D model** (GLB), made by
[Pixal3D](https://github.com/IgorAherne/Pixal3D). Hi3D can optionally make the shape instead.

## Making the models

Arriving at the 3D stage makes nothing by itself. Use the controls in the viewport's lower-left corner:

- **Generate All 3D** makes the model of every prop that doesn't have an up-to-date one yet. Once every prop has
  one, it reads **Generate All 3D again** and asks before it makes them all anew.
- **Your work by hand is safe.** If a model to be replaced was refined, brushed or painted, or its prop has a mesh you
  [shaped by hand](Stage-4-Retopo#shaping-a-mesh-by-hand-instant-meshes) or a painted bake, the button asks first and
  names the prop. It is left out unless you switch it on in the question. The same goes for an out-of-date model, and
  when going on to Retopo makes the missing models. A prop you
  [went on without](Getting-Started#the-page-layout) gets none there. **Make 3D again** in a prop's own panel asks before
  it replaces such work too.
- **Textures now: YES | NO**: with **NO**, only the shape is made, with its UVs and plain grey maps. It's quicker,
  and suits props that [Omni-Texture](Stage-3-Omni-Texture) will paint anyway.

- **Night run…** goes on past the 3D models: see [below](#night-run).

The panel on the right has **Make 3D model** / **Make 3D again** for the selected prop alone. For a prop that has a
3D model it is there right away. For a prop without one it appears once **Generate All 3D** has run to its end since you
opened the project.

### Models that need a look

A yellow **warning triangle** on a tile, in place of the green check, means the model is made but **may be stretched**:
the hidden side was hard to guess. Turn the model round before you go on. If it is stretched, try another **Seed**, or
add more views, and press **Make 3D again**. If it is fine as it is, press [**Looks fine**](Getting-Started#looks-fine)
under the warning.

### Night run

**Night run…** makes the 3D models, then the clean meshes, then the bakes, one step after the other, without waiting for
you. It first shows how many props each step works on, and which props are left out and why. Nothing starts until you
press **Start**.

- It makes only what is **missing or out of date**, unless you switch on the bakes with changed settings (below).
- It never replaces your work by hand: such a prop is left out and named. A painted bake is made again only if the new
  one [keeps your painting](Stage-5-Projection-and-Export#baking-a-painted-prop-again), and not if the prop's
  [other bake](Stage-5-Projection-and-Export#going-back-to-the-bake-before), which it would delete, has painting of its own.
- Left out as well: tileable textures and props without a picture.
- **One size box** filled in on Retopo: the prop goes all the way to its bake. **No size**: it gets its 3D model only.
- **Several sizes**: a switch in the question, on at first, bakes these props too. The size you picked before is used,
  else the size you baked before, else the largest. (A pick is gone once all of a prop's clean meshes were made anew;
  then the size of its last bake counts.) A pick you make while the run is on its way counts instead. If the size can't
  be made, the prop is not baked in another one, and its tile in Projection says why. With the switch off, these props
  stop after Retopo until you pick a size.
- **Changed bake settings**: a second switch, **off** at first, also bakes again the props that are up to date but whose
  **Texture size** or **Quality** you changed since their bake. It is there only when there is such a prop, and names
  them. What you painted goes onto the new bake; a prop whose painting can't be kept keeps its bake and is named, also
  while the switch is off. A bake that doesn't say what it was made with counts as unchanged, and so does a 2K bake of a
  prop set to 4K ([why](Stage-5-Projection-and-Export)).
- **LODs** follow the size that is baked. If you add a smaller size to a prop that is baked already, with LODs on, only
  the new LOD is baked, also when a Retopo job for that size is waiting already. The bake and what you painted on it stay.
- If an **older Retopo or Projection job** of a prop is still waiting or running, and the run would have to do that step
  again after it, the prop is left out and named. Press **Night run…** again once that job is done.
- 3D-Refine and Omni-Texture are not part of it. A stage you skip in the header is not run.
- If a prop **fails or is stopped in one step**, the later steps leave it out. They never use its older 3D model.
- **Stop** on one of its jobs offers **Stop the whole run** or **Stop only this step**. Finished props keep their results.

You can close or reload the page. Keep the black console window open. The PC does not go to sleep by itself
meanwhile, also while the run waits for a tool that is still being installed (see [Keep this PC awake](Configuration)).

### How the batch runs

All of a job's props are made **together**, step by step: cutting out the background, the rough shape, its
details, the texture, then the mesh.

<details><summary>Order, memory and when models appear</summary>

- Each step's model is read from disk once per job, and only one is in memory at a time.
- Props made from several views go first.
- Each model is saved as soon as it's ready; the 3D viewer shows the models once the whole job is done.

</details>

Pixal3D starts early, as you arrive at the 3D stage, but only takes the graphics card when its job begins. The first
3D job after an install waits for the graphics-card **calibration** to finish.

## Settings

| Setting | Default | What it does |
|---|---|---|
| **Shape** | Pixal3D | Which networks make the shape: **Pixal3D** (faster, follows the picture closely) or **Hi3D** (finer carved detail, slower, from the front picture alone). The texture is always Pixal3D's. A new prop takes the Shape picked last in its project. |
| **Quality** | High 1.5K | The voxel grid: **Standard 1K** (1024) or **High 1.5K** (1536) |
| **High-poly detail** | 500 000 tris | 50 000 to 1 000 000. Fewer triangles make a lighter file. Retopo cleans it up afterwards anyway. |
| **Texture size** | 4K | The colour texture's resolution: 1K, 2K or 4K |
| **Seed** | 0 | Change it for a different take on the same picture |
| **More → Think Steps** | Pixal3D 12, Hi3D 25 | How many steps shape the model (Pixal3D 6 to 32, Hi3D 12 to 50). More take longer. Holds for every model the project makes with that Shape from then on. |
| **More → Faster 3D generation** | off | Runs Pixal3D's conditioning and coarse stages on their fast paths. Applies to every project. It's there only on RTX 30xx and newer. |

**Use these settings for all props** gives every other prop this Shape, Quality, High-poly detail and Texture size.
Each prop keeps its own seed. It asks first, and offers to make the 3D models again now; the old models can't be
brought back. Imported models are never made again. Props you refined, brushed or painted, and props whose clean mesh
you [shaped by hand](Stage-4-Retopo#shaping-a-mesh-by-hand-instant-meshes), get the settings too, but are made again
only if you switch them on in the question.

## Multi-view

If a prop has two or more views (sliced in [Images](Stage-1-Images#slicing-a-sheet-into-views), or imported into the
multi-view slots), Pixal3D makes **one** model from all of them, facing the front view. This needs Pixal3D's
**multi-view models**, a one-time optional download of **22 GB**, plus up to 14 GB of faster-loading copies. The
3D panel offers it.

Until the download finishes, a prop with several views is made from its **front view alone**, and the panel says so.

One of the views must be **Front**. If the views are small slices of a sheet, the panel notes that the model will be
softer than from full pictures.

## Hi3D

[Hi3D](http://hi3d.ai/) refines Pixal3D's coarse shape into finer carved detail. It's slower and uses the front
picture alone.

- Its AI models (**11.4 GB**) download by themselves once the installation is through. If they aren't on your PC and
  no download is running, picking Hi3D asks first, then starts it.
- When the files are in place, a short calibration for Hi3D runs; keep heavy programs closed meanwhile.

While Hi3D is picked, the panel shows "Powered by Hi3D 1.0", as Hi3D's licence asks. See [Licences](Licences).

Hi3D can also refine models you've already made: see [3D-Refine](3D-Refine).

## Viewing and saving

The 3D viewer shows the model with the **map bar** under it: *None* (bare shape), *All* (lit render) or each texture
map on its own. **Wireframe** shows the triangles. See [Viewer and Shortcuts](Viewer-and-Shortcuts).

The **[.glb] [.fbx] [.obj]** buttons save this high-poly model into the project's export folder, as
`exports/<project>/<prop>/H_<prop>.<ext>` (spaces in the name become underscores), and open it in your file manager.
A prop you placed in [All Pivots](All-Pivots) is saved where you put it.

## Touching up the shape

Brushes in the viewport's lower-right corner change the model's shape:

- **Smooth** rounds off flat facets.
- **Sharpen** makes a soft edge crisp.
- **Light** turns the light round the model (Ctrl + moving the pointer does it with any tool).
- **Orbit** puts the brush down.

*Shift + moving sideways* resizes the brush. Ctrl+Z / Ctrl+Y undo and redo, Escape puts the tool down. The shape is
saved into the model's file by itself. **Reset shape** gives the model back the shape it was made with.

## Importing your own 3D model

Bring in a model you already have as a new prop: use **+** under the props list in the 3D stage (*Import 3D model*),
or drop the files onto the workbench.

- Supported formats are `.fbx`, `.glb`, `.gltf`, `.obj`, `.dae`, `.ply`, `.stl` and `.off`, or a `.zip` with the model
  and its textures.
- Drop the whole folder, so textures referenced by the model come along.
- The models are read by the retopology tool, so it has to be installed first.

The model is converted into the GLB the later stages read. Instead of the settings, the panel then shows
**Detected maps**: the texture role guessed for each image file. If a role is wrong, correct it and press **Apply
changes**: the model is converted again. **Back to the guesses** does the same without your corrections. If you brushed,
refined or painted the model, or shaped its clean mesh by hand, both ask first. **Cancel** changes nothing.

## Out-of-date models

A model remembers what it was made from.

- If you choose another picture, or change the views, the model is marked out of date (amber dot) and
  **Generate All 3D** makes it again. Going back to the picture it was made from makes it current again.
- Once the multi-view models are downloaded, a model made from the front view alone is out of date too, so the next
  **Generate All 3D** uses every view.

## Supported cards

Pixal3D runs from GTX 10xx (compute capability 6.1) upward. The installer refuses cards older than a GTX 1060
unless it's started with `--force-pixal3d` (see [Configuration](Configuration#installer-command-line)).

<details><summary>Precision and attention by card</summary>

- On RTX 30xx and newer it runs as designed: bf16, flash attention, SageAttention.
- Older cards use a precision profile: fp16 on RTX 20xx, fp32 on GTX 10xx, with PyTorch's own attention.

</details>
