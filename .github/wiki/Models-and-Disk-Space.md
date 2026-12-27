# Models and Disk Space

Every AI model lives in the `models` folder. **Updates and reinstalls never touch it.** Spellcast3D downloads what's
missing by itself, in the background, at pinned versions, with each file's SHA-256 checked. An interrupted download
carries on where it stopped.

**Keep the models on the same drive as Spellcast3D.** Spellcast3D uses links (which take no extra space) to share
files between folders and tools, and links only work within one drive.

## What goes where

| Folder | What | Size | When |
|---|---|---|---|
| `models/qwen-image` | Qwen-Image 2.1 Turbo, VAE, text encoder (Qwen3-VL-8B), Omni-Texture's detail networks | ~11 GB | first start |
| `models/qwen-image` | Qwen-Image 2.1 Full | +4.2 GB | on request (Images → Model) |
| `models/flux3-klein` | FLUX.3 Klein | 6.8 GB | on request (Images → Model) |
| `models/checkpoints`, `loras`, `vae`, `text-encoders` | your own models for Forge Neo | yours | you put them there |
| `models/pixal3d` | Pixal3D | ~27 GB, + up to 14 GB of faster-loading copies | first start |
| `models/pixal3d` | Pixal3D's multi-view models | 22 GB, + up to 14 GB of copies | on request (3D stage) |
| `models/hi3d` | Hi3D | 11.4 GB | first start, after the installation |
| `models/direct3d` | Direct3D-V3 (3D-Refine) | ~4.5 GB, +1.4 GB for Bold | on request (3D-Refine), after asking you |
| `models/lato2` | LATO.2 (+ DINOv2) | 4.8 GB | first start |
| `models/triflow` | TriFlow | 1.3 GB | first start |

The rest of the ~103 GB is the tools' Python environments (`code/venvs`, one per tool) and the installer's kept
downloads (`code/venvs/downloads`).

## Already have the models?

Copy them into `models` **with the same names and subfolders before the first start**. Only what's missing is then
downloaded. Models already in your HuggingFace download folder, on the same drive, are found by themselves. You can
also point the installer at another Spellcast3D's `models` folder:

```bat
tools\python\python.exe code\install.py --models-from D:\old-spellcast3d\models
```

For Qwen-Image 2.1, LATO.2 and TriFlow, that creates hard links instead of downloading (same drive only). For
Pixal3D, copy the files as described below.

### Qwen-Image 2.1 (`models/qwen-image`)

| File | From |
|---|---|
| `qwen-image-2.1-turbo-Q4_K_M.gguf` (the size the config picks) | `huggingface.co/unsloth/Qwen-Image-2.1-Turbo-GGUF` |
| `qwen-image-2.1-Q4_K_M.gguf` (Full, optional) | `huggingface.co/unsloth/Qwen-Image-2.1-GGUF` |
| `qwen_image_2.1_vae_bf16.safetensors` | the `vae` folder of `huggingface.co/unsloth/Qwen-Image-2.1-FP8` |
| `Qwen3-VL-8B-Instruct-UD-Q4_K_XL.gguf` | `huggingface.co/unsloth/Qwen3-VL-8B-Instruct-GGUF` |
| `Qwen3-VL-8B-Instruct-mmproj-F16.gguf` | the same repository's `mmproj-F16.gguf` |
| `detail/4xNomos2_hq_mosr.safetensors` (9 MB) | `huggingface.co/Phips/4xNomos2_hq_mosr` |
| `detail/seedvr2/` (3.9 GB) | `huggingface.co/numz/SeedVR2_comfyUI`, with its runner's code |
| `albedo/` (1.2 GB), Omni-Texture's albedo LoRA | `huggingface.co/IgorAherne/spellcast3d-marigold-albedo-qwen-image-2.1` |

To use another size, change `quality` in [`spellcast3d-config.ini`](Configuration#model-size-quality) and restart.
Only the Turbo of that size is downloaded. A bigger size already on disk is used without any download. You can delete
sizes you no longer use.

### FLUX.3 Klein (`models/flux3-klein`, optional)

`flux-3-image-klein-UD-Q4_K_XL.gguf` (from `huggingface.co/unsloth/flux-3-image-klein-GGUF`), its text encoder
`Qwen3VL-4B-Instruct-Q4_K_M.gguf` (`huggingface.co/Qwen/Qwen3-VL-4B-Instruct-GGUF`) and `flux2-vae.safetensors`
(`split_files/vae` of `huggingface.co/Comfy-Org/Flux-2-Klein-4B`).

### Forge Neo image models

Used only when the config picks Forge Neo. Spellcast3D comes without a checkpoint.

| Folder | What |
|---|---|
| `checkpoints/` | image models (`.safetensors`), e.g. an SDXL model from civitai.com or huggingface.co |
| `loras/` | LoRAs |
| `vae/` | VAE files |
| `text-encoders/` | text encoders (Flux, Z-Image, Qwen-Image and similar models need these as separate files) |

Subfolders are fine. A new checkpoint or LoRA appears after **Refresh** next to the model list, or at the next start.
New VAE and text-encoder files are read when the image generator starts. Already have a big collection elsewhere?
Don't copy it: add its folder in *Settings → Advanced → Extra model folders*.

### Pixal3D (`models/pixal3d`)

If you have Pixal3D's models from StableProjectorz, copy what's **inside** its `MODELS` folder here:

```
models/pixal3d/dinov3/
models/pixal3d/RMBG-2.0/
models/pixal3d/hub/
models/pixal3d/torch/
```

If you copy the whole `MODELS` folder in, Spellcast3D moves its contents up for you.

Once they're there, Spellcast3D writes faster-loading copies (the six `*.model-dtypes.safetensors` files under
`pixal3d/hub`, 14.4 GB, plus six more with the multi-view models). Deleting them only makes the 3D step load slower.
They're made again the next time Pixal3D is updated.

Under `pixal3d/hub` is also **MoGe-2** (`huggingface.co/microsoft/moge-2-vitl`), which works out the camera of a single
picture. Its weights are for non-commercial use only (see [Licences](Licences)).

`code/pixal3d/MODELS` is a link to this folder.

### Hi3D (`models/hi3d`, optional)

Used by 3D-Refine (when picked there) and by the 3D stage's Shape *Hi3D*.

- The download starts by itself once the installer is through, and Spellcast3D then measures Hi3D's convolutions on
  your graphics card (a few minutes).
- If the download stopped, the 3D and 3D-Refine stages offer to try again.

<details><summary>What the folder holds</summary>

It holds:
`Hi3Dv1.0/` (`huggingface.co/hi3d-official/Hi3Dv1.0`), `dinov2-large/`, `clip-vit-large-patch14/` and
`trellis2-shape-encoder/ckpts/` (the two `shape_enc_next_dc_f16c32_fp16` files of `huggingface.co/microsoft/TRELLIS.2-4B`).

</details>

### Direct3D-V3 (`models/direct3d`, optional)

3D-Refine's default refiner. Spellcast3D asks before downloading it, when you first pick it or refine with it, and
asks again when you first pick its *Bold* way.

<details><summary>What the folder holds</summary>

It holds `stages-w8g32/` (its stages as int8 weights, packaged by
@MostAadTech, from `huggingface.co/MostAadTech/Direct3D-V3-int8`) and `dinov3-vith16plus-fp16/` (the picture encoder
DINOv3 ViT-H+/16, with its `LICENSE.md`).

It also reads Hi3D's shape encoder in `models/hi3d`, which its download
brings if Hi3D's hasn't yet.

</details>

### LATO.2 (`models/lato2`) and TriFlow (`models/triflow`)

- LATO.2: `vflow.pt`, `vvae.pt`, `offset_head.pt`, `tflow.pt`, `tvae.pt`, `voxel_encoder.pt` (from
  `huggingface.co/0x4c48/LATO.2`), plus `dinov2/checkpoints/dinov2_vitl14_reg4_pretrain.pth` and its code in
  `dinov2/facebookresearch_dinov2_main/`.
- TriFlow: `flow_model.safetensors`, `sdf_vae.safetensors`, `nvv_vae.safetensors` (from `huggingface.co/lihcxr/TriFlow`).
  They're hard-linked into `code/triflow/checkpoints`.

The full, authoritative list ships in [`models/README.txt`](https://github.com/speedyrulz/Spellcast3d/blob/main/models/README.txt).

## Freeing disk space

- Delete Qwen-Image sizes you no longer use from `models/qwen-image`.
- Delete Pixal3D's `*.model-dtypes.safetensors` copies. The 3D step then loads more slowly.
- `code/venvs/downloads` holds the installer's big downloads so a repair never fetches them twice. It's safe to
  delete, but a later repair downloads them again.
- Your `projects` folder keeps the two most recent Omni-Texture results and two bakes per prop, and clears the tools'
  scratch space (`projects/<project>/temp/`) by itself.
