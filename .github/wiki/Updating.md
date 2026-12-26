# Updating

A release copy of Spellcast3D is a git checkout, so it can update itself in place and reinstall only what changed.

## How to update

1. **Close Spellcast3D**: close its black console window, or press Ctrl+C in it.
2. Run `tools\update.bat`. On Linux, run `tools/update.sh`.
3. Start Spellcast3D again with `run-browser\run-spellcast3d.bat` (`.sh`).

**Kept:** your `projects`, `exports`, the `models` folder, `spellcast3d-config.ini`, your prompt library and your
settings.

## What the update does

The update downloads the newest version and reinstalls only the components that changed. It **refuses to overwrite a
file you edited** inside the Spellcast3D folder.

<details><summary>Step by step</summary>

1. Checks that neither Spellcast3D nor an installer is running. If one is, it stops and changes nothing.
2. Downloads only the newest commit (`git fetch --depth 1`) and moves to it with `git reset --keep`.
   - That works even if the published history was rewritten, but it **refuses to overwrite a file you edited** inside
     the Spellcast3D folder.
   - Git names the file. Undo the edit or move the file away, and run the update again.
   - Commits you made in this folder leave the branch. The version from before the update is kept in git as
     `refs/spellcast/before-update/<commit>`; the update names it when it is done.
3. Updates the tools (git submodules, shallow) to their pinned commits. A tool your copy doesn't have yet is
   cloned from its pinned line only, not from its repository's default branch. TriFlow is checked out
   byte-for-byte (see [Licences](Licences)). If only TriFlow fails, the other tools are still updated.
4. Runs the installer, which reinstalls only the components whose fingerprint changed: requirements, wheels, the
   tool's commit, pins.

</details>

If the download fails, nothing is changed. Check your connection and try again.

An update can bring new AI models. Hi3D's (11.4 GB), if they are missing, download by themselves at the next start,
once the installer is through. Direct3D-V3's are downloaded the first time you pick or use it. See
[Models and Disk Space](Models-and-Disk-Space).

## A copy without git

If your copy wasn't downloaded with git (no `.git` folder), it can't update itself:

1. Download the zip of the [newest release](https://github.com/speedyrulz/Spellcast3d/releases/latest) and unpack it into a **new** folder.
2. Move your `projects` folder into the new one.
3. To avoid downloading the AI models again, move the `models` folder over too, and `code/forge/models` if you put
   image models there.
4. If you changed `spellcast3d-config.ini`, copy it over as well.

## Updating at startup

Every start also runs the installer in the background. If a component changed, for example after a manual
`git pull`, it's reinstalled while the page is open. Jobs for that tool wait until it's ready.
