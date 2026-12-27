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
  - Both save what you changed a moment ago first. If something cannot be saved, nothing is renamed and a message says
    so. Your mask and Ctrl+Z stay as they are.
- **New project**, or open a **recent project**
- open the project's folder in your file manager

Spellcast3D reopens the last project you had open.

## The page layout

```
┌────────────────────────────────────────────────────────────────────────┐
│ Logo [Project ▾]  Images ─ 3D ─ … ─ Export   install progress  ⚙     │  header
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
  - red **!**: failed (hover it to see why). The reason is still there after a reload of the page or a look into
    another project, until a newer result or job replaces it. It is gone once Spellcast3D is closed.
  - amber ✓: skipped (no clean mesh sizes given, so Retopo and Projection leave it out)
  - amber dot: made from older input, so it's out of date
  - hollow dot: ready to review
  - dimmed: not reachable yet

  Click a tile to select the prop. Click the pencil, or double-click the name, to rename it
  (a name another prop has [gets a number](Stage-1-Images#prop-names)). The copy
  button duplicates it: its pictures, model, settings and results become a new prop right after it ("Barrel 2"),
  independent of the first and taking as much disk space again. The bin deletes it, and Ctrl+Z, in the same stage,
  brings it back. A prop made from several views shows a small fanned deck; hover it
  to see the views.

  **4 need a look**, over the tiles, counts the props of the stage on screen that failed, are out of date, are worth a
  check (the yellow triangle) or wait for your pick. Props that are not made yet, queued or being made don't count.
  **Next** or the **N** key selects the next one after the selected prop, round to the top again. The line is gone when
  there are none.

  <a id="looks-fine"></a>**Looks fine.** Looked at a result with a yellow triangle and it is good? Press **Looks fine**
  beside the warning, in the panel on the right. The prop is no longer counted, its tile shows the green check, **Next**
  skips it and the Export page no longer lists that doubt. **Show again** takes it back. The tick is for that result:
  making it again, importing another or picking another clean mesh ends it, and a new doubt is marked as usual. Failed
  and out-of-date results, and props waiting for your pick, can't be ticked off.
- **Workbench (right).** The selected prop in the current stage.
- **Call to action (bottom left).** The big warm button, for example **Generate 3D ↓**, goes down to the next
  stage.
  - **Project textures ↓** and **Export all** also do that stage's work for every prop.
  - **Retopo ↓** first makes any missing 3D models.

  <details><summary>When a stage holds the props back</summary>

  If a stage holds the props back, pressing the button shakes it and a popover explains why:

  - 3D, until every prop that can have a 3D model has one
  - 3D-Refine, while models are being made
  - Retopo, until every prop has its clean mesh picked

  A click on a later stage in the header stops at such a stage too.

  **Going on without some props.** One failed prop doesn't have to stop the others. When 3D or Retopo waits only for
  props without a result, and nothing is being made there, both ask instead: *"Lantern has no 3D model yet. Go on with
  the other 28?"* **Go on** leaves those props behind: nothing more is made for them on the way down, and you can come
  back to them at any time. **Stay here** changes nothing and keeps you in the stage you are in. You are not asked about
  the same props again until you open a project or reload the page. One more prop that is not ready asks again.

  </details>

- **Stage's own button.** It does the stage's work for every prop at once: in the viewport's lower-left corner
  (**Generate All 3D**, **Retopo All**, …) or, in Projection, above the call to action (**Bake 3 props**). Once it
  has done its work, the buttons for just one prop show too. In 3D, 3D-Refine, Omni-Texture and Retopo, a prop
  that has a result there already has its button from the start. With
  *Settings → Advanced → Always show the buttons for one prop* on, every stage shows them right away (in Omni-Texture
  for a prop whose tile says **Include**).
- **↑ previous stage (top left).** Goes back up a stage.
- **Status line.** Above the call to action. It says what Spellcast3D is doing right now (loading a tool,
  installing, working) and for how long.
- **Stages (header).** Click a stage to go there. Under a hovered 3D-Refine, Omni-Texture, Retopo, Projection or
  All Pivots is a **Skip** button: the call to action and **↑** then pass over that stage, in every project.

Moving between stages swipes the whole page up or down. You can switch to cross-fades in
*Settings → Advanced → Animations*.

## The stages

| # | Stage | Required? | Result per prop |
|---|---|---|---|
| 1 | [Images](Stage-1-Images) | yes | a chosen picture, optionally sliced into front / back / left / right views |
| 2 | [3D](Stage-2-3D) | yes | a textured high-poly GLB |
| 3 | [3D-Refine](3D-Refine) | optional | a cleaner, crisper 3D model; the original is kept |
| 4 | [Omni-Texture](Stage-3-Omni-Texture) | optional | a repainted, sharper colour texture on a copy of the 3D model |
| 5 | [Retopo](Stage-4-Retopo) | optional | up to three clean low-poly meshes with UVs, one of them picked |
| 6 | [Projection](Stage-5-Projection-and-Export) | optional | the baked low poly: GLB + FBX + OBJ with PBR maps |
| 7 | [All Pivots](All-Pivots) | optional | where the model stands in its saved files |
| 8 | [Export](Stage-5-Projection-and-Export#export-all) | — | every prop's low poly and high poly saved into `exports/` (the high poly [can be left out](Stage-5-Projection-and-Export#without-the-high-poly)) |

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
   **Generate All 3D** in the viewport's lower-left corner. Every prop's picture goes to Pixal3D in one batch.
3. Press **3D-Refine ↓**. *Optional:* on the tile of each model you want cleaner and crisper, pick **1024** or
   **1536** instead of **Skip**, then press **3D-Refine the chosen**. The first time, Spellcast3D asks before it
   downloads the refiner's models.
4. Press **Omni-Texture ↓**. *Optional:* pick **Include** on the tile of each prop whose texture should be repainted,
   then press **Omni-Texture the chosen**. The others keep their own texture.
5. Press **Retopo ↓**, then **Retopo All** in the viewport's lower-left corner. Each prop gets its clean meshes.
   Pick one per prop if you asked for several sizes.
6. Press **Project textures ↓**. The textures are baked onto the picked clean meshes.
7. Press **All Pivots ↓**. *Optional:* press **Stand all props on the floor**, or move and turn each model, as its
   saved files will have it.
8. Press **Export all**. Every prop's low poly (`L_` files) and high poly (`H_` files) go into
   `exports/<project>/<prop>/`, and your file manager opens there.

To have steps 2, 5 and 6 done while you are away, use [Night run…](Stage-2-3D#night-run) on the 3D stage.

Then drag the files into your game engine.

> The big button only does the work named on it.
>
> - Arriving at **3D**, **3D-Refine**, **Omni-Texture** or **Retopo**
>   starts nothing: each has its own button for that (**Generate All 3D**, **3D-Refine the chosen**,
>   **Omni-Texture the chosen**, **Retopo All**).
> - Going down to Retopo does make any 3D models that are still missing, and **Project textures** bakes every prop
>   that lacks a fresh bake.

## How the work runs

- **One job queue.** Jobs run one at a time, first in, first out. A job runs one stage for a list of props with one
  tool, so each tool loads once per job.
- **Tools start and stop by themselves.** By default only one AI tool holds the graphics card at a time. Starting
  one stops the one before it and frees its video memory. A stage's tool usually starts loading as you arrive
  there, so it's ready sooner.
- **Cancelling.** Press **Stop** by the progress of a running job. Stopping a batch of several props asks first;
  finished props keep their results. Instant Meshes can't stop in the middle of a mesh: it finishes and saves that
  one first, and says so. If the job is part of a [night run](Stage-2-3D#night-run), you can stop the whole run.
- **Sleep.** While a job is at work, or waits for a tool that is being installed, Windows doesn't put the PC to sleep by
  itself (*Settings → Advanced → Keep this PC awake while jobs run*). A sleep you choose yourself, a closed
  laptop lid and a restart by Windows Update still happen.
- **Deleting a prop while it's being worked on** cancels it for that prop. Ctrl+Z still brings the prop back.

If something seems stuck, open *Settings → Debugging*. It shows each tool's state, a Start / Stop button, its live
log and the video memory in use. See [Troubleshooting](Troubleshooting).

## Next

- [Viewer and Shortcuts](Viewer-and-Shortcuts) for 3D navigation, painting and keyboard shortcuts
- [Configuration](Configuration) for the image generator, model sizes, GPU sharing and ports
