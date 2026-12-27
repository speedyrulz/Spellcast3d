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
 .cpp in-process                    + Direct3D  bake, conversions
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

The page shows eight stages, in this order: Images, 3D, 3D-Refine, Omni-Texture, Retopo, Projection, All Pivots,
Export (`PAGE_STAGES` in `paths.py`, `STAGES` in `store.js`). Not all of them are stages of the hub:

- **3D-Refine** is a page of its own. Its jobs are `mesh` jobs with the parameter `refine` (Pixal3D's process runs
  Hi3D or Direct3D-V3).
- **All Pivots** and **Export** queue no job and run no tool. All Pivots sets each prop's `placement` and `height_m` (for all props
  at once in `floor.py`), and Export saves the props one after another.
- You can **skip** 3D-Refine, Omni-Texture, Retopo, Projection and All Pivots (the header's *Skip*, setting
  `skip_stages`). The buttons that lead from stage to stage pass over them.

`code/spellcast/paths.py` is the single source of truth for paths, tool ids and stages. The hub's stages:

| Stage | Tools (default first) |
|---|---|
| `images` | `qwen`, `forge` (the config file picks one) |
| `mesh` | `pixal3d` |
| `omnitexture` | `qwen` |
| `retopo` | `triflow`, `lato2`, `imesh` (each prop picks) |
| `projection` | `imesh` (the baker runs in Instant Meshes' environment) |
| `rig` | none (a placeholder for rigging, with no page) |

## The adapter contract

`adapters/base.py` defines `ToolAdapter`. One subclass per tool: `qwen.py`, `forge.py`, `pixal3d.py`, `imesh.py`,
`lato2.py`, `triflow.py`. The key members:

| Member | Purpose |
|---|---|
| `tool_id`, `display_name`, `stage`, `extra_stages` | identity and the stages it runs |
| `uses_gpu`, `gpu_at_start` | GPU exclusivity: does it hold the card from its start, or only once a job begins (Pixal3D)? |
| `aim(wish)`, `serves(wish, settings)` | for an early start: load the model the page asks for, and say whether a running process already fits |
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
  (cut-out → coarse shape → detail → texture → mesh), so each model is read from disk once per job. A 3D-Refine job
  is a batch too.
- Each job reports **per-prop state**: waiting, working, resting (between two batch steps), done, failed or
  cancelled, with a fraction and a message. The page reads only that.
- A job whose tool is **still installing** waits. Later jobs for other tools run meanwhile, unless they share a prop
  (a prop's jobs always run in order: its retopo needs its mesh first). LATO.2 and TriFlow jobs also wait for
  Instant Meshes, which unwraps their UVs.
- **Jobs that build on each other** (`chain.py`): a job can name jobs before it (`after`), as **Night run** does
  (`js/stages/onego.js`). When its turn comes, it leaves out the props those did not finish, so nothing is made from an
  older 3D model. A bake can also bring along the size to pick for props with several (`pick`).
  `js/chain.js` asks whether to stop one such job or all of them.
- **Crash recovery:** if a tool stops mid-job, it's restarted and the job goes on.

  <details><summary>What happens after a fault</summary>

  - After a fault (it crashed, stopped answering, or its GPU context broke), the prop it was working on is tried once
    more. A prop that faults the tool twice fails.
  - After anything else, such as a timeout, that prop fails and the job goes on.
  - A tool that stopped three times without making anything in between isn't started again in that job.
  - A batch sends the remaining props again, into the same scratch folder.

  </details>

- **Deleted props** end *cancelled*, and what the tool still wrote is set aside so Ctrl+Z can restore the prop.
- **Early start:** a job that ends starts and stops no other tool. When you arrive at a stage, the page asks the hub
  to start that stage's tool (`POST /api/tools/{tool}/warm`), so it's loaded by the time you need it.

## Processes and the graphics card (`procman.py`)

- **GPU exclusivity** (on by default, *Share the GPU* in Settings): a tool that loads models onto the card at start
  (Qwen-Image, Forge, LATO.2, TriFlow) stops every other tool holding the card.
  - Pixal3D only imports at start, so it can start early beside another tool and takes the card (`claim_gpu`) just
    before its job runs.
- Instant Meshes is CPU-only and runs beside any of them.
- **A watch on the tools** (`toolwatch.py`): a tool whose Python process is dying, or (on Windows only) that shows no
  sign of life for 90 s while it owes the hub an answer, counts as faulted, and its processes are killed.
  - For Forge, LATO.2 and TriFlow a silence is only noted in the log.
  - On Linux there's no silence watch: the tools' own timeouts apply.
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
- Each environment has a **package lock** (`install/constraints-<venv>.txt`) that names the exact version of every
  package. The installer checks the environment against it after installing.
- A tool's submodule that isn't cloned yet is cloned from its pinned line only, not from its repository's default
  branch (`install/submodules.py`). Pixal3D's install also checks out `code/hi3d` and `code/direct3d`.
- Each component has a **fingerprint**: a SHA-256 over its requirement files, package lock, wheel bytes, submodule
  commit, pins and installer recipe. It's stored in `code/venvs/install-state.json`, and a component is reinstalled only
  when it changes.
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
`launchers/qwen_server.py`.

<details><summary>What the fork changes, and what else the launcher serves</summary>

- The fork fuses kernels in Qwen-Image's graph, adds an asynchronous int8 matmul on sm_80+,
  SageAttention tuned for Qwen-Image, and a faster VAE decode.
- On an RTX 3060, a 1024² step went from about 2.9 s (official build) to about 1.46 s.
- The same launcher also serves FLUX.3 Klein and the albedo endpoint used by
  Omni-Texture.

</details>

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
- Outside its own folders the hub writes into one place only: a project's game folder, which can only be picked in the
  folder window of this PC. No request can name it, and requests from other computers write nothing there.

## The page

| Module | Role |
|---|---|
| `static/app.js`, `index.html` | entry point |
| `js/store.js` | shared state and a tiny event bus (`status`, `projects`, `project`, `prop`, `jobs`, `models`) |
| `js/api.js` | the hub API; every error becomes an `ApiError` carrying the hub's user-facing `detail` |
| `js/actions.js` | everything that talks to the hub: projects, props, autosave, jobs and polling, status poll |
| `js/shell/` | the shell: header, props column, workbench, stage transitions, settings, install card, status line, queue alerts |
| `js/stages/` | one view per stage (`images.js`, `mesh.js`, `refine.js`, `omnitexture.js`, `retopo.js`, `projection.js`, `pivots.js`, `export.js`) and their tools (slicer, marks, masks, paint bars, the Move / Rotate bar…) |
| `js/stages/rules.js` | the stage rules as **pure functions** (freshness, what a button queues, names), tested in Node |
| `js/viewer3d.js`, `js/paint3d.js` | the shared three.js viewer and GPU texture painting |
| `js/pngread.js` | reads a PNG to its exact bytes (no colour profile), for maps that go back onto a model |

The page polls `/api/status` every couple of seconds for tools, GPU and install state, and polls a job while it runs.
