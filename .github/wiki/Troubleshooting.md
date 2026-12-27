# Troubleshooting

## First steps

1. **Read the black console window.** It says what happened, in plain words. Then start again: finished downloads
   are kept, and only what's unfinished is redone.
2. **Read the logs** in `code/logs`:
   - `install.log`: installing and updating
   - `hub.log`: the hub (the page's server)
   - `<tool>.log`: each tool, e.g. `pixal3d.log`, `qwen.log`, `triflow.log`
   - `multiview-download.log` and the other `*-download.log` files (`hi3d-download.log`, `direct3d-download.log`, …):
     model downloads
   
   You can follow any of them live in *Settings → Debugging*, or via **Details** on the status line or the install
   card.
3. **If nothing helps, delete `code/venvs` and start again.** Every tool's environment is rebuilt. Your projects and
   AI models are kept, and so are the installer's big downloads if you keep `code/venvs/downloads`.

## Common problems

### The browser doesn't open

Open Chrome or Edge and go to **http://127.0.0.1:7770**. If port 7770 was busy, the console says which port is used
instead.

### "Spellcast3D is already running in another window"

Only one hub runs at a time. Use the existing window or tab, or close it first.

### "Spellcast3D cannot run from inside the zip"

Right-click the zip, choose *Extract All…*, then start `run-browser\run-spellcast3d.bat` in the extracted folder.

### "Spellcast3D's page could not start"

The page says why. Close Spellcast3D (its black window), start it again and reload the page with **Ctrl+F5**. If it
stays like this, send a screenshot of the page to the Discord.

### Installation fails, or paths are too long

- Unzip to a short path with only English letters, such as `C:\spellcast3d`. Not the Desktop or Downloads.
- Avoid `&`, `%` and `!` in the folder's path.
- Make sure the drive has about 103 GB free. The installer checks this first.
- Windows: the installer checks for the Visual C++ runtime; Linux: glibc 2.35+ and the system libraries the tools
  load. The console names what's missing.

### "This computer refused the security certificate"

Nothing could be downloaded from that site, though your internet connection works.

- Mostly a program that inspects secure connections is in the way: an antivirus's web or HTTPS scanning, a company
  proxy or a VPN. Pause it, or try another network.
- A wrong date on the computer does the same.

Then start Spellcast3D again; finished downloads are kept.

### Calibration seems stuck / 3D jobs wait

At the first install, the installer measures the graphics card for Pixal3D. Close heavy programs, **click in the
console window and press Enter**. 3D jobs wait until it's done. To measure again later, use *Measure the graphics card
again* in *Settings → Debugging*.

### A job waits with "installing"

The tool is still being installed in the background. The header's install pill shows progress. The job starts
by itself once the tool is ready. Jobs for other tools run meanwhile. The PC does not go to sleep by itself while a job
waits like this. If the installation fails, the job ends with an error and the PC may sleep again.

### Out of video memory

- Keep *Settings → Advanced → Share the GPU* **on**, unless you have 24 GB of video memory or more.
- Close games, Blender and other GPU-heavy programs.
- Use a smaller `quality` and `text_encoder` in [`spellcast3d-config.ini`](Configuration#model-size-quality)
  (`Q3_K_M` suits 6 GB cards).
- Pick *Standard 1K* instead of *High 1.5K* in the 3D stage, and *1024* instead of *1536* in 3D-Refine.
- *Settings → Debugging* shows the video memory in use.

### A tool crashes or stops answering

Spellcast3D starts the tool again and tries the prop it was on once more. If that works, you get a note saying so.

- If the tool fails on the same prop twice, the prop is marked failed, with the cause and what may help, and the job
  goes on with the others.
- A tool that stops 3 times in a row without making anything is not started again in that job.

On Windows, Pixal3D, Qwen-Image or Instant Meshes that shows no sign of work for 90 seconds while Spellcast3D waits
for it is stopped and treated the same way. A dump of what it was doing goes into `code/logs/dumps`. The silence of
TriFlow, LATO.2 and Forge Neo is only noted in the log.

### A tool seems stuck

*Settings → Debugging* shows each tool's state with **Stop** / **Start** and its live log.

### There's no button for just this prop

In 3D, 3D-Refine, Omni-Texture and Retopo, a prop that has a result in the stage has its own button there right away,
such as *Make 3D again*. For a prop without one, buttons such as *Make 3D model* show once the stage's own button for all
props has done its work since you opened the project. A run you stopped doesn't count. Press that button first.

To try one prop before you start them all, turn on *Settings → Advanced → Always show the buttons for one prop*. It is
off at first, because props made one at a time load the AI models again each time.

In Omni-Texture the prop's tile must also say **Include**. A prop not painted yet then has **OmniTex it** in its panel
while the switch above is on. *Bake textures* waits for the button for all props too, unless the switch is on.

### 3D-Refine or Hi3D is waiting for a download

Hi3D's and Direct3D-V3's AI models are downloads of their own. The panel shows how far they are. If one stopped, it
shows why, with **Try again**. Details are in `code/logs/hi3d-download.log` or `direct3d-download.log`.

### My 3D model was made from the front view only

The prop has several views, but Pixal3D's multi-view models (22 GB) aren't downloaded. Start the download from the 3D
stage. Afterwards, **Generate All 3D** remakes those props from all their views.

### Images or Omni-Texture say there's no image generator

`spellcast3d-config.ini` has a mistake (two backend lines on, none, or an unknown one). The page names the line.
Fix it, save, and restart. Omni-Texture also needs `backend = qwen`.

### The update refuses: "a file it changes was edited"

You edited a file inside the Spellcast3D folder that the update also changes. Git names it. Undo the edit or move
the file away, then run the update again. See [Updating](Updating).

### My project file was damaged (power cut, crash)

Every save writes `project.json` safely to disk and keeps the previous version as `project.json.bak`. If
`project.json` can't be read, Spellcast3D falls back to the backup, and the damaged file is kept as
`project.json.broken`.

### A backup can't be made or opened

- **No file window appears:** look behind the browser. On a computer without a desktop, or from another computer, unpack
  the zip into the `projects` folder yourself, then reload the page.
- **"This zip is packed in a way Spellcast3D cannot read":** Windows does so with files over 2 GB when you zip a folder
  yourself. Unpack it into `projects` by hand.
- **"…holds something no backup of Spellcast3D has":** the zip was changed, or made by something else. Don't open it
  unless you know where it comes from.
- **"A part of this project is a link to another place":** put the real files where the link is, then try again.
- **"…with the file name … could not be opened again":** Windows can't have a file with that name, or its path is too
  long. Rename the file in the project's folder.
- **"There is not enough disk space":** a backup can take as much space as the project itself.

### Files are missing in my game folder

The Export page says why. `exports` has all of them.

- **"…not what Spellcast3D last put there":** you changed the file there, or it came from somewhere else. Press
  **Replace them…** if you don't need it.
- **"…open in another program or write-protected":** close it in the engine, or check it out in Perforce, then export
  again.
- **"The game folder is not there now":** connect the drive, or choose the folder again.
- **"Spellcast3D may not write into that folder":** on Windows, *Controlled folder access* may block it. Allow
  Spellcast3D's `python.exe` there, or pick another folder.
- **"…leads to another place now":** a folder on the way became a link. Choose it again.

### The 3D view is slow in the browser

Turn on *Settings → Advanced → Faster 3D view: no anti-aliasing*. This helps most on high-resolution screens driven by a
processor's built-in graphics.

## Reporting a problem

Ask on the [Discord](https://discord.gg/yg4dABJpyZ). Include:

- what you did and what the console said
- `code/logs/install.log` and the relevant tool log
- your graphics card, driver version, and Windows or Linux version

For a detailed install log, run the installer with `--verbose`, or set `SPELLCAST_VERBOSE_INSTALL=1` for the
background installer.
