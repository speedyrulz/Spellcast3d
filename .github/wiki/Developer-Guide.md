# Developer Guide

For working on Spellcast3D's code. Artists install the release zip instead (see [Installation](Installation)). The
canonical, always-current version of these steps is
[`DEVELOPERS.md`](https://github.com/speedyrulz/Spellcast3d/blob/main/DEVELOPERS.md) in the repository. This page
summarises it and adds context. Read [Architecture](Architecture) for how the pieces fit.

## Setup (Windows)

You need git and any Python 3.11+. `prepare_release.py` uses only the standard library.

```bat
git clone https://github.com/speedyrulz/Spellcast3d.git spellcast3d
cd spellcast3d
git -c core.autocrlf=false submodule update --init --depth 1 -- code/triflow
git -C code/triflow config core.autocrlf false
git -c core.autocrlf=false -C code/triflow submodule update --init --depth 1 -- third_party/TRELLIS third_party/Direct3D-S2 third_party/pyfqmr-triflow
git -c core.autocrlf=false -C code/triflow/third_party/TRELLIS submodule update --init --depth 1 -- trellis/representations/mesh/flexicubes
git -c submodule.triflow.update=none submodule update --init --depth 1
python prepare_release.py fetch-tools
run-browser\run-spellcast3d.bat
```

- **Never clone with `--recursive`.** instant-meshes has a nested `ext/nanogui` submodule whose bundled Eigen breaks
  the MSVC build, and nothing needs it.
- `fetch-tools` puts the portable Python 3.11.9 and MinGit into `tools/`, SHA-256-verified against
  `code/release/manifest.json`. Both are git-ignored.
- The launcher installs the hub's environment and starts the hub, which installs the tools in the background.
- Submodules are shallow. To work on a tool's history: `git -C code/<tool> fetch --unshallow`.
- `git submodule update` alone first clones each fork's default branch, which can hold much the app never reads
  (Direct3D-V3's: ~500 MB of demo files). Run `python code\install.py --clone-new-submodules` (Python 3.11) before
  it, as `tools\update.bat`, the installer and `prepare_release.py build` do.

## Setup (Linux)

A plain clone runs the same way as the Linux release:

- Start with `./run-browser/run-spellcast3d.sh`. There's no `fetch-tools` step: `tools/environment.sh` downloads a
  pinned standalone Python 3.11 into `tools/python`, and git is the system's. The installer checks each tool's
  submodule out when it installs the tool.
- **PyTorch by card:** `+cu128` as on Windows, and `+cu126` for GTX 10xx cards (with CUDA 12.8's runtime installed
  over it), because the Linux `+cu128` build lacks their kernels.
- **Prebuilt wheels are not in git** on Linux. They're assets of the `wheels` release of the
  [Pixal3D fork](https://github.com/IgorAherne/Pixal3D/releases/tag/wheels), pinned by size and SHA-256 in
  `code/spellcast/install/linux-wheels.json`, each built by `code/release/wheels/<name>/build_<name>_linux.sh` on
  Ubuntu 22.04 with CUDA 12.8. **Never replace or delete a published wheel asset**: give a rebuild a new file name.
- Windows-only requirements and Linux-specific pins are named once in `components.py` (`WINDOWS_ONLY`,
  `ELSEWHERE_ALSO`, `ELSEWHERE_PINS`).

## Where things are

| Path | What |
|---|---|
| `code/spellcast/` | the hub: `server.py`, `jobs.py`, `procman.py`, `toolwatch.py`, `projects.py`, `settings.py`, `config.py`, `exports.py`, `gamefolder.py` (the game folder), `engines.py`, `lods.py`, `otherbake.py` (the two bakes a prop keeps: name a new key of a bake there), `projectzip.py` (backups), `projectpaths.py` (which values of a project are paths: add a new one there), `model_downloads.py`, `paths.py` |
| `code/spellcast/adapters/` | one adapter per tool (see [Architecture → The adapter contract](Architecture#the-adapter-contract)) |
| `code/spellcast/launchers/` | the processes the hub starts: image server, Pixal3D server, retopology servers, bake / export / Omni-Texture workers |
| `code/spellcast/launchers/spellbake/` | the CPU baker, the file writers, and `collision.py` (convex collision parts) |
| `code/spellcast/install/` | the installer: environments, pinned requirements, model downloads, preflight (stdlib only) |
| `code/spellcast/static/` | the page (plain ES modules, no build step) |
| `code/spellcast/profiling/` | developers' profilers (see [Configuration → Profiling](Configuration#profiling-developers)) |
| `code/forge`, `pixal3d`, `hi3d`, `direct3d`, `instant-meshes`, `lato2`, `triflow` | the tools, as git submodules on each fork's `spellcast3d` branch |
| `code/whl/` | Windows wheels built for this project, each with a `.json` describing its build |
| `code/release/` | pins of the portable tools; wheel and engine build scripts |
| `code/tests/` | tests of the hub (`test_*.py`), the baker (`bake/`) and the page (`web/*.test.mjs`) |
| `prepare_release.py` | release tooling (below) |

`code/ARCHITECTURE.md`, `SUMMARIES.md` and `code/devtools/` are developers' private notes. They're git-ignored, so
references to `ARCHITECTURE.md` in code comments point to a file that isn't in the repository. The
[Architecture](Architecture) page covers the same ground.

## Conventions

- **`paths.py` is the single source of truth** for every path, port and tool id. Ports live only in
  `defaults.json`.
- **The installer and anything it imports are standard-library only.** It runs on the bare portable Python before any
  environment exists. Such modules say `STDLIB ONLY` in their docstring.
- **The hub never imports a tool's code.** Tools run in their own environments and processes, and only file paths
  cross HTTP.
- **Rules the page and the hub share** (freshness, retopo sizes, file-name parsing) are kept in step by tests
  (`test_web.py` compares them).
- **User-facing messages are plain words for an artist.** Errors raised to the page carry a `detail` the page shows
  as is.
- **Whatever git tracks ships in every release** (releases are git clones). Keep private notes and one-off tools in
  git-ignored files. A new file in the repository root must be added to `SHOWN` or `LEAVES_OUT` in
  `code/spellcast/install/layout.py`, and `prepare_release.py check` enforces it.

### TriFlow must stay byte-identical

TriFlow's licence (ADPNCL 1.0, §3.4) asks that every change be documented and sent to the contributor. So:

- it's checked out with `core.autocrlf=false`, one submodule level at a time, as in the setup above
- change it **only in its own repository**, in a commit, with a dated entry in its `CHANGES.md`
- `prepare_release.py check` verifies every tracked file hashes to its blob

## Tests

You need Node 22 for the page's tests, and pytest in the hub's environment (CI installs `pytest==9.2.0`):

```bat
code\venvs\hub\Scripts\python.exe -m pip install pytest==9.2.0
node --test code/tests/web/*.test.mjs
code\venvs\hub\Scripts\python.exe -m pytest -q -p no:cacheprovider code/tests/test_core.py code/tests/test_web.py
```

On Linux, with pytest in the hub's environment:

```bash
code/venvs/hub/bin/python -m pytest -q -p no:cacheprovider code/tests
```

- The image server's tests run with its own environment (`code/venvs/qwen`), and the baker's with Instant Meshes'.
- Tests of the 3D generator's launcher that need its packages (numpy, torch, trimesh) skip in the hub's environment.
  `code/tests/in_tool_venv.py` runs pytest with a tool's interpreter:

  ```bat
  code\venvs\pixal3d\Scripts\python.exe code/tests/in_tool_venv.py -q code/tests/test_refine_hub.py code/tests/test_pixal3d_launcher.py
  ```

- Tests that need a graphics card or another tool's submodule **skip themselves** when it's missing.
- `code/tests/fake_tool.py` stands in for a tool process in hub tests.

### CI

`.github/workflows/tests.yml` runs on every pull request and every push to `main`:

- **Tests** on `windows-latest` and `ubuntu-latest`: the page's Node tests and all of `code/tests` with Python 3.11
  and Node 22. Only `code/pixal3d` is checked out of the submodules.
- **Lint:** ruff's pyflakes rules (`F`, `E9`) on the Python that ships, and ESLint's recommended rules on
  `code/spellcast/static/js` (`.github/eslint.config.mjs`).

## Moving a tool to a newer commit

Push the commit in the tool's own repository first, then:

```bat
git -C code/forge fetch
git -C code/forge checkout <commit>
git add code/forge
git commit -m "Update Forge"
```

- `code/instant-meshes`: also rebuild its wheel and commit it.
- `code/pixal3d`: also refresh `code/spellcast/install/constraints-pixal3d.txt` from a working environment.
- `code/triflow`: rebuild its wheels when the commits it pins for them change (`code/release/wheels/README.txt`).

## Rebuilding native parts

- **Instant Meshes wheel** (Windows, Visual Studio 2022 with *Desktop development with C++*):
  `git -C code/instant-meshes submodule update --init ext/dset ext/pss ext/pcg32` then
  `python prepare_release.py build-wheel`. Commit the wheel and its `.json`.
- **Qwen-Image's engine** ([stable-diffusion.cpp fork](https://github.com/IgorAherne/stable-diffusion.cpp/tree/spellcast-perf),
  CUDA Toolkit 12.8): see `DEVELOPERS.md` for the exact CMake line and packaging. Before pinning a build, compare its
  pictures with the pinned build's at the same seeds. Linux: `code/release/engine/build_engine_linux.sh`.

## Making a release

`prepare_release.py` runs on Windows only, and `check` needs Visual Studio 2022 with the C++ tools.

1. Bump `__version__` in `code/spellcast/__init__.py`, commit and push. The tools' pinned commits must already be on
   GitHub.
2. `python prepare_release.py check` and fix every `[FAIL]`.
3. `python prepare_release.py build`. It clones the **committed, pushed** state into `release/staging/`, keeping
   `.git` so users can update, fetches the tools at their pinned commits, and writes
   `release/spellcast3d-<version>-windows.zip` and `…-linux.zip`. Use `--system windows|linux` for one.
4. Test each zip on a clean machine.
5. Draft a GitHub release and upload both zips. **Never commit a zip.**
6. Point the download links at the new release: `README.md`, `DEVELOPERS.md` and the wiki's [Home](Home),
   [Installation](Installation) and sidebar (`.github/wiki/_Sidebar.md`) name the version and its zips.

Or let GitHub do steps 2, 3 and 5: after step 1, run the **Release** workflow on `main` (*Actions → Release → Run
workflow*).

<details><summary>What the Release workflow does</summary>

- On a Windows runner it runs `fetch-tools`, `check` and `build`, then publishes both zips as the release
  `v<version>`.
- Tick *draft* to test them first and publish the draft yourself.
- It refuses a version that already has a release.
- A pull request that changes the release tooling builds both zips the same way without publishing them.

</details>

**Never amend or force-push a released commit**: users update from it.

<details><summary>All prepare_release.py commands</summary>

| Command | What it does |
|---|---|
| `python prepare_release.py fetch-tools [--force]` | download and verify `tools/python` and `tools/git` |
| `python prepare_release.py build-wheel [--python EXE] [--no-test]` | build the Instant Meshes wheel into `code/whl` |
| `python prepare_release.py check` | is the repository ready to release? |
| `python prepare_release.py scan-cpu PATH ... [--all]` | would these binaries run on a CPU without AVX2? |
| `python prepare_release.py build [--system windows\|linux\|all] [--from-worktree] [--allow-unpushed] [--out DIR] [--no-zip]` | assemble and zip the release |
| `python prepare_release.py clean [--yes] [--venvs] [--tools] [--submodules]` | remove caches, logs and the staging folder |

</details>

A release's working tree shows an artist only `code`, `models`, `run-browser`, `tools`, the two text files and
`spellcast3d-config.ini`, plus only its own system's scripts. Everything else (tests, `README.md`, `DEVELOPERS.md`,
`.github/`, …) stays in git but is left out by a sparse checkout.
