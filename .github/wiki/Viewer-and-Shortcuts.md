# Viewer and Shortcuts

## 3D navigation

Every 3D viewport (3D, Omni-Texture, Retopo, Projection, Export All) uses the same navigation as Instant Meshes'
viewer in Retopo, so you only learn it once.

| Action | Mouse |
|---|---|
| **Orbit** | left drag, or middle drag |
| **Pan** | right drag, or Shift + left drag |
| **Zoom** | mouse wheel, Ctrl + left drag, or Alt + right drag |
| **Reset the view** | the reset button in the viewport |

While a painting tool is active, the left button paints. **Alt + left drag**, the middle button and the right button
still move the camera.

## The map bar

Under each 3D viewer, on the right:

- **None**: the bare shape in plain grey
- **All**: the lit render with every map
- one button per texture map (**Base colour**, **Normal**, **Roughness**, **Metallic**, **AO**, **Opacity**, …),
  showing that map's own pixels on the model, unlit, exactly as the file stores them
- **Wireframe** (where offered): the triangle edges, or a clean mesh's polygon edges, over whichever view is on

## Painting tools

On the Omni-Texture and Projection viewports, the painting tools sit in the bottom-right corner:

| Tool | What it does |
|---|---|
| **Orbit** | no brush: the left button orbits again |
| **Clone stamp** | copies the texture from an offset source |
| **Marker** | paints any colour (the rainbow circle opens the palette). **Alt + click** (no drag) picks the colour under the pointer. |
| **Mask marker** | Omni-Texture only: paints magenta over what should be repainted (see [Omni-Texture](Stage-3-Omni-Texture#fixing-parts-by-hand)) |

- The brush-size slider sits on the glass, or use **Shift + move sideways** over the model.
- **P**: pen pressure sizes the brush. **F**: pen pressure sets the opacity.
- The **x** beside a tool wipes what it painted.
- Picking a tool in the lit *All* view switches to *Base colour*, which is what the brushes paint.
- Paint lands only on surfaces that face the camera and are visible.
- Strokes are saved into the model's files a moment after each change.

## Keyboard shortcuts

| Keys | Where | What it does |
|---|---|---|
| **↑ / ↓** | anywhere (not while typing) | select the previous / next prop |
| **Escape** | anywhere | deselect the prop; put down the active tool; stop slicing; cancel a rename |
| **Ctrl+Z** / **Ctrl+Y** | the stage on screen | undo / redo the newest change *made in this stage*: strokes, removed pictures, deleted props, slices, repaints |
| **Ctrl+V** | Images | add the copied picture as an example |
| **Enter** | Images words field | Render (or **Re-Render Viewport** when a mask is painted). Shift+Enter adds a new line. |
| **Enter** | Render Masked's words field | Render Masked |
| **Alt + click** | a picture tile (Images) or a painted view (Omni-Texture) | show what Qwen-Image was given and what it answered |
| **Shift + drag** | slicer | draw a square slice |
| **Shift + move sideways** | over a picture or a model | resize the marker or brush |
| **Mouse wheel** | Images picture | zoom in about the pointer; zoomed all the way out on a tileable picture, keep turning out to see it tiled |
| **Middle drag** | Images picture | pan the zoomed picture |
| **Enter** / **Space** | a focused prop tile | select it |

Undo is per stage: Ctrl+Z only takes back changes made in the stage on screen, newest first. A prop deleted in the
Retopo stage comes back with Ctrl+Z in Retopo.

## Display options

In *Settings → Advanced*. These are kept in this browser only:

- **Animations**: *Full* (the page swipes between stages) or *Reduced* (short cross-fades, nothing pops or pulses).
- **Show tooltips**: the explanations shown when the pointer rests on something. Error messages always show.
- **Faster 3D view: no anti-aliasing**: slightly jagged edges, but about a third less work for the graphics chip that
  draws the page. Useful on a high-resolution screen driven by a processor's built-in graphics.
