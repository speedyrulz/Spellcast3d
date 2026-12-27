"""A prop duplicated (duplicate_prop): its pictures, model, settings and results become a second prop right after it.
The route is in projectroutes.py, the button on the tile in static/js/shell/proplist.js.

The files are really copied, never linked: a brush or the painting writes some of them in place, so a link would let
one prop's change reach the other. That can be a gigabyte, so the store's lock is not held meanwhile, or every other
request would wait for it. The caller keeps the prop's files still instead (projectroutes.py), and what changed its
entry all the same is found afterwards: then there is no copy, rather than one with old and new files mixed.

The copy is made in the project's deleted/, under the name of a leftover (ORPHAN_SUFFIX), and only a whole one is
moved into props/, in one rename. Should the hub be closed halfway, what lies there is never listed as a prop nor
offered for restoring, and the clean-up of space.py takes it.
"""

from __future__ import annotations

import copy
import datetime
import errno
import logging
import os
import re
import shutil
from pathlib import Path
from typing import Any, Callable, Collection

from .exports import CACHE_FOLDER, file_stem, file_stems
from .projects import (DELETED_RECORD, MAX_PROJECT_NAME, MAX_PROP_NAME, ORPHAN_SUFFIX, ProjectError, ProjectStore,
                       _find_prop, now_iso)
from .space import DELETED, _is_link, _long, _rename

log = logging.getLogger(__name__)

NOTHING_YET = "This prop has no picture yet, so there is nothing to duplicate."
CHANGED = "This prop changed while it was copied, so it was not duplicated. Duplicate it again."
LINKED = ("This prop's folder, or the project's \"props\" or \"deleted\" folder, is a link to another place, so "
          "Spellcast3D cannot duplicate the prop.")
# What a tool or the hub was still writing when it was stopped: <name>.tmp, <name>.<number>.tmp.png,
# <name>.tmp<number>.obj, a half-written 3D model with its detail surface, a painting's pixels (server.PAINT_TEMP).
_HALF_WRITTEN = re.compile(r"\.tmp\d*(\.[^.]+)?$|\.partial\.(glb|detail\.npz)$|^\.paint-")
_IMPORTED = "mesh/import_"          # the artist's own files (mesh/import_NNN/): copied whatever they are called
_DISK_FULL = (errno.ENOSPC, getattr(errno, "EDQUOT", errno.ENOSPC))
# The Instant Meshes viewer open on the original, with its guide strokes. It stays the original's: opened for the copy,
# whose model is another file, Instant Meshes would close it and lose them.
_VIEWER = ("session_id", "session_source")


def duplicate_prop(store: ProjectStore, project: str, prop_id: str,
                   check: Callable[[], None] = lambda: None) -> dict[str, Any]:
    """A copy of the prop, right after it in the list -> the new prop. All of it or nothing: when it fails, the project
    is as it was and the files copied so far are removed.

    The caller keeps the project from being renamed, and jobs, brushes and imports from the prop's files, until this
    returns. check() raises when a job of the prop began all the same: asked under the store's lock at the end.
    Blocking, for as long as the copying takes: call it off the event loop."""
    with store._lock:
        data = store._read(project)
        before = _find_prop(data, prop_id)
        new_id = store._new_prop_id(project, data["props"])
    if before["draft"]:
        raise ProjectError(NOTHING_YET, 409)
    root, source = store.project_dir(project), store.prop_dir(project, prop_id)
    if any(map(_is_link, (source, source.parent, root / DELETED))):
        raise ProjectError(LINKED, 409)
    staged = root / DELETED / f"{new_id}_{datetime.datetime.now():%Y%m%d-%H%M%S}{ORPHAN_SUFFIX}"
    try:
        _copy_files(source, staged)
        made = _add(store, project, before, staged, new_id, check)
    except OSError as e:
        log.warning("Could not duplicate the prop %s of %s: %s", prop_id, project, e)
        raise _refused(e) from e
    finally:
        if os.path.lexists(staged):         # (moved into props/ when all went well)
            shutil.rmtree(_long(staged), ignore_errors=True)
    log.info("Duplicated the prop %s of %s as %s", prop_id, project, made["id"])
    return made


def _add(store: ProjectStore, project: str, before: dict[str, Any], staged: Path, new_id: str,
         check: Callable[[], None]) -> dict[str, Any]:
    """The copied files `staged` become a prop of the project, after the original, which was `before` when they were
    copied -> the new prop."""
    with store._lock:
        data = store._read(project)
        prop = _find_prop(data, before["id"], copy_=False)
        if _compared(prop) != _compared(before):
            raise ProjectError(CHANGED, 409)
        check()
        if any(p["id"] == new_id for p in data["props"]) or os.path.lexists(store.prop_dir(project, new_id)):
            new_id = store._new_prop_id(project, data["props"])         # (a prop made meanwhile took it)
        made = copy.deepcopy(before)
        made.update(id=new_id, name=free_name(data["props"], before["name"]), created=now_iso())
        # A small picture the page sent meanwhile: the copy may have the older file, so the page draws its own again.
        made["thumbs"] = {stage: thumb for stage, thumb in made["thumbs"].items() if prop["thumbs"].get(stage) == thumb}
        made["retopo"] = {**_without_viewer(made["retopo"]), "session_id": None}
        folder = store.prop_dir(project, new_id)
        _rename(staged, folder)
        try:
            data["props"].insert(data["props"].index(prop) + 1, made)
            store._write(project, data)
        except BaseException:
            try:
                _rename(folder, staged)
            except OSError:
                shutil.rmtree(_long(folder), ignore_errors=True)
            raise
        return copy.deepcopy(made)


def _without_viewer(retopo: dict[str, Any]) -> dict[str, Any]:
    return {key: value for key, value in retopo.items() if key not in _VIEWER}


def _compared(prop: dict[str, Any]) -> dict[str, Any]:
    """What must be the same before and after the copying: the whole entry, but for what the page changes by itself (the
    small pictures it draws) and the viewer it opens."""
    return {**prop, "thumbs": None, "retopo": _without_viewer(prop["retopo"])}


def name_of_its_own(props: list[dict[str, Any]], prop_id: str, name: str) -> str:
    """The name a prop gets when it is to be called `name`: that, or with the next free number (free_name) where another
    of `props` saves its files into the folder it gives. Props that share a name are numbered by their order
    (exports.file_stems), so a rename or deletion of one would hand its folder to another: here none comes to share
    one. Props that already do keep their names (the Export page's check names them)."""
    folders = {stem.casefold() for other, stem in file_stems(props).items() if other != prop_id}
    if (file_stem(name) or prop_id).casefold() not in folders:
        return name
    return free_name([p for p in props if p["id"] != prop_id], name, folders)


def name_when_back(props: list[dict[str, Any]], prop: dict[str, Any], index: int, folders: Any) -> str:
    """The name of a deleted prop that comes back into `props` at `index`: its own, or a numbered one
    (name_of_its_own) where another prop has its export folder by now.

    In a project from before props got names of their own, a prop that shared its name has another export folder once it
    is gone: the second "Crate" moves from Crate_2 to Crate. Undoing the deletion must put both back, not leave them
    swapped. So the prop keeps a name it shares while that gives it, and every prop that shares it or moves, the folder
    it had then. folders: those of all props as it was deleted ({prop id: folder}, its record's; None: not kept)."""
    name = str(prop["name"])
    numbered = name_of_its_own(props, prop["id"], name)
    if numbered == name or not isinstance(folders, dict):
        return numbered
    now, back = file_stems(props), file_stems([*props[:index], prop, *props[index:]])
    shares = {p["id"] for p in props if file_stem(str(p["name"])).casefold() == file_stem(name).casefold()}
    touched = shares | {i for i, stem in back.items() if stem != now.get(i)}
    return name if all(folders.get(i) == back.get(i) for i in touched) else numbered


def free_name(props: list[dict[str, Any]], name: str, folders: Collection[str] | None = None) -> str:
    """The name of a copy of the prop called `name`: with the first free number after it, "Barrel" -> "Barrel 2",
    "Barrel 2" -> "Barrel 3" (a longer number is part of the name: "Chair 1950" -> "Chair 1950 2").

    Free is a number only while no prop saves its files into the folder that name gives (exports.file_stems). Beside
    two props called "Barrel" the copy is "Barrel 3": as "Barrel 2" it would take the folder Barrel_2 from the second
    one, whose saved files it would then replace. A folder's name ends after MAX_PROJECT_NAME letters, so a longer name
    is cut to keep its number within them. folders: the taken ones, casefolded; None: those of all `props`."""
    numbered = re.fullmatch(r"(.*\S) (\d{1,3})", name, re.DOTALL)
    base, first = (numbered[1], int(numbered[2]) + 1) if numbered else (name, 2)
    names = {str(p["name"]).casefold() for p in props}
    if folders is None:
        folders = {stem.casefold() for stem in file_stems(props).values()}
    longest = min(MAX_PROP_NAME, MAX_PROJECT_NAME)
    # Each prop can hold two of the numbers, by its name and by its folder. ("Prop": should a name's folder not show
    # the number after all.)
    for start in (base, "Prop"):
        for number in range(first, first + 2 * len(props) + 1):
            end = f" {number}"
            made = f"{start[:longest - len(end)].rstrip()}{end}"
            stem = file_stem(made).casefold()
            if made.casefold() not in names and stem and stem not in folders:
                return made
    raise ProjectError("Spellcast3D found no free name like this one. Give the prop another name, then try again.", 409)


# ---- the files ----------------------------------------------------------------------------------------

def _copy_files(source: Path, target: Path) -> None:
    """The prop's files into the new folder `target`: all but the converted files a save keeps (made again when needed)
    and what was left half written. Links and junctions are passed over: what they lead to is not the prop's (the page
    never shows it either: ProjectStore.resolve_file). A file that vanishes meanwhile is passed over too - when it was
    one of the prop's, its entry has changed (_add)."""
    folders, files = _listed(_long(source))
    size = sum(files.values())
    free = shutil.disk_usage(source.parent).free
    if size > free:
        raise ProjectError(f"There is not enough disk space to duplicate this prop: its files take {_size(size)}, and "
                           f"{_size(free)} is free on the disk your projects are on. Free some space, then try again.",
                           507)
    src, dst = _long(source), _long(target)
    for folder in folders:
        os.makedirs(os.path.join(dst, folder))
    for file in files:
        try:
            shutil.copy2(os.path.join(src, file), os.path.join(dst, file))
        except FileNotFoundError:
            if os.path.lexists(os.path.join(src, file)):
                raise


def _listed(source: str) -> tuple[list[str], dict[str, int]]:
    """What of the prop's folder is copied: (its folders, each after the one it is in, {file: its size}), as paths in
    the folder ("" is the folder itself)."""
    folders, files = [""], {}
    for folder in folders:                  # (grows as it goes)
        try:
            entries = list(os.scandir(os.path.join(source, folder)))
        except FileNotFoundError:
            continue
        for entry in entries:
            path = os.path.join(folder, entry.name)
            if _is_link(Path(entry.path)) or _left_out(path.replace(os.sep, "/"), entry.name):
                continue
            try:
                if entry.is_dir(follow_symlinks=False):
                    folders.append(path)
                elif entry.is_file(follow_symlinks=False):
                    files[path] = os.lstat(entry.path).st_size
            except FileNotFoundError:
                continue
    return folders, files


def _left_out(path: str, name: str) -> bool:
    return path in (CACHE_FOLDER, DELETED_RECORD) or \
        (not path.startswith(_IMPORTED) and _HALF_WRITTEN.search(name) is not None)


def _refused(e: OSError) -> ProjectError:
    """Why there is no copy, in the artist's words."""
    if e.errno in _DISK_FULL:
        return ProjectError("The disk your projects are on is full, so this prop was not duplicated. Free some space, "
                            "then try again.", 507)
    return ProjectError(f"This prop could not be duplicated ({e.strerror or e}). Close any program that has one of its "
                        f"files open, then try again.", 409)


def _size(size: int) -> str:
    return f"{size / 1024 ** 3:.1f} GB" if size >= 1024 ** 3 else f"{max(1, round(size / 1024 ** 2))} MB"
