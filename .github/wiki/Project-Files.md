# Project Files

Where your work is stored, and how. Everything is plain files: back up a project with one click
([below](#back-up-or-move-a-project)), or by copying its folder.

## The folders

```
spellcast3d/
  projects/
    .state.json                     which project was opened last
    .trash/                         empty untitled projects are moved here, never erased
    <project>/
      project.json                  the project: its props, their settings and results
      project.json.bak              the version before the last save
      props/<prop_id>/              one folder per prop (below)
      deleted/<prop_id>_<time>/     deleted props, until you remove them for good
      temp/                         the tools' scratch space during a job; cleared afterwards
  exports/
    <project name>/<Prop_name>/     the files you save (see Projection and Export)
  prompt-library.json               your prompt library, shared by every project
  spellcast3d-config.ini            your image generator and model sizes
  code/settings.json                your Settings overrides
  code/game-folders.json            each project's game folder on this PC
```

None of these are tracked by git, so updates never touch them.

### Deleted props and disk space

The project menu's **Deleted props and disk space…** shows what each prop uses and lists the deleted props.

- **Restore** brings a deleted prop back, whenever it was deleted.
- **Remove for good** (the bin) and **Remove all deleted props** free their space. They ask first and can't be undone.
- **Clear the export cache** removes the `export_cache/` folders. They are made again the next time you save; the files
  in `exports/` stay.

Nothing is removed by itself. While the project is being worked on, or while one of a prop's files is open in another
program, the removal is refused. Folders in `deleted/` that end in `-orphan` are leftovers, not whole props; **Remove
what is left** takes them.

### Back up or move a project

The project menu's **Back up as a zip…** packs the open project into one file in `exports/`, for example
`Tavern 2026-12-26.zip`. Copy it to another drive or another PC.

- **In it:** every prop with its pictures, prompts, 3D models, textures and results.
- **Left out:** deleted props, AI models, your settings, the game folder's path and saved exports. A Forge Neo
  checkpoint is only a name in the project, so the other PC needs that file too.
- Nothing in the project can change meanwhile. What you type, paint or sculpt in a second tab is saved once the backup
  is done, so leave that tab open.
- If you cancel, or something goes wrong, there is no zip: a backup is never half a project.
- It holds your pictures and prompts. Think of that before you share it.

**Open a backup…** asks for the zip and adds it as a project of its own. It never replaces one: if you already have a
*Tavern*, it becomes *Tavern (2)*. A project folder you zipped yourself opens too. Only open backups from people you
trust.

### Project names

A named project's folder name **is** its name, made safe for the file system. An untitled project lives in
`untitled-YYYYMMDD-HHMMSS/` and shows as *Untitled*, *Untitled 2*, … until you **Save as**. Renaming a project
renames its folder and its export folder. Everything you changed a moment ago is saved first; if that is not possible,
nothing is renamed.

### Inside a prop folder

| Path | What |
|---|---|
| `images/NNNN.png` | the prop's pictures, generated and imported, numbered in order |
| `images/.given/NNNN/` | what Qwen-Image was given for a picture and what it answered (Alt + click) |
| `reference/reference_NNN.<ext>` | example pictures, up to 10 |
| `viewport/viewport.png` | the picture with marks that *Re-Render Viewport* sends |
| `mesh/mesh.glb` | the 3D model |
| `mesh/mesh.detail.npz` | its full-detail surface, which 3D-Refine starts from and the bake reads the shape from |
| `mesh/refined-N.glb`, `mesh/unrefined.glb` | the other versions kept when a model is refined: the N-th refinement's and the one as made |
| `mesh/unsculpted.glb` | the shape as made, once you've used the Smooth or Sharpen brush |
| `mesh/import_NNN/`, `mesh/imported_NNN.glb` | your imported model's files, and the GLB converted from them |
| `omnitexture/ot_NNN/` | Omni-Texture results, each with its painted views, sheets and repaints; the two newest are kept |
| `omnitexture/given/` | the pictures you gave Omni-Texture to go by, one a side |
| `retopo/<size>k/` | one clean mesh per size, e.g. `retopo/2k/triflow.obj`, `retopo/0.25k/lato2.obj` |
| `projection/bake_NNN/` | bakes: GLB, FBX, OBJ, `maps/*.png`, `bake.json`; two are kept: the one the prop shows and [the bake before](Stage-5-Projection-and-Export#going-back-to-the-bake-before) |
| `projection/bake_NNN/maps/*.unpainted.png` | a map as it was baked, kept once you paint on it; the next bake needs it to keep your painting |
| `projection/painted_NNN/` | a painted bake whose model is gone, set aside for its maps; nothing removes it |
| `projection/lods/<size>k/bake_NNN/` | the bakes of its [LODs](Stage-5-Projection-and-Export#lods), at least those of the two bakes it keeps |
| `thumbs/<stage>.*` | small pictures for the props list and stage headings |
| `export_cache/<stage>/<format>/` | FBX/OBJ conversions kept so a re-save is instant |

## project.json

Besides its props, a project keeps the settings that hold for all of it: `geometry` (the *Shape* new props take),
`refine` (3D-Refine's refiner, way, unseen side and triangles), `steps` (the sampler steps of 3D and 3D-Refine),
`omnitexture` (the detail and its boldness), `export` (`{"engine": null | "unreal" | "unity" | "godot" | "blender", "collision": false | true, "high": true | false}`:
what its files are [made for](Stage-5-Projection-and-Export#made-for-your-game-engine), `null` for all formats, and
whether with [collision](Stage-5-Projection-and-Export#collision), which counts for Unreal, Unity and Godot) and `ui` (the stage you're on).
After [Stand all props on the floor](All-Pivots#every-prop-at-once) there is also `stood`: for each prop it moved, its
`placement` `before` the first press and `after` the newest one, for putting them back.

Every change is a **read-modify-write under one lock**, written atomically: a temporary file is written and flushed
to disk, then renamed over the old one.

Before each save, the previous version is kept as `project.json.bak`. If
`project.json` can't be read (a crash or power cut mid-save, a half-written edit), Spellcast3D loads the backup and keeps
the unreadable file as `project.json.broken`.

### A prop

Each entry in `props` has an `id`, `name`, `created`, `draft` flag, `thumbs`, and one block per editable stage. A prop
you moved or turned also has a `placement` (`{"move": [x, y, z], "turn": [x, y, z, w]}`). Only the saved files use it
(see [All Pivots](All-Pivots)). So it is with `height_m`, the real-world height in metres; missing or `null` means the
size as made. `looks_fine` holds the doubts ticked off with [Looks fine](Getting-Started#looks-fine):
`{"mesh" | "retopo" | "projection": {doubt: stamp of the result it was about}}`. A new result of a stage drops that
stage's entry; without the field nothing is ticked off.

Each block has `settings` (what you chose) and its results:

| Block | Settings (main ones) | Results |
|---|---|---|
| `images` | `prompt`, `width`, `height`, `resolution`, `seed`, `batch_count`, `transparent`, `tileable`, `qwen_model` (`turbo`/`full`/`flux3`), `qwen_steps`, `first_block_cache`; Forge Neo: `negative_prompt`, `checkpoint`, `sampler`, `scheduler`, `steps`, `cfg_scale`, `denoising_strength` | `candidates`, `chosen`, `references`, `views` |
| `mesh` | `seed`, `resolution` (1024/1536), `decimation_target`, `texture_size`, `geometry` (`pixal3d`/`hi3d`), `refine_chosen`, `refine_passes`, `refine_all_round` | `glb`, `source`, `imported`, `geometry`, `textured`, `stats`, `detail`, `sculpted`, `unsculpted`, `refined`, `unrefined` |
| `omnitexture` | `chosen`, `detail` (`original`/`upscaled`/`detailed`), `detail_boldness`, `examples` | `glb`, `source_mesh`, `views`, `sheets`, `steps`, `repaints`, `bases`, `stale`, `painted`, … |
| `retopo` | `method` (`triflow`/`lato2`/`imesh`), `sizes`, Instant Meshes' viewer settings, `lato2_seed`, `triflow_quad_ratio`, `triflow_seed`, `uv_leniency` | `obj`, `method`, `source`, `variants`, `accepted`, `stale` |
| `projection` | `texture_size`, `quality` (1–3), `ray_distance`, `ao`, `height`, `hard_edge_angle`, `tangent_basis`, `normal_y`, `repack_uvs`, `export_obj`, `export_fbx`, `lods`, `keep_painting` | `glb`, `fbx`, `obj`, `maps`, `source_mesh`, `source_detail`, `source_retopo`, `source_size`, `stale`, `lods`, `painted`, `painted_maps`, `unpainted`, `painting_shared`, `low_remade`, `baked_at`, `previous` |

`projection.lods` lists the baked LODs, largest first: `size` (thousands of vertices), `of` (the bake it was made
beside), `source_retopo`, `glb`, `fbx`, `obj`, `maps` and `stats`. A new bake starts it empty, and a LOD whose files
are gone is taken out when the project is opened.

A painted bake has `painted` (a stamp that changes with every save), `painted_maps` (which maps, and whether a copy of each
without the painting is `kept`) and `unpainted` (the checksums of those copies). `low_remade` names the bake whose clean
mesh was made again since. `baked_at` is when the bake was made, in milliseconds.

`projection.previous` is the other bake the prop keeps, for
[Go back to the bake before](Stage-5-Projection-and-Export#going-back-to-the-bake-before): the results listed above, and
`settings`, those it was made with (without `lods` and `keep_painting`, which stay the prop's). Swapping the two only
swaps these entries; no file moves. It is left out when the prop has one bake, and forgotten when its files are gone.
It also has `looks_fine`, what was ticked off of that bake's doubts, and `seen`, a checksum of the prop's bake and clean
meshes as they were saved: if it does not match, an older Spellcast3D changed the prop, and the other bake counts as out of
date.

`painting_shared` is `{"of", "painted"}`: when the bake's `painted` was that, everything painted on it was on the bake `of`
too. Beside another bake, or painted on since, a bake has painting of its own, and is deleted only after a yes.
`otherbake.py` has the rules.

### Freshness

Results record what they were made from, for example `mesh.source` (the picture or views) and
`projection.source_mesh` / `source_retopo`. When an input changes, the later results become **stale**, and the page
shows the amber dot. The page's `stages/rules.js` and the hub's `projects.py` apply the same rules, and tests keep the
two in step.

### The draft

A project has at most one **draft** prop: the Images workbench before it has a picture. It isn't shown in the props
list. It becomes a normal prop, at the end of the list, the moment it gets its first chosen picture.

### A new prop's settings

A new prop copies the settings of the last prop, except results and per-prop choices: the prompt, *Tileable*, the
3D-Refine ticks, `omnitexture.chosen` and its pictures, the clean-mesh sizes, `projection.lods`
and `projection.keep_painting`.
The retopology method comes from your last pick in any project. The 3D *Shape* comes from the project's last pick.
