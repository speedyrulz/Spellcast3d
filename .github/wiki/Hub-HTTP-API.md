# Hub HTTP API

The page talks to the hub through a JSON API on `http://127.0.0.1:7770/api/…`. It's an internal API: it changes with
the page, so don't build on it without pinning a version. It's listed here for contributors and for scripting
your own installation.

Errors come back as `{"detail": "<a message meant for the artist>"}` with a 4xx/5xx status. Requests from other
hosts or other websites are refused with 403 (see [Architecture → Security model](Architecture#security-model)).

The hub turns off FastAPI's generated `/docs` pages. The source of truth is `code/spellcast/server.py`, where each
route's docstring describes its body and answer.

Project ids are folder names (e.g. `dungeon-props`, `untitled-20261203-101500`). Prop ids look like `p_1a2b3c`.

## Status and tools

| Method | Path | What |
|---|---|---|
| GET | `/api/status` | version, GPU, tools' states, which tools run each stage, config problems, install progress, optional model downloads (`multiview`, `qwen_full`, `flux3`, `hi3d`, `direct3d`, `direct3d_bold`), Omni-Texture detail networks |
| POST | `/api/tools/{tool}/start` | start a tool |
| POST | `/api/tools/{tool}/warm` | start a tool early, for the stage the artist is arriving at |
| POST | `/api/tools/{tool}/stop` | stop a tool |
| GET | `/api/tools/{tool}/log` | the tail of `code/logs/<tool>.log` |
| POST | `/api/install/start` | start the background installer |
| POST | `/api/install/calibrate` | measure the graphics card for Pixal3D again |
| GET | `/api/install/log` | the tail of `install.log` |
| GET / PATCH | `/api/settings` | read / deep-merge `code/settings.json` (`null` removes an override) |

Tool ids: `qwen`, `forge`, `pixal3d`, `imesh`, `lato2`, `triflow`.

## Optional model downloads

| Method | Path |
|---|---|
| POST | `/api/qwen/full/download` |
| POST | `/api/flux3/download` |
| POST | `/api/hi3d/download` |
| POST | `/api/direct3d/download` |
| POST | `/api/direct3d/bold/download` |
| POST | `/api/pixal3d/multiview/download` |

Progress is reported in `/api/status` as `{"available", "downloading", "waiting", "done_bytes", "total_bytes", "error"}`.
Some add keys of their own: `code` (Hi3D, Direct3D-V3), `engine` (FLUX.3), `finishing` (Hi3D).

## Projects

| Method | Path | What |
|---|---|---|
| GET | `/api/projects` | list projects |
| POST | `/api/projects` | create one |
| POST | `/api/projects/open-last` | open the project used last (or a fresh untitled one) |
| GET / PATCH | `/api/projects/{project}` | read / change a project (`ui`, 3D-Refine's settings `refine`, sampler `steps`, `export`: `{"engine": null \| "unreal" \| "unity" \| "godot" \| "blender", "collision": true \| false, "high": true \| false}`, each key given replaces the project's). A PATCH with nothing in it only reads |
| POST | `/api/projects/{project}/rename` | rename (also renames its export folder; `exports_followed` in the answer is `false` when that folder had to stay where it was) |
| POST | `/api/projects/{project}/export-all` | save each prop's low poly and high poly into `exports/` (`{"props": [ids]}` for those alone; `{"export": {"engine": …, "collision": …, "high": …}}` saves for that instead of the project's own choice). With a game folder the answer has `game`: `folder`, `pick`, `copied`, `same`, `kept`, `problems`; `{"replace": {"pick": …, "files": [names from kept]}}` then replaces those files there |
| GET | `/api/projects/{project}/floor` | what standing every prop on the floor would do: `moves` (prop ids), `own` (those of them moved before, other than by such a call), `standing` (how many stand there already), `problems` (`[{"id", "why"}]`). Changes nothing |
| GET | `/api/projects/{project}/floor/off` | `props`: the ids of those that still stand where such a call put them, but whose model has changed since, so that the floor is now more than 1 % of its size away. Changes nothing |
| POST | `/api/projects/{project}/floor` | `{"props": [ids]}`: stand those on the floor, in one write; answers with `moved` and `problems` |
| POST | `/api/projects/{project}/floor/undo` | put the props such calls moved back where they stood before the first of them; answers with `moved` and `left` (how many were placed again since). 409 when there is none |
| GET / POST / DELETE | `/api/projects/{project}/game-folder` | the project's game folder: read it / ask for it in the folder window of this computer / forget it. No request can name a path; POST and DELETE are for local requests only |
| POST | `/api/projects/{project}/import-folder` | make props from a folder of pictures |
| POST | `/api/projects/{project}/draft` | the draft prop |
| POST | `/api/pick-folder` | open the native folder picker (local requests only) |
| POST | `/api/projects/{project}/backup` | pack the project into a zip in `exports/`; answers at once with the transfer (below). 409 while the project is being worked on or another transfer runs; 507 when the disk is full |
| POST | `/api/open-backup` | ask for a zip in a file window on this computer and add its project; answers with the transfer, or `{"cancelled": true}` (local requests only) |
| GET | `/api/transfer` | the backup being made or opened, or the last one: `kind`, `state` (`running`, `done`, `failed`, `cancelled`), `phase`, `done` and `total` in bytes, `error`, `result` |
| POST | `/api/transfer/cancel` | stop it |
| POST | `/api/transfer/show` | show the finished zip in the file manager |
| POST | `/api/open-folder` | open a folder in the file manager: `{"which": "project" \| "exports" \| "models" \| "forge_models" \| "logs" \| "config"}` (local requests only) |
| GET / PUT | `/api/prompt-library` | read / replace the prompt library |

## Props

All under `/api/projects/{project}/props/{prop_id}`:

| Method | Path | What |
|---|---|---|
| POST | `/api/projects/{project}/props` | add a prop. Here, in a rename and in a restore, a name whose export folder another prop has gets the next free number: read `name` in the answer |
| PATCH / DELETE | `…/{prop_id}` | change name, stage settings, `placement`, `height_m` (metres, 0.001 to 1000, or `null`) or `looks_fine` (`{stage: {doubt: stamp} or null}` for `mesh`, `retopo`, `projection`) / delete (moved to `deleted/`) |
| POST | `/api/projects/{project}/deleted/{name}/restore` | undo a delete |
| DELETE | `/api/projects/{project}/deleted/{name}` | remove a deleted prop for good (409 while the project is busy or a file is open) |
| GET | `/api/projects/{project}/space` | what the project uses on the disk, and its deleted props |
| POST | `/api/projects/{project}/space/clear` | `{"deleted": true \| [names], "export_cache": true}`: remove deleted props for good, clear the export cache |
| POST | `…/duplicate` | copy the prop, with its files, right after it; answers with the new prop. 409 while a job of it waits or runs, or when it changed meanwhile; 507 when the disk is full |
| POST | `…/discard` | `{"made": the prop as the POST that added it answered}`: take back a prop whose pictures were refused, for good and not into `deleted/`. Answers with `removed` and `prop`: a prop that was changed since, or has a file, stays (`removed` false, `prop` as it is). 409 while a job of it waits or runs, or while it is being copied |
| POST | `…/pack` | turn the draft into a prop |
| PUT | `…/thumbs/{stage}` | store a thumbnail drawn by the page. `of` says what it shows (for `projection` the bake's GLB): one of something the prop no longer shows is not stored |
| POST | `…/export` | save one prop's 3D model, high poly or bake (`stage`: `mesh`, `high`, `projection`) as `.glb`, `.fbx` or `.obj`; a bake with its LODs. `warnings` names each one that is missing, and says when a model is too flat for collision. With an engine picked (`export`), an FBX comes with its loose maps, and with `collision` on, the engine's format comes with its collision |
| POST | `…/images/upload`, `…/images/select`, `…/images/remove`, `…/images/restore`, `…/images/save` | pictures |
| PUT | `…/images/views` | the slices (front / back / left / right) |
| POST / DELETE | `…/images/references` | example pictures |
| POST | `…/images/viewport` | the picture with marks for *Re-Render Viewport* |
| POST | `…/mesh/import`, `/api/projects/{project}/props/import-model`, `…/mesh/reimport` | your own 3D model |
| PUT / DELETE | `…/mesh/shape` | save the shape the Smooth and Sharpen brushes gave the model / get the shape as made back |
| POST | `…/mesh/refinement?glb=…&use=N` | make a kept version the prop's model (`0` the one as made, `N` the N-th refinement) |
| POST | `…/retopo/pick` | pick a clean mesh variant |
| GET | `…/projection/paint?glb=…&map=…` | a bake's map as it is painted now (PNG), with its version in the header `X-Map-Version` |
| PUT | `…/projection/paint` | save painting on a bake: the whole map, with `version`, the one it was painted on (see below); 409 while a job may still replace the bake, or once another bake replaced it |
| POST | `…/projection/other-bake` | `{"leave": the GLB of the bake shown, "want": that of projection.previous}`: swap the prop's [two bakes](Stage-5-Projection-and-Export#going-back-to-the-bake-before). Answers with the prop. 409, and nothing changed, while a bake of it waits or runs, when it has no other bake, or when its bakes are not these two any more |
| PUT | `…/omnitexture/mask`, `…/omnitexture/paint` | Omni-Texture mask and hand paint: only the painted texels (alpha 255). For another map than the base colour, `patch=1` says so; without it, a 409 |
| POST | `…/omnitexture/step`, `…/fade`, `…/hide`, `…/own`, `…/remove` | Omni-Texture steps, edge fade, hide / take off views |
| GET | `…/omnitexture/examples` | the pictures Omni-Texture goes by, one a side |
| PUT / DELETE | `…/omnitexture/examples/{side}` | give / take back your own picture of `front`, `back`, `left` or `right` |

A painting saved with a `version` that is no longer the map's gets a 409 with `"code": "painted_elsewhere"`: another
window painted on that map meanwhile, and nothing was saved. Read the map again, put your changes over it and save with the
new version; a save's answer has the next one in `X-Map-Version`. Each map has its own version. Without `version`, a save is
taken only for a map nobody has painted yet.

Files are served from `GET /files/{project}/{file_path}`. Nothing in a project's `temp/` is ever served.

## Jobs

| Method | Path | What |
|---|---|---|
| POST | `/api/jobs` | queue a job: `{"stage", "project", "prop_ids", "params"?, "tool"?, "after"?}` |
| GET | `/api/jobs?project=…` | recent jobs (up to 50). With `&outdated=1`, each ended job with errors also has `outdated`: the ids of its props whose error a newer result made untrue |
| GET | `/api/jobs/{job_id}` | one job, with per-prop states |
| GET | `/api/jobs/{job_id}/preview` | the picture being drawn so far (Qwen-Image only; 404 otherwise) |
| POST | `/api/jobs/{job_id}/cancel` | cancel |

A job's state is one of `queued`, `starting_tool`, `running`, `done`, `error` or `cancelled`. Each prop in a job has
`{"state", "fraction", "message"}`, with state `waiting`, `working`, `resting`, `done`, `failed` or `cancelled`.

`"after": [job ids]` names earlier jobs of the same project that this one builds on. When its turn comes, it leaves out
the props that one of them had but did not finish; a `projection` job also leaves out props with no picked clean mesh.
They move from the job's `prop_ids` to its `skipped`. If none is left, the job ends as `cancelled` without starting its
tool. An id the hub no longer knows is a 400. Without `after`, nothing is left out (but see `pick` below).

3D-Refine has no stage id of its own: it queues `mesh` jobs with `"refine": true` in `params`. They may add `refiner`
(`direct3d`, the default, or `hi3d`), `refine_way` (`faithful` / `bold`), `refine_unseen` (`keep` / `redraw`) and
`refine_faces`.

A `mesh` job, making or refining, also takes `"textured": false` in `params`: the shape alone, with no texture made on it.

A `projection` job takes five optional `params`. `"again": true` bakes the prop itself again, then its LODs; without it, a
prop with LODs on and an up-to-date bake gets only the LODs it lacks. `"only_lods": [prop ids]` lists props whose own
bake is never replaced: only their missing LODs are baked. `"pick": {prop id: size}` names the clean mesh to bake props with
several sizes in. When the job's turn comes, the hub picks it for each of these props that has no picked, up-to-date clean
mesh by then. A prop that has none of that size, or no longer asks for it, moves to `skipped`, with the reason in `errors`
(the job then ends as `error`), unless a job in `after` did not make it. A prop that is not in the
job, or a size out of range, is a 400.

`"replace_painting": {prop id: stamp}` allows a `projection` job to lose what was painted on the bake of these props. The
stamp is the prop's `projection.painted` as you last read it: a painting saved after that is not covered. Without it, a
painted prop is baked only if its painting [can be kept](Stage-5-Projection-and-Export#baking-a-painted-prop-again).
Otherwise the prop fails and keeps the bake it has. The job's `painting_kept`, there once a painting was kept,
lists the props whose new bake has it.

`"replace_other": {prop id: stamp}` does the same for the other bake of these props (`projection.previous`), which a new
bake deletes: the stamp is its `painted`. Without it, a prop whose other bake has painting of its own fails and keeps
both. A yes for one bake never counts for the other.

In Retopo each prop picks its own method, so the page sends one job per method with its `tool`. Images jobs fail with
409 while a mistake in `spellcast3d-config.ini` leaves no image generator. Omni-Texture jobs fail with 409 unless the image generator is
Qwen-Image 2.1.

### Example

```bash
curl -s http://127.0.0.1:7770/api/jobs -H 'Content-Type: application/json' \
  -d '{"stage": "mesh", "project": "dungeon-props", "prop_ids": ["p_1a2b3c", "p_4d5e6f"]}'
```

## Tool-specific

| Method | Path | What |
|---|---|---|
| GET | `/api/forge/models` | Forge Neo's checkpoints, samplers, … |
| POST | `/api/forge/refresh` | rescan Forge Neo's model folders |
| POST | `/api/imesh/session` | open Instant Meshes' interactive viewer for a prop |
| POST | `/api/imesh/session/{session_id}/save` | keep the mesh shaped in the viewer (*Accept*) |
