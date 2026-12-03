# Getting Started

This page explains how the page is laid out and walks through a first batch of assets. For the details of each
stage, see its own page.

## Projects and props

- A **project** is a set of assets you work on together, for example "Dungeon props". It lives in
  `projects/<name>/`.
- A **prop** is one asset in a project, for example "Wooden barrel". Each prop goes through the stages on its own,
  but the stages run for **all props at once**.

**Everything saves as it happens. There is no Save button.** A new project starts out *Untitled*. Use the project menu
in the header (the folder icon and the project's name) to:

- **Save as**: give an untitled project a name
- **Rename**: rename the project (its export folder is renamed too)
- **New project**, or open a **recent project**
- open the project's folder in your file manager

Spellcast3D reopens the last project you had open.

## The page layout

```
┌────────────────────────────────────────────────────────────────────────┐
│ Logo  [Project ▾]              install progress          ⚙ Settings  │  header
├────────────────┬───────────────────────────────────────────────────────┤
│ ↑ previous     │                                                       │
│ stage heading  │                                                       │
│                │                 workbench                             │
│ props list     │    (the selected prop in the current stage: picture   │
│  ▢ Barrel  ✓   │     or 3D viewer, settings, buttons)                  │
│  ▢ Chest   ◷   │                                                       │
│  +             │                                                       │
│                │                                                       │
│ stage button   │                                                       │
│ status line    │                                                       │
│ [Next stage ↓] │                                                       │
└────────────────┴───────────────────────────────────────────────────────┘
```

- **Props column (left).** One tile per prop. The tile's overlay shows the prop's state in the stage on screen:
  - ✓ done
  - clock: queued
  - orange bar with a pulse: being made
  - bar standing still: waiting for its next step
  - red **!**: failed (hover it to see why)
  - amber dot: made from older input, so it's out of date
  - hollow dot: ready to review
  - dimmed: not reachable yet

  Click a tile to select the prop. Click the pencil, or double-click the name, to rename it. The bin deletes it,
  and Ctrl+Z brings it back. A prop made from several views shows a small fanned deck; hover it to see the views.
- **Workbench (right).** The selected prop in the current stage.
- **Call to action (bottom left).** The big warm button, for example **Generate 3D ↓**, goes down to the next
  stage and queues that stage's work for every prop. If it can't act yet, pressing it shakes it and a popover
  explains why.
- **↑ previous stage (top left).** Goes back up a stage.
- **Status line.** Above the call to action. It says what Spellcast3D is doing right now (loading a tool,
  installing, working) and for how long.

Moving between stages swipes the whole page up or down. You can switch to cross-fades in
*Settings → Advanced → Animations*.

## The six stages

| # | Stage | Required? | Result per prop |
|---|---|---|---|
| 1 | [Images](Stage-1-Images) | yes | a chosen picture, optionally sliced into front / back / left / right views |
| 2 | [3D](Stage-2-3D) | yes | a textured high-poly GLB |
| 3 | [Omni-Texture](Stage-3-Omni-Texture) | optional | a repainted, sharper colour texture on a copy of the 3D model |
| 4 | [Retopo](Stage-4-Retopo) | yes | up to three clean low-poly meshes with UVs, one of them picked |
| 5 | [Projection](Stage-5-Projection-and-Export) | yes | the baked low poly: GLB + FBX + OBJ with PBR maps |
| 6 | [Export All](Stage-5-Projection-and-Export#export-all) | — | every prop's best result saved into `exports/`, placed on the floor |

Each stage's result remembers what it was made from. If you change an earlier stage (pick another picture, make the
3D model again), the later results are marked **out of date** (the amber dot), and the next run of that stage
redoes only those props.

## Your first batch

1. **Images.** The first, empty prop (the *draft*) offers three big cards:
   - **Use Existing Images**: import renders, photos or concept art as they are
   - **Render Images**: generate pictures from your words, with up to 10 example pictures, or from your own sketch
   - **Import folder (multiple prop images)**: makes one prop per picture, reading the sides from the file names
   
   Make or import a picture. The draft becomes a real prop as soon as it has its first picture. Press
   **+ New prop** for the next one. Repeat for every asset you want in this batch.
2. Press **Generate 3D ↓** to go to the 3D stage. Its tool starts loading as you arrive. There, press
   **Generate 3D** in the viewport's lower-left corner. Every prop's picture goes to Pixal3D in one batch.
3. Press **Omni-Texture ↓**. *Optional:* tick the box beside each prop whose texture should be repainted, then
   press **Omni-Texture the chosen**. Props you don't tick keep the texture Pixal3D gave them.
4. Press **Retopo ↓**, then **Retopo All** in the viewport's lower-left corner. Each prop gets its clean meshes.
   Pick one per prop if you asked for several sizes.
5. Press **Project textures ↓**. The textures are baked onto the picked clean meshes.
6. Press **Export all**. Every prop's best result goes into `exports/<project>/<prop>/`, and your file manager opens
   there.

Then drag the files into your game engine.

> The big button only does the work named on it. Arriving at **3D**, **Omni-Texture** or **Retopo** starts
> nothing: each has its own button for that (**Generate 3D**, **Omni-Texture the chosen**, **Retopo All**).
> Going down to Retopo does make any 3D models that are still missing, and **Project textures** bakes every prop
> that lacks a fresh bake.

## How the work runs

- **One job queue.** Jobs run one at a time, first in, first out. A job runs one stage for a list of props with one
  tool, so each tool loads once per job.
- **Tools start and stop by themselves.** By default only one AI tool holds the graphics card at a time. Starting
  one stops the one before it and frees its video memory. While one stage finishes, the next stage's tool is
  started early, so it's ready when you get there.
- **Cancelling.** A running job can be cancelled. The prop being worked on may take a moment to stop.
- **Deleting a prop while it's being worked on** cancels it for that prop. Ctrl+Z still brings the prop back.

If something seems stuck, open *Settings → Debugging*. It shows each tool's state, a Start / Stop button, its live
log and the video memory in use. See [Troubleshooting](Troubleshooting).

## Next

- [Viewer and Shortcuts](Viewer-and-Shortcuts) for 3D navigation, painting and keyboard shortcuts
- [Configuration](Configuration) for the image generator, model sizes, GPU sharing and ports
