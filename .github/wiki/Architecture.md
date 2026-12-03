# Architecture

How Spellcast3D fits together, for contributors. For setup and build commands, see the
[Developer Guide](Developer-Guide).

## The big picture

```
 Browser (the page: plain ES modules, three.js)
        │  HTTP, 127.0.0.1:7770
        ▼
 ┌───────────────────────── hub (code/venvs/hub) ─────────────────────────┐
 │  FastAPI + uvicorn                                                     │
 │  server.py ── jobs.py (one FIFO queue) ── adapters/<tool>.py           │
 │      │             │                            │                      │
 │  projects.py   procman.py (start/stop/health, GPU exclusivity)         │
 │  (project.json)    │                                                   │
 │                installer_bg.py (install.py in the background)          │
 └────────────────────┼───────────────────────────────────────────────────┘
                      │ HTTP on 127.0.0.1, file paths only (no meshes over HTTP)
     ┌────────────────┼────────────────┬──────────────┬──────────────┬──────────────┐
     ▼                ▼                ▼              ▼              ▼              ▼
 Qwen-Image 2.1   Forge Neo        Pixal3D     Instant Meshes     LATO.2         TriFlow
 :7776 (qwen)     :7771 (forge)    :7772       :7773 (imesh)      :7774          :7775
 stable-diffusion  A1111 API        + Hi3D      retopo, UV unwrap,  GPU retopo     GPU retopo
 .cpp in-process                                bake, conversions
```

- **The hub** is a small FastAPI app in its own Python environment. It serves the page, holds the project store
  and the job queue, and starts, stops and drives the tools. It knows nothing tool-specific: everything about a tool
  lives in its **adapter**.
- **Each tool** runs as a separate process in **its own virtual environment** (`code/venvs/<tool>`), started from a
  launcher script in `code/spellcast/launchers/`, and serves a few `/spellcast/*` HTTP routes on its own port on
  127.0.0.1. Tools read the prop's files and write their results themselves: only file paths travel over HTTP.
- **The page** is plain JavaScript modules served from `code/spellcast/static/`. There's no build step. three.js is
  vendored under `static/vendor/three`.

## Stages and tools

`code/spellcast/paths.py` is the single source of truth for paths, tool ids and stages:

| Stage | Tools (default first) |
|---|---|
| `images` | `qwen`, `forge` (the config file picks one) |
| `mesh` | `pixal3d` |
| `omnitexture` | `qwen` |
| `retopo` | `triflow`, `lato2`, `imesh` (each prop picks) |
| `projection` | `imesh` (the baker runs in Instant Meshes' environment) |
| `rig` | none yet; shown as "Export All" |

## The adapter contract

`adapters/base.py` defines `ToolAdapter`. One subclass per tool: `qwen.py`, `forge.py`, `pixal3d.py`, `imesh.py`,
`lato2.py`, `triflow.py`. The key members:

| Member | Purpose |
|---|---|
| `tool_id`, `display_name`, `stage`, `extra_stages` | identity and the stages it runs |
| `uses_gpu`, `gpu_at_start` | GPU exclusivity: does it hold the card from its start, or only once a job begins (Pixal3D)? |
| `launch_spec(port, settings)` | the command line, environment and working folder of the tool's process |
| `install_status()`, `supported()` | is it installed, and can it run on this PC? |
| `check_settings(stage, settings)` | validate a prop's settings before a job |
| `run_stage(ctx, prop, params)` | make one prop; returns a patch merged into `prop[stage]` |
| `batch_stages`, `run_batch(ctx, items)` | make all of a job's props together (Pixal3D's mesh) |
| `afterwards()`, `run_after(ctx, items)` | one more pass over the job's props once all are made (Omni-Texture's detail pass) |
| `license` | licence info the page shows (TriFlow's *Non-commercial* chip) |

`StageContext` gives an adapter the project, the prop's folder, progress reporting, cancellation, a scratch folder,
and helpers such as `unwrap` (Instant Meshes unwraps LATO.2's and TriFlow's meshes).

## The job queue (`jobs.py`)

- **One worker, first in first out.** A job is *one stage, a list of props, one tool*.
- Most tools make the props one after another. Per prop, the worker builds a `StageContext`, calls
  `adapter.run_stage`, and merges the returned patch into the project through the `ProjectStore`.
- A **batch stage** (Pixal3D) gets all the props at once. The tool takes them step by step through its models
  (cut-out → coarse shape → detail → texture → mesh), so each model is read from disk once per job.
- Each job reports **per-prop state**: waiting, working, resting (between two batch steps), done, failed or
  cancelled, with a fraction and a message. The page reads only that.
- A job whose tool is **still installing** waits. Later jobs for other tools run meanwhile, unless they share a prop
  (a prop's jobs always run in order: its retopo needs its mesh first). LATO.2 and TriFlow jobs also wait for
  Instant Meshes, which unwraps their UVs.
- **Crash recovery:** if a tool dies mid-job (or raises `ToolNeedsRestart` after a broken GPU context), it's restarted
  once per job and the job goes on with the next prop. In a batch, the prop that was on the card fails, and the others
  are sent again into the same scratch folder.
- **Deleted props** end *cancelled*, and what the tool still wrote is set aside so Ctrl+Z can restore the prop.
- **Early start:** 20 s after a stage's job ends, with nothing queued, the next stage's tool starts so it's loaded by
  the time you arrive (images → Pixal3D, mesh → Qwen-Image for Omni-Texture, retopo → Instant Meshes).

## Processes and the graphics card (`procman.py`)

- **GPU exclusivity** (on by default, *Share the GPU* in Settings): a tool that loads models onto the card at start
  (Qwen-Image, Forge, LATO.2, TriFlow) stops every other tool holding the card. Pixal3D only imports at start, so it
  can start early beside another tool and takes the card (`claim_gpu`) just before its job runs.
- Instant Meshes is CPU-only and runs beside any of them.
- A job can **lend the card** to a program that isn't a tool, such as Omni-Texture's detail pass. Every GPU tool is
  stopped for it.
- **No orphans.** On Windows, every tool is put in one Job Object with `KILL_ON_JOB_CLOSE`, so killing the hub (even
  from Task Manager) kills every tool. On Linux, each tool leads its own session and gets `PR_SET_PDEATHSIG`.
  Graceful stops use `CTRL_BREAK_EVENT` on Windows and `SIGTERM` on Linux.
- A lock file, `code/venvs/.hub.lock`, is held while the hub runs. The updater and installer check it.

## Startup and install chain

```
run-browser/run-spellcast3d.bat
  └─ tools/spellcast-internal.bat
       ├─ tools/environment.bat                 sets ROOT, PY (portable Python), a clean environment
       ├─ code/install.py --only hub --if-needed    seconds when unchanged; makes spellcast3d-config.ini if missing
       └─ code/venvs/hub/python -m spellcast --open-browser
            └─ background: install.py --if-needed --skip hub --progress-file code/venvs/install-progress.json
```

- The installer (`code/spellcast/install/`) is **standard-library only**, because it runs on the bare portable
  Python before any environment exists.
- Components install in order `hub, imesh, qwen, forge, pixal3d, lato2, triflow`, each into `code/venvs/<id>`. A
  failing component doesn't stop the others.
- Each component has a **fingerprint**: a SHA-256 over its requirement files, wheel bytes, submodule commit, pins and
  installer recipe. It's stored in `code/venvs/install-state.json`, and a component is reinstalled only when it
  changes.
- **Preflight** checks Python, GPU and driver, disk space, the install path, system runtime libraries and internet.
  A problem either stops everything or blocks only the components it concerns.
- Identical files between environments are shared (hard links), for example NVIDIA's CUDA DLLs between PyTorch
  and stable-diffusion.cpp.
- The background installer's progress is a JSON file the hub reads for `/api/status`, which drives the header's
  install pill.

## Qwen-Image 2.1

Qwen-Image isn't a git submodule. It runs on Spellcast3D's own CUDA 12.8 build of
[stable-diffusion.cpp](https://github.com/IgorAherne/stable-diffusion.cpp/tree/spellcast-perf), downloaded as a pinned
zip (`install/sdcpp.py`), unpacked into `code/venvs/qwen/sdcpp`, and called **in-process** through ctypes by
`launchers/qwen_server.py`. The fork fuses kernels in Qwen-Image's graph, adds an asynchronous int8 matmul on sm_80+,
SageAttention tuned for Qwen-Image, and a faster VAE decode. On an RTX 3060, a 1024² step went from about 2.9 s
(official build) to about 1.46 s. The same launcher also serves FLUX.3 Klein and the albedo endpoint used by
Omni-Texture.

## Projects on disk

See [Project Files](Project-Files). In short: `projects/<project>/project.json` plus `props/<prop_id>/` per prop.
Every change is a read-modify-write of `project.json` under one lock, written atomically and durably, with
`project.json.bak` kept.

## Security model

- The hub listens on **127.0.0.1** by default.
- A middleware refuses requests addressed to another host name (DNS rebinding), requests whose `Origin` isn't local,
  and, through `Sec-Fetch-Site`, requests sent by other websites. Opening the hub from a link is still allowed.
- `--host` with another address turns these checks off and warns in the console. There's no password.
- Native dialogs (the folder picker) open only for requests from this PC.

## The page

| Module | Role |
|---|---|
| `static/app.js`, `index.html` | entry point |
| `js/store.js` | shared state and a tiny event bus (`status`, `projects`, `project`, `prop`, `jobs`, `models`) |
| `js/api.js` | the hub API; every error becomes an `ApiError` carrying the hub's user-facing `detail` |
| `js/actions.js` | everything that talks to the hub: projects, props, autosave, jobs and polling, status poll |
| `js/shell/` | the shell: header, props column, workbench, stage transitions, settings, install card, status line |
| `js/stages/` | one view per stage (`images.js`, `mesh.js`, `omnitexture.js`, `retopo.js`, `projection.js`, `rig.js`) and their tools (slicer, marks, masks, paint bars…) |
| `js/stages/rules.js` | the stage rules as **pure functions** (freshness, what a button queues, names), tested in Node |
| `js/viewer3d.js`, `js/paint3d.js` | the shared three.js viewer and GPU texture painting |

The page polls `/api/status` every couple of seconds for tools, GPU and install state, and polls a job while it runs.
