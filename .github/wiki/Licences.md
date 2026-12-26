# Licences

Each part of Spellcast3D keeps its own licence. **Read them before selling anything you make: some parts are
non-commercial only.** This page is a plain-language summary, not legal advice. The authoritative texts are linked
below, and [`README - LICENSE.txt`](https://github.com/speedyrulz/Spellcast3d/blob/main/README%20-%20LICENSE.txt) ships
with every copy.

## Can I sell what I make?

| Step | Tool | Commercial use of the result |
|---|---|---|
| Images | **Qwen-Image 2.1** (default) | **Yes.** The pictures are yours, also for commercial work ([Qwen's statement](https://x.com/QwenDevs/status/2101917379785838660)). |
| Images | **FLUX.3 Klein** (optional) | Only for creators and companies under **US$5 million** yearly revenue. A *Kommunity licence* chip shows while it's picked. |
| Images | **Forge Neo** (optional) | Depends on the image model you load. |
| 3D | **Pixal3D**, Hi3D shapes | Fine for commercial work itself. Some dependencies are non-commercial: among them **MoGe-2**'s weights, which work out the camera of a single picture. |
| 3D-Refine | **Direct3D-V3** or **Hi3D** | Fine for commercial work itself. Some dependencies are non-commercial. |
| Omni-Texture | Qwen-Image 2.1 + Spellcast3D Albedo LoRA, 4xNomos2, SeedVR2-3B | Yes: Qwen research licence (renders can be used commercially), CC BY 4.0, Apache-2.0. |
| Retopo | **Instant Meshes** or **LATO.2** | **Yes.** |
| Retopo | **TriFlow** | **No: non-commercial only.** A *Non-commercial* chip shows wherever TriFlow is picked. |
| Projection | Spellcast3D's baker | **Yes.** |

TriFlow is the default retopology method until you pick another one. For commercial work, pick **LATO.2** or
**Instant Meshes** on the Retopo page. Your pick becomes the default for new props.

## Full list

Every part and its licence text.

<details><summary>Full licence table</summary>

| Part | Licence |
|---|---|
| Spellcast3D, including its baker | [AGPL-3.0](https://github.com/speedyrulz/Spellcast3d/blob/main/LICENSE) |
| Qwen-Image 2.1 | [Qwen Research License](https://huggingface.co/Qwen/Qwen-Image-2.1/blob/d26bb61231c349cf6b7896fa83353113880e1ba3/LICENSE) (renders can be used commercially) |
| Qwen3-VL text encoder | Apache-2.0 |
| stable-diffusion.cpp (runs Qwen-Image / FLUX.3) | [MIT](https://github.com/leejet/stable-diffusion.cpp) |
| Spellcast3D Albedo LoRA | [Qwen Research License](https://huggingface.co/IgorAherne/spellcast3d-marigold-albedo-qwen-image-2.1/blob/main/LICENSE) (renders can be used commercially) |
| 4xNomos2_hq_mosr | [CC BY 4.0](https://huggingface.co/Phips/4xNomos2_hq_mosr), by Philip Hofmann |
| SeedVR2-3B | [Apache-2.0](https://huggingface.co/ByteDance-Seed/SeedVR2-3B), by ByteDance Seed; run by [numz's SeedVR2 runner](https://github.com/numz/ComfyUI-SeedVR2_VideoUpscaler) (Apache-2.0) |
| FLUX.3 Klein (optional) | [FLUX Kommunity License](https://huggingface.co/unsloth/flux-3-image-klein-GGUF/blob/12ef13ce920d53f45fe805093910c899668b9e76/LICENSE.md) |
| Forge Neo (optional) | [AGPL-3.0](https://github.com/IgorAherne/stable-diffusion-webui-forge/blob/neo/LICENSE), plus each image model's own licence |
| Pixal3D | [MIT](https://github.com/IgorAherne/Pixal3D/blob/master/LICENSE); parts it downloads: [RMBG-2.0](https://huggingface.co/briaai/RMBG-2.0), [nvdiffrast](https://github.com/NVlabs/nvdiffrast/blob/main/LICENSE.txt), [nvdiffrec](https://github.com/NVlabs/nvdiffrec/blob/main/LICENSE.txt), [DINOv3](https://github.com/facebookresearch/dinov3/blob/main/LICENSE.md), [MoGe-2](https://huggingface.co/microsoft/moge-2-vitl) (its weights: [CC BY-NC-SA 4.0](https://creativecommons.org/licenses/by-nc-sa/4.0/), **non-commercial use only**; its code: MIT, its DINOv2 modules Apache-2.0) |
| Direct3D-V3 (optional) | MIT ([DreamTech](https://github.com/DreamTechAI/Direct3D-V3); its int8 weights by [MostAadTech](https://huggingface.co/MostAadTech/Direct3D-V3-int8), MIT); its picture encoder: [DINOv3 License](https://github.com/facebookresearch/dinov3/blob/main/LICENSE.md) (the text lies beside the encoder in `models/direct3d`) |
| Hi3D (optional) | [Hi3D Open License Agreement](https://huggingface.co/hi3d-official/Hi3Dv1.0/blob/d502e938cbedc6e87aba8884614c5ca6d177a4b6/LICENSE) with its Acceptable Use Policy; DINOv2 Apache-2.0, CLIP and TRELLIS.2's encoder MIT |
| TriFlow | [ADPNCL 1.0](https://github.com/IgorAherne/triflow/blob/main/LICENSE) (non-commercial); part it downloads: [MeshLib](https://github.com/MeshInspector/MeshLib/blob/master/LICENSE) |
| LATO.2 | [MIT](https://github.com/IgorAherne/LATO2-stableprojectorz/blob/master/LICENSE) (DINOv2: Apache-2.0) |
| Instant Meshes | [BSD-3-Clause](https://github.com/IgorAherne/instant-meshes-py/blob/master/LICENSE.txt) |
| three.js (the page's 3D viewer) | MIT |

</details>

## Required notices

> Qwen is licensed under the Qwen RESEARCH LICENSE AGREEMENT, Copyright (c) 2026 Hangzhou Tongyi Laboratory
> Technology Co., Ltd. All Rights Reserved.

> Hi3D is licensed under the Hi3D Open License Agreement Version 1.0. Copyright © 2026 OCEANO HK HOLDING LIMITED.
> All rights not expressly granted are reserved. The Hi3D trademarks are owned by OCEANO HK HOLDING LIMITED or its
> applicable affiliate(s).

The page shows "Powered by Hi3D 1.0" while Hi3D is used, as Hi3D's licence asks.

> TriFlow: Copyright (c) 2026 Haoxuan Li. Licensed under the Automotive Development Public Non-Commercial License v1.0.

Spellcast3D runs a modified TriFlow, derived from the TriFlow provided by Haoxuan Li. Its
[repository](https://github.com/IgorAherne/triflow) holds that license and lists every change (CHANGES.md).

## How TriFlow is changed

TriFlow's licence (ADPNCL 1.0, section 3.4) asks that every change to its source is documented and sent to its
contributor.

- So changes to TriFlow are made only in its own repository, with a dated entry in its `CHANGES.md`.
- Spellcast3D itself never edits or adds files in `code/triflow`.
- It's checked out byte-for-byte (`core.autocrlf=false`, one submodule level at a time), and
  `prepare_release.py check` verifies it. See the
  [Developer Guide](Developer-Guide#triflow-must-stay-byte-identical).
