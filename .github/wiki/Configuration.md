# Configuration

Spellcast3D has three places for settings:

| Where | What | Applies |
|---|---|---|
| `spellcast3d-config.ini` (Spellcast3D folder) | image generator, model sizes, graphics card, profiling | at the next start |
| **Settings** (gear icon, top right) | GPU sharing, staying awake, Forge Neo's extra model folders, display options, debugging | at once (some tools restart) |
| `code/settings.json` | advanced overrides of `code/spellcast/defaults.json` (ports, tool options) | at the next start |

Per-prop settings (prompt, quality, retopo sizes, bake options…) live in the project and are covered on each
[stage's page](Getting-Started). So are the settings that hold for a whole project, such as those of
[3D-Refine](3D-Refine).

## spellcast3d-config.ini

A plain text file you edit in Notepad. A line that starts with `;` is switched off, and a `;` after a value starts a
comment. **Change a line, save, close Spellcast3D and start it again.** It installs what the new choice needs and
keeps the old one, so switching back is instant.

The file isn't tracked by git (so updates never fight over your edits). If it's missing, it's recreated from
`code/spellcast/config-template.ini`.

### Image generator

```ini
[image generator]
backend = qwen      ; Qwen-Image 2.1, built in (default)
; backend = forge   ; Forge Neo WebUI with your own Stable Diffusion models
```

Keep **one** backend line switched on. Only the chosen generator is installed. The Images page's model choice
(Turbo / Full / FLUX.3 Klein) and [Omni-Texture](Stage-3-Omni-Texture) need `qwen`.

### Model size (`quality`)

The size of the Images stage's models: the same setting applies to Qwen-Image 2.1 Turbo, the full Qwen-Image 2.1 and
FLUX.3 Klein.

| `quality` | Qwen-Image file | FLUX.3 Klein file | Suits |
|---|---|---|---|
| `Q3_K_M` | 3.2 GB | 3.3 GB | 6 GB cards |
| `Q4_K_M` | 4.2 GB | 3.9 GB | **default** |
| `Q5_K_M` | 5.4 GB | 4.5 GB | |
| `Q6_K` | 6.3 GB | 4.8 GB | |
| `Q8_0` | 7.6 GB | 6.1 GB | 16 GB+ cards |

FLUX.3 Klein also needs 2.8 GB of other files at any size. Bigger is a little better, and needs more video memory and
download. If a bigger size is already in the models folder, it's used instead of downloading the configured one.

### Text encoder (`text_encoder`)

Qwen3-VL-8B reads your words and example pictures, once per picture. Bigger is a little more faithful to long or
subtle descriptions, at the cost of more RAM and download. Drawing speed is unchanged.

`UD-Q4_K_XL` (5.1 GB, **default**) · `UD-Q5_K_XL` (5.9 GB) · `UD-Q6_K_XL` (7.5 GB) · `Q8_0` (8.7 GB) ·
`UD-Q8_K_XL` (10.8 GB)

### Graphics card

```ini
[graphics card]
graphics_card = auto
```

Only matters on a PC with more than one NVIDIA card. `auto` picks the best one for Spellcast3D: a card with 8 GB or
more, an RTX before a GTX 10xx, then the most video memory. To pick another, write its number as `nvidia-smi` lists
the cards (`0`, `1`, …).

### Profiling (developers)

```ini
[profiling]
use_python_profiler = off            ; pyinstrument on the Qwen-Image launcher's Python code
use_torch_profiler = off             ; every CUDA kernel, per phase and step (torch.profiler)
diagnostic_enable_sync_hunter = off  ; where the CPU waits for the GPU, and GPU idle gaps
```

Switch **one** on and restart. Qwen-Image then starts with that profiler attached, and reports go to
`code/logs/profiling/`.

### Mistakes in the file

A mistake never starts a download you didn't choose. An unknown backend, two backend lines on, or every backend line
off means **no** image generator is installed. The page then says which line to fix. An unknown `quality` falls back
to the default size, with a warning.

## Settings dialog

The gear icon in the header.

### Advanced

- **Extra model folders** (Forge Neo only): folders of models you keep elsewhere, for example another Forge, A1111 or
  ComfyUI install, one per line. They're used in place, and nothing is copied.
- **Open the models folder**
- **Share the GPU: one AI tool at a time** (recommended, on): before an AI tool starts (image generator, Pixal3D,
  LATO.2, TriFlow), the one on the graphics card is stopped and its video memory freed. **Turn this off only with
  24 GB of video memory or more.**
- **Keep this PC awake while jobs run** (on): Windows doesn't go to sleep by itself while a job is at work, or waits for
  a tool that is being installed (until that installation ends, well or not). The screen may still switch off.
  It does not stop a sleep you choose yourself, a closed laptop lid, or a restart by
  Windows Update, and on battery some laptops go to sleep all the same: keep it plugged in. It takes effect at once, also for a job that is running. On Linux it does nothing. It's stored as
  `keep_awake`.
- **Always show the buttons for one prop** (off): the button for just the prop on screen (*Make 3D model*, *Refine this
  model*, *OmniTex it*, *Make clean mesh*, *Bake textures*, …) is there from the start in every stage, so you can try one
  prop before you start them all. Props made one at a time load the AI models again each time. The stage's other rules
  still hold: in Omni-Texture the prop's tile must say **Include**, for example. It's stored as `one_prop_buttons`.
- **Animations**, **Show tooltips**, **Faster 3D view**: see
  [Viewer and Shortcuts](Viewer-and-Shortcuts#display-options).

### Debugging

Each tool's state with **Start** / **Stop**, its live log, and the video memory in use. Tools start and stop by
themselves. This is where to look when something seems stuck.

**Measure the graphics card again** (below the tools) repeats the measurement the installer made for the 3D
generator. It takes a few minutes, and 3D jobs wait meanwhile. Close heavy programs first.

### Omni-Texture test

See [Omni-Texture](Stage-3-Omni-Texture#the-omni-texture-test-for-development).

## Skipped stages

The header's **Skip** button on 3D-Refine, Omni-Texture, Retopo, Projection or All Pivots makes the buttons that lead
from stage to stage pass over that stage, in every project. A click on the stage still opens it. **Don't skip** takes
it back. It's stored as `skip_stages`, with the ids `refine`, `omnitexture`, `retopo`, `projection` and `pivots`.

## The "faster" switches

The Images, 3D and Omni-Texture panels have one each. They apply to **every** project, and the tool restarts to use them:

| Switch | Where | Effect |
|---|---|---|
| Faster image generation | Images | int8 matrix maths for Qwen-Image's pictures: about 20–40% less time. Small details (an eye, a buckle) can come out differently, and some instructions may be ignored, for example a four-view character sheet. |
| Faster image generation (for Omni-Texture) | Omni-Texture | the same, for Omni-Texture's repaints |
| Faster 3D generation | 3D → More | Pixal3D's conditioning and coarse stages on their fast paths (only changes anything on RTX 30xx+) |

All are off by default. In `code/settings.json` they're `qwen.int8_matmul: true`,
`qwen.int8_matmul_omnitexture: true` and, for the 3D switch, `pixal3d.coarse_exact: false`.

## code/settings.json and defaults

`code/spellcast/defaults.json` holds the defaults. `code/settings.json` (not tracked by git) holds only what you
changed, and is deep-merged over them. The Settings dialog writes it for you. A `null` value removes an override.

```json
{
  "ports": {"hub": 7770, "forge": 7771, "pixal3d": 7772, "imesh": 7773, "lato2": 7774, "triflow": 7775,
            "qwen": 7776},
  "open_browser": true,
  "gpu_exclusive": true,
  "keep_awake": true,
  "one_prop_buttons": false,
  "skip_stages": [],
  "forge":   {"ckpt_dirs": [], "extra_args": []},
  "pixal3d": {"low_vram": "auto", "attn_backend": "auto", "sage": "auto", "int8": "auto", "coarse_exact": true,
              "wave_size": 0, "allow_spill": false},
  "imesh":   {"threads": -1},
  "lato2":   {"low_vram": "auto"},
  "retopo":  {"default_method": "triflow"},
  "qwen":    {"int8_matmul": false, "int8_matmul_omnitexture": false}
}
```

### Ports

The hub (the page) listens on **7770**. Each tool runs its own local server on the next ports:

| Port | Process |
|---|---|
| 7770 | hub: the page and its API |
| 7771 | Forge Neo |
| 7772 | Pixal3D |
| 7773 | Instant Meshes (retopology, baking, model conversion) |
| 7774 | LATO.2 |
| 7775 | TriFlow |
| 7776 | Qwen-Image 2.1 / FLUX.3 Klein |

If port 7770 is taken by another program, the hub uses the next free one and says so in the console. If it's taken by
another Spellcast3D, the second window just points you at the first.

## Command-line options

Arguments to `run-spellcast3d.bat` / `.sh` are passed on to the hub (`python -m spellcast`):

| Option | What it does |
|---|---|
| `--port N` | listen on port N instead of `ports.hub` |
| `--host ADDR` | listen on another address. **Any address other than 127.0.0.1 lets other computers use Spellcast3D with no password**: start and stop its tools, open and change your projects. Use it only on a network you trust. |
| `--no-install` | don't install missing or changed parts in the background (developers) |
| `--open-browser` | open the page once the server listens (the launcher already passes it) |

By default, the hub only accepts requests from this computer, and only from its own page. Requests addressed to
another host name, or sent by other websites, are refused.

### Installer command line

`tools\python\python.exe code\install.py` (Linux: `tools/python/bin/python3 code/install.py`):

| Option | What it does |
|---|---|
| `--if-needed` | exit at once when everything is installed and unchanged |
| `--only IDS` / `--skip IDS` | only / not these components, e.g. `hub,imesh` |
| `--reinstall IDS` | delete these components' environments and install them from scratch |
| `--check` | run the system checks and report the state; change nothing |
| `--dry-run` | print the commands that would run |
| `--models-from DIR` | take Qwen-Image 2.1's, Hi3D's, LATO.2's and TriFlow's models from DIR, e.g. another Spellcast3D's models folder (hard links on the same drive); repeatable |
| `--force-pixal3d` | install Pixal3D even on a card older than a GTX 1060 |
| `--yes` | never wait for a key press |
| `--verbose` | show every line of the tools' installers |
| `--busy-check` | only report whether Spellcast3D or an installer is running |
| `--clone-new-submodules` | clone the tools' submodules that aren't cloned yet, from their pinned line only (the update scripts run it) |

Components: `hub`, `imesh`, `qwen`, `forge`, `pixal3d`, `lato2`, `triflow`.
Exit codes: `0` ok, `1` something failed, `2` (`--check`) something needs installing, `3` another installer or
Spellcast3D is running.

## Environment variables

| Variable | Effect |
|---|---|
| `SPELLCAST_NO_PAUSE=1` | the scripts never wait for a key press (automation, tests) |
| `SPELLCAST_NO_BROWSER=1` | never open a browser tab when the hub starts |
| `SPELLCAST_NO_EXPLORER=1` | never open File Explorer (tests, automation) |
| `SPELLCAST_CONFIG` | use another config file instead of `spellcast3d-config.ini` |
| `SPELLCAST_MODELS_FROM` | like `--models-from`, several folders separated by `;` |
| `SPELLCAST_HI3D_CODE`, `SPELLCAST_DIRECT3D_CODE` | developers: use this checkout of Hi3D's or Direct3D-V3's code instead of `code/hi3d` or `code/direct3d` |
| `SPELLCAST_VERBOSE_INSTALL=1` | like `--verbose`, for the background installer |
| `SPELLCAST_BASE_PYTHON` | Linux: use this 64-bit CPython 3.11 instead of downloading `tools/python` |
