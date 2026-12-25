# Spellcast3D Wiki

Spellcast3D is a free, open-source app for making **many game-ready 3D assets at once** on your own PC. It runs
locally and you use it in your web browser. It turns pictures into textured 3D models, rebuilds them as clean
low-poly meshes with UVs, and bakes PBR textures onto them, ready to drop into a game engine.

> This wiki describes Spellcast3D 1.1.4. The download zips are 1.0.4: `tools\update.bat`
> (Linux: `tools/update.sh`) brings them up to date. See [Updating](Updating).

![Four assets made one at a time load a neural net 12 times; stage by stage, only 3 times](https://raw.githubusercontent.com/speedyrulz/Spellcast3d/main/spellcast3d-stage-by-stage.gif)

## The core idea: stage by stage

Most pipelines finish one asset before starting the next, so every AI model gets loaded again for every asset.
Spellcast3D does the opposite:

**All Images → All 3D Generations → All Retopology → All Projection**

Each neural net loads once per stage, and every asset in the project uses it. The more assets you make at once,
the more time you save.

| Stage | What it does | Tool |
|---|---|---|
| [Images](Stage-1-Images) | render, import or slice pictures and character sheets; tileable textures | Qwen-Image 2.1 (built in), FLUX.3 Klein or Forge Neo (optional) |
| [3D](Stage-2-3D) | picture (or several views) → textured high-poly mesh | Pixal3D, optionally Hi3D for the shape |
| [3D-Refine](3D-Refine) | optional: goes over the 3D models you choose once more, for cleaner, crisper shapes | Direct3D-V3, or Hi3D |
| [Omni-Texture](Stage-3-Omni-Texture) | optional: repaints the colour texture, sharper, from 8 sides | Qwen-Image 2.1 + albedo LoRA, 4xNomos2 / SeedVR2-3B for detail |
| [Retopo](Stage-4-Retopo) | clean low-poly mesh with UVs | TriFlow, LATO.2 or Instant Meshes |
| [Projection](Stage-5-Projection-and-Export) | bakes the detailed textures onto the clean mesh | Spellcast3D's own baker |
| [All Pivots](All-Pivots) | optional: stands each model on the floor, or moves and turns it, as its saved files will have it | |
| [Export](Stage-5-Projection-and-Export#export-all) | saves every prop's low poly and high poly: GLB, FBX, OBJ + PBR maps | |

## Start here

- **Download** [Spellcast3D 1.0.4](https://github.com/speedyrulz/Spellcast3d/releases/tag/v1.0.4): [Windows zip](https://github.com/speedyrulz/Spellcast3d/releases/download/v1.0.4/spellcast3d-1.0.4-windows.zip) (711 MB) · [Linux zip](https://github.com/speedyrulz/Spellcast3d/releases/download/v1.0.4/spellcast3d-1.0.4-linux.zip) (654 MB)
- **New user?** Read [Installation](Installation), then [Getting Started](Getting-Started).
- **Something broken?** See [Troubleshooting](Troubleshooting).
- **Selling what you make?** Check [Licences](Licences) first: some parts are non-commercial.
- **Working on the code?** Start with the [Developer Guide](Developer-Guide) and [Architecture](Architecture).

## Requirements at a glance

- Windows 10 / 11 (64-bit) or 64-bit Linux (glibc 2.35+, e.g. Ubuntu 22.04)
- NVIDIA graphics card with **8 GB of video memory** or more (GTX 10xx or newer; RTX 30xx and newer are fastest),
  driver **570 or newer**
- **16 GB** of RAM
- About **103 GB** of free disk space

Python, git and CUDA are bundled; on Linux you install git and a few system packages yourself (see
[Installation](Installation#linux)).

## All pages

**Using Spellcast3D**
- [Installation](Installation)
- [Getting Started](Getting-Started)
- [Stage 1: Images](Stage-1-Images)
- [Stage 2: 3D](Stage-2-3D)
- [Stage 3: 3D-Refine](3D-Refine)
- [Stage 4: Omni-Texture](Stage-3-Omni-Texture)
- [Stage 5: Retopo](Stage-4-Retopo)
- [Stage 6: Projection](Stage-5-Projection-and-Export)
- [Stage 7: All Pivots](All-Pivots)
- [Stage 8: Export](Stage-5-Projection-and-Export#export-all)
- [Viewer and Shortcuts](Viewer-and-Shortcuts)
- [Configuration](Configuration)
- [Models and Disk Space](Models-and-Disk-Space)
- [Updating](Updating)
- [Troubleshooting](Troubleshooting)
- [Licences](Licences)

**Under the hood**
- [Architecture](Architecture)
- [Project Files](Project-Files)
- [Hub HTTP API](Hub-HTTP-API)
- [Developer Guide](Developer-Guide)
- [Editing this Wiki](Editing-this-Wiki)

## Links

- Source code: [speedyrulz/Spellcast3d](https://github.com/speedyrulz/Spellcast3d)
- Downloads: [Spellcast3D 1.0.4](https://github.com/speedyrulz/Spellcast3d/releases/tag/v1.0.4) · [all releases](https://github.com/speedyrulz/Spellcast3d/releases)
- Video demo: [YouTube](https://www.youtube.com/watch?v=PVsLIxGTDQM)
- Community: [Discord](https://discord.gg/yg4dABJpyZ) · [Website](https://spellcast3d.com)
