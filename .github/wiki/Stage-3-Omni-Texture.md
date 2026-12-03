# Stage 3: Omni-Texture (optional)

Omni-Texture **repaints a 3D model's colour texture** so it's sharper and more consistent. Qwen-Image 2.1 paints
the model from eight sides, and each painting is projected back onto a copy of the model. Props you don't choose
keep the texture the 3D stage gave them.

Omni-Texture needs the built-in **Qwen-Image 2.1** image generator. It isn't available while
`spellcast3d-config.ini` picks Forge Neo.

## Choosing props and running it

1. Tick the box to the **right of a prop's tile** to choose it (clicking the tile itself only opens the prop).
2. Press **Omni-Texture the chosen** in the viewport's lower-left corner. One job paints every chosen prop that
   doesn't have a fresh result yet.

Going on to Retopo never starts Omni-Texture. Only this button does. A chosen prop that hasn't been painted is baked
with the texture it already has.

## How it works

- **Eight views:** front, back, the four diagonals between them, from above and from below.
- **Painted together:** the views are laid out by their outlines on one square *sheet*, all at one scale, and
  Qwen-Image paints the sheet in one go, so the views agree with each other. A prop's eight views usually take two
  sheets.
- **What Qwen-Image sees** for each sheet: the model's depth map from those cameras, and the prop's own pictures
  (front, then back / left / right as far as it has them) as examples. It's never shown the model's existing
  texture, because it would copy it instead of painting a better one.
- **Lighting removed:** each painting goes through Spellcast3D's **albedo LoRA** (trained following
  [Marigold V2](https://github.com/huawei-bayerlab/marigold-v2)'s recipe), which takes the lighting and shading off
  before it goes onto the model. The result is flat base colour that bakes and relights correctly.
- **Detail pass:** after the last prop is painted, the paintings can be enlarged before they go onto the model.

### Detail (General Render Settings)

This setting is shared by every prop in the project:

| Detail | Network | What it does |
|---|---|---|
| **Original** | none | the views go onto the model as painted |
| **Upscaled** *(Better)* | [4xNomos2_hq_mosr](https://huggingface.co/Phips/4xNomos2_hq_mosr) | made twice as large by an upscaler |
| **Detailed** *(Best, default)* | [SeedVR2-3B](https://huggingface.co/ByteDance-Seed/SeedVR2-3B) | drawn again at twice the size; **Boldness** (0 to 50%) sets how freely it redraws |

The detail pass runs once per job: Qwen-Image leaves the graphics card, the network loads once, and every prop's
paintings are enlarged. If a prop can't be improved, it keeps its result as painted and the job says why.

## Reviewing the result

- The switch at the viewport's top right shows the **Omni-Texture** result or the **Original** 3D model.
- On the right are the pictures that went onto the model:
  - **Hover** one to see only that view's share on the model.
  - **Click** one to hide it from the model or show it again (the eye in its middle shows which).
  - **×** takes it off the model. Ctrl+Z brings it back.
  - **Alt + click** shows exactly what Qwen-Image was given and what it answered.
- **Edge fade**: under a repaint's pictures, this slider sets how far its edge fades into what's around it. It
  updates without running Qwen-Image again.

## Fixing parts by hand

The bottom-right corner of the viewport holds painting tools (see
[Viewer and Shortcuts](Viewer-and-Shortcuts#painting-tools)):

- **Marker** and **Clone stamp**: paint directly onto the texture. Your hand paint is kept as a layer over later
  repaints.
- **Mask marker**: paint magenta over what came out wrong. The side panel's button becomes **Render Masked**, with an
  optional field for your own words. Qwen-Image repaints just the masked surface, as the viewport's camera sees it,
  and the result becomes a new step.
  - **No Facets** blurs the depth map Qwen-Image sees until the model's flat faces disappear from it.
  - **Inverse perspective** bends the view around the model so surfaces that turn away from the camera (a face's
    cheeks) can be seen, masked and repainted. A slider sets how far.

Ctrl+Z / Ctrl+Y walk back and forth through strokes, repaints and removed pictures, each as its own step.

These tools work on **any** prop's 3D model, chosen or not. The first tool you pick makes a copy of the model the
first step of a result of its own. If that prop is painted by a job later, your work stays on top of the job's views.

## What the later stages use

- **Retopo** always reads the 3D model's **shape**. Omni-Texture changes only the colours.
- **Projection** bakes the Omni-Texture's colours, as shown, while the prop is chosen and has a fresh result.
  Otherwise it bakes the 3D model's own texture.
- A new 3D model makes the prop's Omni-Texture out of date.

## Faster repaints

The *faster* switch for Omni-Texture uses int8 matrix maths for Qwen-Image's repaints. It's set for every project,
and Qwen-Image restarts to apply it.

## The Omni-Texture test (for development)

*Settings → Omni-Texture test* loads a 3D model straight from a file and Omni-Textures it without going through Images
and 3D, using the number of cameras and the words you set there. The model becomes a new prop of the open project.
