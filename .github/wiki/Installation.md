# Installation

Spellcast3D ships as a zip that holds everything it needs to start: a portable Python, a portable git (Windows) and
the launcher scripts. The first start installs the rest, in the background, while the page is already open.

> This wiki describes Spellcast3D 1.1.4. The download zips are 1.0.4: `tools\update.bat`
> (Linux: `tools/update.sh`) brings them up to date. See [Updating](Updating).

## Requirements

| | Minimum |
|---|---|
| System | Windows 10 or 11, 64-bit, **or** 64-bit Linux with glibc 2.35+ (Ubuntu 22.04, Debian 12, Fedora 36 or later) |
| Graphics card | NVIDIA, **8 GB** of video memory or more, GTX 10xx series or newer (RTX 30xx and newer are the fastest) |
| Driver | NVIDIA driver **570 or newer** (the CUDA 12.8 builds need it) |
| Memory | **16 GB** of RAM |
| Disk | about **103 GB** free: libraries, per-tool environments and AI models |

You don't need to install Python or CUDA yourself, nor git on Windows. They come in the zip or are downloaded into
the Spellcast3D folder. On Linux you install git and a few other system packages yourself (see [Linux](#linux)).

## Windows

1. Download [`spellcast3d-1.0.4-windows.zip`](https://github.com/speedyrulz/Spellcast3d/releases/download/v1.0.4/spellcast3d-1.0.4-windows.zip) (711 MB) from
   [Spellcast3D 1.0.4](https://github.com/speedyrulz/Spellcast3d/releases/tag/v1.0.4), the newest release.
2. Unzip it to a **short path that uses only English letters**, for example straight into `C:\`. The zip holds a
   single folder, `spellcast3d`, so you end up with `C:\spellcast3d`.
   - Don't use the Desktop or the Downloads folder.
   - Avoid `&`, `%` and `!` anywhere in the path.
   - Don't run it from inside the zip. Use *Extract All…* first.
3. Double-click `run-browser\run-spellcast3d.bat`.

A black console window opens, installs Spellcast3D's own hub (about a minute the first time), and then opens your
browser at **http://127.0.0.1:7770**. If the browser doesn't open, open Chrome or Edge and type that address in
yourself.

## Linux

Install the few system packages Spellcast3D uses (Ubuntu / Debian shown):

```bash
sudo apt install git curl unzip build-essential
```

Then:

1. Download [`spellcast3d-1.0.4-linux.zip`](https://github.com/speedyrulz/Spellcast3d/releases/download/v1.0.4/spellcast3d-1.0.4-linux.zip) (654 MB) from
   [Spellcast3D 1.0.4](https://github.com/speedyrulz/Spellcast3d/releases/tag/v1.0.4), the newest release.
2. Unzip it into a short path, for example your home folder. The zip holds one folder, `spellcast3d`.
3. In a terminal, in that folder, run:

```bash
./run-browser/run-spellcast3d.sh
```

The first start downloads a pinned, standalone Python 3.11 (about 31 MB, SHA-256 verified) into `tools/python`,
then carries on as on Windows. On Linux, Spellcast3D uses the system's own `git`.

## What happens at the first start

1. **The hub installs and starts.** This is the small web server behind the page. Its environment is
   `code/venvs/hub`.
2. **Your browser opens the page.** You can create a project and start working right away.
3. **The AI tools install in the background.** This takes 30 to 90 minutes and is mostly downloads (about
   55 GB). A pill in the page's header shows what is being installed and how far it has got. A job for a tool
   that is still installing waits in the queue and starts by itself once the tool is ready. When the installer is
   through, Hi3D's AI models (11.4 GB) download by themselves; only work that uses Hi3D waits for them.
   Direct3D-V3's models are downloaded the first time you pick or use it, after asking you.
4. **Calibration.** At one point the installer measures your graphics card for Pixal3D. The page and the console
   show a **CALIBRATING** notice. Close heavy programs (games, Blender, videos), click in the console and press Enter.
   3D jobs wait until it's done.

Keep the black console window open while you work. Closing it, or pressing Ctrl+C in it, stops Spellcast3D and
every tool it started.

Later starts take only seconds: the installer checks a fingerprint of each component and skips what hasn't changed.

If a start is interrupted (power cut, Ctrl+C, lost connection), just start again. Finished downloads are kept and
only what's unfinished is redone.

## Already have the AI models?

Put them into the `models` folder **before the first start** to skip those downloads. See
[Models and Disk Space](Models-and-Disk-Space) for the exact file names and folders.

## Choosing the image generator before the first start

The zip contains `spellcast3d-config.ini`. Open it in Notepad **before** the first start if you want
[Forge Neo](Configuration#image-generator) instead of the built-in Qwen-Image 2.1, or a different model size.
Only the generator that file picks is downloaded. See [Configuration](Configuration).

## What's in the folder

| Folder / file | What it is |
|---|---|
| `run-browser/` | `run-spellcast3d.bat` (Linux: `.sh`), the script you start |
| `tools/` | the portable Python and git, and the environment and update scripts |
| `code/` | Spellcast3D itself, the AI tools, their environments (`code/venvs`) and logs (`code/logs`) |
| `models/` | every AI model; updates and reinstalls never touch it |
| `projects/` | your work, one folder per project (made on first use) |
| `exports/` | finished models you save, one folder per project and prop (made on first use) |
| `spellcast3d-config.ini` | your choice of image generator, model sizes and graphics card |
| `HOW TO USE - INSTRUCTIONS.txt` | a one-page quick start |
| `README - LICENSE.txt` | a plain-language summary of each tool's licence |

The `.git` folder is hidden. It's how [updating](Updating) works, so leave it there.

## Next

[Getting Started](Getting-Started) walks through making your first batch of assets.
