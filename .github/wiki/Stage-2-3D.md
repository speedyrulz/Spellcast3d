# Stage 2: 3D

Each prop's chosen picture, or the views sliced from it, becomes a **textured high-poly 3D model** (GLB), made by
[Pixal3D](https://github.com/IgorAherne/Pixal3D). Hi3D can optionally make the shape instead.

## Making the models

Arriving at the 3D stage makes nothing by itself. Use the buttons in the viewport's lower-left corner:

- **Generate 3D** makes the model of every prop that doesn't have an up-to-date one yet.
- **Without textures** makes only the shape, with its UVs and plain grey maps. It's quicker, and suits props that
  [Omni-Texture](Stage-3-Omni-Texture) will paint anyway.

**Make 3D again** in the settings panel remakes the selected prop.

### How the batch runs

All of a job's props are made **together**, step by step: cutting out the background, the rough shape, its
details, the texture, then the mesh. Each step's model is read from disk once per job, and only one is in memory at a
time. Props made from several views go first. Each finished model is saved, and shows up, as soon as it's ready,
while the others are still being made.

Pixal3D starts early, while you're still in Images, but only takes the graphics card when its job begins. The first
3D job after an install waits for the graphics-card **calibration** to finish.

## Settings

| Setting | Default | What it does |
|---|---|---|
| **Shape** | Pixal3D | Which networks make the shape: **Pixal3D** (faster, follows the picture closely) or **Hi3D** (finer carved detail, slower, from the front picture alone). The texture is always Pixal3D's. A new prop takes the Shape picked last in its project. |
| **Quality** | High 1.5K | The voxel grid: **Standard 1K** (1024) or **High 1.5K** (1536) |
| **High-poly detail** | 300 000 tris | Fewer triangles make a lighter file. Retopo cleans it up afterwards anyway. |
| **Texture size** | 4K | The colour texture's resolution: 1K, 2K or 4K |
| **Seed** | 0 | Change it for a different take on the same picture |
| **More → Faster 3D generation** | off | Runs Pixal3D's conditioning and coarse stages on their fast paths. Applies to every project. It changes something only on RTX 30xx and newer. |

## Multi-view

If a prop has two or more views (sliced in [Images](Stage-1-Images#slicing-a-sheet-into-views), or imported into the
multi-view slots), Pixal3D makes **one** model from all of them, facing the front view. This needs Pixal3D's
**multi-view models**, a one-time optional download of **22 GB**, plus up to 14 GB of faster-loading copies. The
3D panel offers it.

Until the download finishes, a prop with several views is made from its **front view alone**, and the panel says so.

## Hi3D

[Hi3D](http://hi3d.ai/) refines Pixal3D's coarse shape into finer carved detail. Its models (**11.4 GB**) are never
part of the installation. Picking Hi3D for a prop while they aren't on your PC asks first, then starts the
download. It's slower and uses the front picture alone. When the files are in place, a short calibration for Hi3D
runs; keep the graphics card quiet meanwhile.

While Hi3D is picked, or made the model shown, the panel shows "Powered by Hi3D 1.0", as Hi3D's licence asks. See
[Licences](Licences).

## Viewing and saving

The 3D viewer shows the model with the **map bar** under it: *None* (bare shape), *All* (lit render) or each texture
map on its own. **Wireframe** shows the triangles. See [Viewer and Shortcuts](Viewer-and-Shortcuts).

The **[.glb] [.fbx] [.obj]** buttons save this high-poly model into the export folder, as
`exports/<project>/<prop>/<Prop>_high.<ext>`, and open it in your file manager.

## Importing your own 3D model

Bring in a model you already have as a new prop: use **+** under the props list in the 3D stage, *Import 3D model*,
or drop the files onto the workbench. Supported formats are `.fbx`, `.glb`, `.gltf`, `.obj`, `.dae`, `.ply`, `.stl`
and `.off`. Drop the whole folder, so textures referenced by the model come along.

The model is converted into the GLB the later stages read. Instead of the settings, the panel then shows
**Detected maps**: the texture role guessed for each image file. If a role is wrong, correct it and the model is
converted again.

## Out-of-date models

A model remembers what it was made from. If you choose another picture, or change the views, the model is marked out
of date (amber dot) and **Generate 3D** makes it again. Going back to the picture it was made from makes it current
again. Once the multi-view models are downloaded, a model made from the front view alone is out of date too, so the
next **Generate 3D** uses every view.

## Supported cards

Pixal3D runs from GTX 10xx (compute capability 6.1) upward. On RTX 30xx and newer it runs as designed: bf16, flash
attention, SageAttention. Older cards use a precision profile: fp16 on RTX 20xx, fp32 on GTX 10xx, with PyTorch's
own attention. The installer refuses cards older than a GTX 1060 unless it's started with `--force-pixal3d` (see
[Configuration](Configuration#installer-command-line)).
