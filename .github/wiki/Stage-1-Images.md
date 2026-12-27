# Stage 1: Images

Every prop starts as a picture. The Images workbench is where you make, import, choose and slice that picture.

## Three ways to start a prop

An empty prop (the *draft*) offers three big cards. The one you pick moves to the top right and becomes the mode
switch.

| Card | What it does |
|---|---|
| **Use Existing Images** | Use renders, photos or concept art as they are. |
| **Render Images** | Generate pictures from your words, guided by up to 10 example pictures (Qwen-Image / FLUX.3) or one (Forge Neo), or from your own sketch. |
| **Import folder (multiple prop images)** | Pick a folder. Spellcast3D makes one prop per object in it, reading the sides from the file names (below). |

The draft becomes a real prop, at the end of the list, as soon as it has its first picture. Press **+ New prop**
(under the last prop) for the next one.

## Use Existing Images

The Import tab has two areas:

- **Single view**: drop a picture or press **Paste**. It becomes the prop's chosen picture, and the 3D model is
  made from it alone.
- **Multi-view**: four optional slots, **Front**, **Back**, **← Left** and **Right →**, each with its own
  **Paste**. The object faces left in the Left view and right in the Right view. Filled slots become the prop's
  views, and Pixal3D makes **one** model from all of them (see [3D](Stage-2-3D#multi-view)).

PNG, JPG and WebP are accepted, up to 16 pictures per import.

### Importing a folder: file naming

The prop and the side are read from each file name. A side word (`front`, `back` or `rear`, `left`, `right`) at
the start or end of the name, after a `_`, `-`, space or `.`, gives the side. The rest of the name is the prop.

| Files | Props made |
|---|---|
| `knight_front.png`, `knight_back.png` | **Knight**, with a front and a back view |
| `dragon_front.png`, `dragon-left.png` | **Dragon**, with a front and a left view |
| `Front_Ork.png`, `ork back.jpg` | **Ork**, with a front and a back view |
| `knight/front.png` | **Knight**: a file named only after a side takes its folder's name |
| `barrel.png` | **Barrel**, a single picture |

Subfolders are read too. When two files claim the same prop and side, the second becomes a prop of its own. One
folder import makes at most 60 props. You can also drop many pictures onto the cards, and the same naming rules
apply. If pictures dropped there cannot be imported, the message says which. The empty prop made for them is taken
away again. If that is not possible, for example because Spellcast3D stopped answering, the message says that it is left
in the list.

## Render Images

Type what you want in the words field and press **Render From Scratch** (it uses your words and any example
pictures). While Qwen-Image draws, a rough preview replaces the picture after every step.

### Models

Pick one per prop under **Model**:

| Model | Steps | Speed (1024², RTX 3060) | Notes |
|---|---|---|---|
| **Qwen-Image 2.1 Turbo** | 8 | ~15 s | Default. Installed at the first start. |
| **Qwen-Image 2.1 Full** | 25 (adjustable) | ~31 s | Sometimes finer detail. A 4.2 GB download, on request. |
| **FLUX.3 Klein** | 16 | ~30 s | Follows *long, descriptive* prompts best. No transparent background. A 6.8 GB download, on request. Shows a *Kommunity licence* chip (see [Licences](Licences)). |

The Full model and FLUX.3 Klein download when you press their button. The models folder opens, and the download's
progress shows until you can pick the model.

### Settings

**Shape**, **Variations**, **Steps**, **Seed**, **Transparent** and **Tileable** are under **More**.

| Setting | What it does |
|---|---|
| **Shape** | Square (1024 × 1024), Portrait (832 × 1216) or Landscape (1216 × 832) |
| **Resolution** | 0.7K, 1K, 1.5K or 2K: the shape's sides times 0.75, 1, 1.5 or 2 |
| **Variations** | how many pictures one press makes: 1 to 4 |
| **Seed** | empty for random. A picture's seed is kept, so you can make it again. |
| **Transparent** | the picture gets its own alpha channel, so the 3D stage needs no background removal (off by default; the 3D stage removes an opaque background itself). Not with FLUX.3. |
| **Tileable** | for 2D textures: the picture repeats without a seam, side by side and above/below (see below). Not with FLUX.3. |
| **Steps** | Full model only. 25 suits most pictures. Qwen's own reference is 40. |
| **Faster drawing** | Full model only: First-Block Cache, about 35% faster with slightly less fine detail. On by default for GTX 10xx cards. |
| **Faster image generation** | int8 matrix maths for Qwen-Image's pictures: about 20–40% less time, but small details can come out differently and some instructions (a four-view sheet) may be ignored. This setting applies to every project, and the tool restarts to apply it. |

Qwen-Image is sampled **without guidance**, so it has no CFG and no negative prompt. Forge Neo has both (see below).

### Example pictures

Add up to **10 example pictures** with the upload button, by paste (Ctrl+V) or by drag and drop. The new pictures
follow their look: the object, its shapes, colours and style. Forge Neo uses the first one only.

### Painting marks over the picture

In the viewport's bottom-right corner are three markers: white, black and any colour.

- Paint over the current picture, or over the empty black canvas, and press **Re-Render Viewport**. The picture is drawn
  again following your marks.
- One button says *no examples*; the other, *with examples*, also sends your example pictures (not with Forge Neo).
- *Shift + moving sideways* resizes the marker. Ctrl+Z / Ctrl+Y undo and redo strokes.

Two more tools sit to the left of the markers (neither is there with Forge Neo): **Select Object** picks one object
out of a picture, and **Smart Mask** redraws one part of it.

<details><summary>Select Object and Smart Mask</summary>

- **Select Object** (the wand, not with Forge Neo): circle one object in a busy picture. A small box asks what it is.
  - A new picture is then rendered with just that object, centred, large, on a grey background, and in its original
    style and orientation.
  - This is handy for pulling several props out of one scene: drag each result onto the props column to make it a prop
    of its own, named after the object.
- **Smart Mask** (the brush): paint over a part of the picture. Your words and **Re-Render Viewport** then say what
  becomes of that part.
  - On a large or tileable picture, a dashed frame shows the part that will be redrawn.
  - While a mask is on the picture, **Render From Scratch** waits. Escape or the wipe button clears the mask.

</details>

### Tileable textures

With **Tileable** on, scroll the mouse wheel **out** past the whole picture to see it repeated among copies of
itself. Tileable pictures are 2D textures, so they aren't sent on to the 3D stage.

<details><summary>Checking the seams and rotating</summary>

- Use **Offset** to slide the picture right and down by tenths of its size (wrapping round), so you can check
  and mask the seams. **Re-Render Viewport** then works from the picture as shown.
- **R** (Rotate) turns the picture a quarter clockwise and keeps it as a new picture of the prop, so you can render
  from it in another direction.

</details>

### Prompt Library

Under the words field, chips hold short, named prompts you reuse. Click a chip to insert its text at the text
cursor.

<details><summary>Editing the library</summary>

- **+prompt** opens the *Prompt Library* panel, where you add, name (10 characters at most), write and show or
  hide prompts.
- A new library starts with **4 views** (asks for a sheet of front, back, left and right), **T 4 views**
  (the same sheet of a character in a T-pose) and **toon**.
- The library is shared by every project. It's stored in `prompt-library.json` in the Spellcast3D folder.

</details>

## The pictures row

All of a prop's pictures, generated and imported, stand in a row under the viewport, oldest first. Click one to
make it the **chosen** picture: that's what the 3D stage uses. Each picture remembers the settings it was made with,
and clicking it brings them back.

- The **×** on a tile removes that picture from the prop. Ctrl+Z brings it back.
- **Alt + click** on a tile shows what Qwen-Image was given for it (words, example pictures, mask) and what it
  answered.
- **Drag a tile out of the row onto the props column** to make that picture a prop of its own.
- Drag sideways or use the mouse wheel to scroll the row.

## Slicing a sheet into views

If a picture shows the object from several sides (a turnaround or character sheet), slice it. Making a whole sheet
into 3D as **one** picture gives a poor model. After a render, a hint reminds you of this.

The slicer's buttons sit above the picture:

- **4 quadrants** or **4 in a row**: cut the whole picture at once, a little inside its edges. The quadrants are
  Front and Back on top, ← Left and Right → under them. The row is Front, Back, ← Left, Right →.
- **Slice into views**: pick a view, then drag a box for it. The next view without a slice is picked for you. Shift
  draws a square.
- The **bin** removes this picture's slices.
- **Save** saves the picture into the project's export folder. **Copy** copies it to the clipboard.

Each slice has a chip with its view's name. Click the chip to change the view or remove the slice.

<details><summary>Moving, resizing and removing slices</summary>

While slicing you can also:

- **Move** a slice: press and drag the square button above its chip.
- **Resize** a slice: press and drag the dot on one of its four corners. The opposite corner stays where it is.
- **Remove** a slice with the button next to its chip.

Escape stops slicing, and Ctrl+Z undoes.

</details>

Mark one slice as **Front**: the 3D model is built facing it. The views are used while the chosen picture is the one
they were sliced from. Choose another picture and it's made into 3D on its own, until it gets slices too.

## Forge Neo

If `spellcast3d-config.ini` picks Forge Neo (see [Configuration](Configuration#image-generator)), the Images stage
uses your own Stable Diffusion models instead. It adds:

- **Model** (your checkpoints, with a refresh button and *Add models…*), **Sampler**, **Scheduler**, **Steps**, **CFG**
- **Avoid**: the negative prompt
- **How closely to follow the example**: a slider, shown once you've added an example picture

Forge Neo has no **Resolution**, **Transparent**, **Tileable** or **Faster image generation**.

Put your checkpoints in `models/checkpoints` (LoRAs, VAEs and text encoders in their own folders). You can also add
folders you already have under *Settings → Advanced → Extra model folders*. See
[Models and Disk Space](Models-and-Disk-Space#forge-neo-image-models).

## Prop names

A prop gets its name from its words: "wooden barrel with iron bands" becomes **Wooden barrel**. Quality tags such as
"masterpiece" or "4k" are ignored. Rename a prop at any time with the pencil next to its name.

Each prop saves its files into a folder of its name, so no two get the same one: a second "Crate" becomes **Crate 2**,
and the page tells you when that changed a name you typed. Capitals make no difference, nor do spaces and underscores.
