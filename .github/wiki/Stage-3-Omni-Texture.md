# Stage 4: Omni-Texture (optional)

Omni-Texture **repaints a 3D model's colour texture** so it's sharper and more consistent. Qwen-Image 2.1 paints
the model from eight sides, and each painting is projected back onto a copy of the model. Props you don't choose
keep the texture the 3D stage gave them.

Omni-Texture needs the built-in **Qwen-Image 2.1** image generator. It isn't available while
`spellcast3d-config.ini` picks Forge Neo.

## Choosing props and running it

1. Pick **Include** on a prop's tile to choose it (**Skip** leaves it out; clicking the tile itself only opens the
   prop). Tileable textures can't be chosen.
   **Include all** and **Skip all**, above the props, do it for every prop at once. If that would put a bake you painted
   out of date and the next bake [can't keep your painting](Stage-5-Projection-and-Export#baking-a-painted-prop-again),
   Spellcast3D asks first. Props that are being worked on stay as they are.
2. Press **Omni-Texture the chosen** in the viewport's lower-left corner. One job paints every chosen prop that
   doesn't have a fresh result yet. A chosen prop whose 3D model is still on its way is painted once it has it.

Going on to Retopo never starts Omni-Texture. Only this button does. A chosen prop that hasn't been painted is baked
with the texture it already has.

Once every chosen prop has its result, the button reads **Omni-Texture the chosen again** and asks before painting
them anew. For one prop, use **OmniTex it again** in its panel on the right. It is there as soon as the
prop has an Omni-Texture and its tile says **Include**.

With *Settings → Advanced → Always show the buttons for one prop* on, an included prop that isn't painted yet has
**OmniTex it** there once it has its 3D model: the same painting, for that prop alone.

### The pictures it goes by

The top of the right panel has four slots: **Front**, **Back**, **Left** and **Right**. They show the pictures the
next painting is shown: the prop's own. A chosen prop needs at least a **Front** picture (an imported model has none
until you give it one).

- Click a slot, drop a picture on it or press **Paste** to give another one in its place; **x** takes yours out again.
- The prop's own pictures and 3D model stay as they are.
- [3D-Refine](3D-Refine) shares the Front and Back pictures.

## How it works

Qwen-Image paints the model's eight views together, the albedo LoRA takes the lighting off, and an optional detail
pass enlarges the paintings.

<details><summary>The steps in detail</summary>

- **Eight views:** front, back, the four diagonals between them, from above and from below.
- **Painted together:** the views are laid out by their outlines on one square *sheet*, all at one scale, and
  Qwen-Image paints the sheet in one go, so the views agree with each other. A prop's eight views usually take two
  sheets.
- **What Qwen-Image sees** for each sheet: the model's depth map from those cameras, and the prop's pictures
  (front, then back / left / right as far as it has them) as examples.
  - A prop with pictures is never shown the model's existing texture as an example, because it would copy it instead of
    painting a better one.
- **Lighting removed:** each painting goes through Spellcast3D's **albedo LoRA** (trained following
  [Marigold V2](https://github.com/huawei-bayerlab/marigold-v2)'s recipe), which takes the lighting and shading off
  before it goes onto the model. The result is flat base colour that bakes and relights correctly.
- **Detail pass:** after the last prop is painted, the paintings can be enlarged before they go onto the model.

</details>

### Detail (Global Render Settings)

This setting is at the bottom of the right panel and is shared by every prop in the project. It applies the next time
props are painted:

| Detail | Network | What it does |
|---|---|---|
| **Original** | none | the views go onto the model as painted |
| **Upscaled** *(Better)* | [4xNomos2_hq_mosr](https://huggingface.co/Phips/4xNomos2_hq_mosr) | made twice as large by an upscaler |
| **Detailed** *(Best, default)* | [SeedVR2-3B](https://huggingface.co/ByteDance-Seed/SeedVR2-3B) | drawn again at twice the size; **Boldness** (0 to 50%, default 25%) sets how freely it redraws |

The detail pass runs once per job: Qwen-Image leaves the graphics card, the network loads once, and every prop's
paintings are enlarged.

- If a prop can't be improved, it keeps its result as painted and the job says why.
- A result made with detail has a switch on its **Detail** row that shows it with or without.

For a chosen prop with an Omni-Texture, **Upscale its original** or **Detail its original** (next to *OmniTex it
again*, or next to *OmniTex it* for one not painted yet, by the Detail you picked) leaves Qwen-Image out: the texture the 3D stage gave the model is made finer and put
back on. It replaces the prop's Omni-Texture.

## Reviewing the result

- The switch at the viewport's top right shows the **Omni-Texture** result or the **Original** 3D model. (A result
  you only painted yourself is called **Painted**.)
- On the right, under **Painted views**, are the pictures that went onto the model:
  - **Hover** one to see only that view's share on the model.
  - **Click** one to hide it from the model or show it again (the eye in its middle shows which). The painted views
    hide and show together; a repaint is on its own.
  - **×** takes it off the model. The **×** beside the heading takes the whole Omni-Texture off. Ctrl+Z brings it
    back.
  - **Alt + click** shows exactly what Qwen-Image was given and what it answered.
- **Edge fade**: under a repaint's pictures, this slider sets how far its edge fades into what's around it. It
  updates without running Qwen-Image again.

## Fixing parts by hand

The bottom-right corner of the viewport holds painting tools (see
[Viewer and Shortcuts](Viewer-and-Shortcuts#painting-tools)):

- **Marker** and **Clone stamp**: paint directly onto the map the view shows: base colour, roughness, metallic, AO,
  normal or emissive. Your hand paint on the colour is kept as a layer over later repaints.
  Painted in two windows at the same time, both paintings are kept. Where both painted the same spot, the later save
  counts, **Ctrl+Z** included: taking back a stroke there also takes what the other window painted over it.
- **Mask marker**: paint magenta over what came out wrong. The side panel's button becomes **Render Masked**, with an
  optional **Explain** field for your own words.
  - Qwen-Image repaints just the masked surface, as the viewport's camera sees it, and the result becomes a new step.
  - While the marker is up, only the square that is sent stays uncovered.
  - The **×** beside the marker discards the mask.

  <details><summary>No Facets and Inverse perspective</summary>

  - **No Facets** (left of *Render Masked*) blurs the depth map Qwen-Image sees until the model's flat faces disappear
    from it.
  - **Inverse perspective** (the lens button under the mask marker) bends the view around the model so surfaces that
    turn away from the camera (a face's cheeks) can be seen, masked and repainted. A slider sets how far.

  </details>

Ctrl+Z / Ctrl+Y walk back and forth through strokes, repaints and removed pictures, each as its own step.

These tools work on **any** prop's 3D model, chosen or not.

- The first tool you pick makes a copy of the model the first step of a result of its own.
- If that prop is painted by a job later, your work stays on top of the job's views.
- After a new 3D model, you start again on that model.

## What the later stages use

- **Retopo** always reads the 3D model's **shape**. Omni-Texture doesn't change it. It paints only the base colour; the
  other maps stay as they were, with whatever you painted on them.
- **Projection** bakes the result, as shown, while the prop is chosen and has a fresh Omni-Texture. A result you only
  painted or repainted yourself is used whether the prop is chosen or not. Otherwise it bakes the 3D model's own
  texture.
- [Export all](Stage-5-Projection-and-Export#export-all) saves the same model as the prop's high poly.
- A new 3D model makes the prop's Omni-Texture out of date.

## Faster repaints

**Faster image generation**, under Global Render Settings, uses int8 matrix maths for Qwen-Image's Omni-Texture
repaints. Repaints take about 20 to 40% less time, and small details can come out differently. It's set for every
project, asks before it changes, and restarts Qwen-Image if it is running.

## The Omni-Texture test (for development)

*Settings → Omni-Texture test* loads a 3D model straight from a file and Omni-Textures it without going through Images
and 3D, using the number of cameras and the words you set there. The model becomes a new prop of the open project.
