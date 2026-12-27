# Viewer and Shortcuts

## 3D navigation

Every 3D viewport (3D, 3D-Refine, Omni-Texture, Retopo, Projection, All Pivots, Export All) uses the same navigation
as Instant Meshes' viewer in Retopo, so you only learn it once.

| Action | Mouse |
|---|---|
| **Orbit** | left drag, or middle drag |
| **Pan** | right drag, or Shift + left drag |
| **Zoom** | mouse wheel, Ctrl + left drag, or Alt + right drag |
| **Frame the model** | **F** |

While a brush is active, the left button paints or sculpts. **Alt + left drag**, the middle button and the right button
still move the camera.

## The map bar

Under each 3D viewer, on the right:

- **None**: the bare shape in plain grey
- **All**: the lit render with every map, with lights going round the model (two still ones on All Pivots and Export
  All)
- one button per texture map (**Base colour**, **Normal**, **Roughness**, **Metallic**, **AO**, **Opacity**, …),
  showing that map's own pixels on the model, unlit, exactly as the file stores them
- **Wireframe** (where offered): the triangle edges, or a clean mesh's polygon edges, over whichever view is on

Retopo has only the **Wireframe** button.

## Painting tools

On the Omni-Texture and Projection viewports, the painting tools sit in the bottom-right corner:

| Tool | What it does |
|---|---|
| **Orbit** | no brush: the left button orbits again |
| **Clone stamp** | copies the texture from an offset source (**Ctrl + click** sets where to copy from) |
| **Marker** | paints any colour (the rainbow circle opens the palette). **Alt + click** (no drag) picks what is under the pointer. |
| **Mask marker** | Omni-Texture only: paints magenta over what should be repainted (see [Omni-Texture](Stage-3-Omni-Texture#fixing-parts-by-hand)) |

- The marker and the clone stamp paint the map the view shows: **Base colour**, **Roughness**, **Metallic**, **AO**,
  **Normal** or **Emissive**. On roughness, metallic and AO the marker paints grey; on the normal map it paints a
  normal (flat until you pick another). *None*, *Opacity* and *Height* can't be painted.
- Picking a tool in the lit *All* view switches to *Base colour*.
- The brush-size slider sits on the glass, or use **Shift + move sideways** over the model.
- The **P** button: pen pressure sizes the brush. The **F** button: pen pressure sets the opacity.
- The **×** beside the mask marker discards the mask.
- Paint lands only on surfaces that face the camera and are visible.
- Strokes are saved into the model's files a moment after each change.
- On a bake, **Save this map** and **Use my edited map…** at the end of the map bar take a map to another program and
  back (see [Projection](Stage-5-Projection-and-Export#editing-a-map-in-another-program)).

## Shaping and light tools

On the 3D and 3D-Refine viewports, the bottom-right corner holds these tools:

| Tool | What it does |
|---|---|
| **Orbit** | no brush: the left button orbits again |
| **Light** | drag over the model to turn the light round it (double-click the button: the light as it was) |
| **Smooth** | rounds off flat facets and steps |
| **Sharpen** | makes a soft edge crisp |

- **Ctrl + move** (no button pressed) turns the light with any of these tools.
- The brushes have **Size** and **Strength** sliders; **Shift + move sideways** also sizes them.
- The brushes change the model's shape, saved into its file. **Reset shape** gives back the shape it was made with.

## Keyboard shortcuts

| Keys | Where | What it does |
|---|---|---|
| **↑ / ↓** | anywhere (not while typing) | select the previous / next prop |
| **N** | anywhere (not while typing) | select the next prop that needs a look in this stage (see [the props column](Getting-Started)) |
| **Escape** | anywhere | deselect the prop; put down the active tool; stop slicing; cancel a rename |
| **Ctrl+Z** / **Ctrl+Y** | the stage on screen | undo / redo the newest change *made in this stage*: strokes, removed pictures, deleted props, slices, repaints, placements (Ctrl+Shift+Z also redoes a stroke; Cmd works as Ctrl). On All Pivots, Ctrl+Z also takes back *Stand all props on the floor*; Ctrl+Y doesn't redo that: press the button again |
| **F** | pointer over a 3D view | frame the model |
| **W** / **E** | Retopo, All Pivots | the Move / Rotate handles |
| **Ctrl + click** | clone stamp | set where to copy from |
| **Ctrl + move** | 3D, 3D-Refine | turn the light |
| **Ctrl+V** | Images | use the copied picture: as the prop's picture on the first screen, as an example in *Render Images* |
| **Enter** | Images words field | Render (or **Re-Render Viewport** when a mask is painted). Shift+Enter adds a new line. |
| **Enter** | Render Masked's words field | Render Masked |
| **Alt + click** | a picture tile (Images) or a painted view (Omni-Texture) | show what Qwen-Image was given and what it answered |
| **Shift + drag** | slicer | draw a square slice |
| **Shift + move sideways** | over a picture or a model | resize the marker or brush |
| **Mouse wheel** | Images picture | zoom in about the pointer; zoomed all the way out on a tileable picture, keep turning out to see it tiled |
| **Middle drag** | Images picture | pan the zoomed picture |
| **Enter** / **Space** | a focused prop tile | select it |

Undo is per stage: Ctrl+Z only takes back changes made in the stage on screen, newest first. A prop deleted in the
Retopo stage comes back with Ctrl+Z in Retopo, until the page is reloaded; the project menu's
[Deleted props and disk space…](Project-Files#deleted-props-and-disk-space) brings it back at any time.

## Display options

In *Settings → Advanced*. These are kept in this browser only:

- **Animations**: *Full* (the page swipes between stages) or *Reduced* (short cross-fades, nothing pops or pulses, and
  the lights of *All* hold still).
- **Show tooltips**: the explanations shown when the pointer rests on something. Error messages always show.
- **Faster 3D view: no anti-aliasing**: slightly jagged edges, but about a third less work for the graphics chip that
  draws the page. Useful on a high-resolution screen driven by a processor's built-in graphics.
- **Tell me when the queue is finished** (off at first): a system notification when a queue that took a minute or more
  ends, or when a job fails, while you're in another window or tab. Your browser asks for permission once. The page has
  to stay open, and the notification can come a little late when its tab is in the background. Browsers only allow
  notifications at the usual `http://127.0.0.1` address or over https.

Whether that is on or off, the tab's title shows how far the jobs of all your projects are, and then a ✓ or ⚠ until you
come back.
